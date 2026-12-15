import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  Search,
  Star,
} from 'lucide-react';
import { api, type VideoQueryParams } from '../api';
import type { FiltersResponse, PaginatedVideos, VideoItem } from '../types';
import {
  formatCompact,
  formatDuration,
  formatPercent,
  formatRelativeAge,
  formatVph,
} from '../utils/format';
import { BreakoutBadge, EmptyState, ErrorBanner, FormatBadge, LoadingState } from './Badges';
import { useAppContext } from './Layout';

interface VideoExplorerProps {
  view: 'trending' | 'breakout' | 'all';
  defaultSort?: string;
  showMinCrpFilter?: boolean;
}

const SORT_OPTIONS = [
  { value: 'avg_views_per_hour', label: 'Lifetime Avg VPH' },
  { value: 'interval_views_per_hour', label: 'Observed Interval VPH' },
  { value: 'channel_relative_performance', label: 'Channel Breakout (x)' },
  { value: 'view_count', label: 'Total Views' },
  { value: 'views_to_subscriber_ratio', label: 'Views / Subscribers' },
  { value: 'engagement_pct', label: 'Engagement %' },
  { value: 'published_at', label: 'Publish Date' },
];

export function VideoExplorer({
  view,
  defaultSort,
  showMinCrpFilter = false,
}: VideoExplorerProps) {
  const { refreshVersion, bumpRefresh } = useAppContext();
  const [filtersMeta, setFiltersMeta] = useState<FiltersResponse | null>(null);

  const [scope, setScope] = useState<'discovered' | 'all'>('discovered');
  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [categoryId, setCategoryId] = useState('all');
  const [durationBucket, setDurationBucket] = useState('all');
  const [datePreset, setDatePreset] = useState<'all' | '7' | '14' | '30' | 'custom'>('all');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [minCrp, setMinCrp] = useState<string>('');
  const [sortBy, setSortBy] = useState<string>(defaultSort ?? '');
  const [sortDir, setSortDir] = useState<'desc' | 'asc'>('desc');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);

  const [data, setData] = useState<PaginatedVideos | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedSearch(searchInput);
      setPage(1);
    }, 250);
    return () => window.clearTimeout(t);
  }, [searchInput]);

  useEffect(() => {
    api.getFilters().then(setFiltersMeta).catch(() => {});
  }, [refreshVersion]);

  const queryParams: VideoQueryParams = useMemo(() => {
    const p: VideoQueryParams = {
      scope,
      view,
      q: debouncedSearch || undefined,
      category_id: categoryId !== 'all' ? categoryId : undefined,
      duration_bucket: durationBucket !== 'all' ? durationBucket : undefined,
      sort_by: sortBy || undefined,
      sort_dir: sortDir,
      page,
      page_size: pageSize,
    };
    if (datePreset === '7' || datePreset === '14' || datePreset === '30') {
      p.days = Number(datePreset);
    } else if (datePreset === 'custom') {
      if (dateFrom) p.date_from = dateFrom;
      if (dateTo) p.date_to = dateTo;
    }
    if (showMinCrpFilter && minCrp !== '') {
      const parsed = Number(minCrp);
      if (!Number.isNaN(parsed) && parsed >= 0) p.min_crp = parsed;
    }
    return p;
  }, [
    scope,
    view,
    debouncedSearch,
    categoryId,
    durationBucket,
    datePreset,
    dateFrom,
    dateTo,
    showMinCrpFilter,
    minCrp,
    sortBy,
    sortDir,
    page,
    pageSize,
  ]);

  const fetchVideos = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getVideos(queryParams);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load videos.');
    } finally {
      setLoading(false);
    }
  }, [queryParams]);

  useEffect(() => {
    fetchVideos();
  }, [fetchVideos, refreshVersion]);

  const toggleWatchlist = async (video: VideoItem) => {
    try {
      if (video.watchlisted) {
        await api.removeVideoWatchlist(video.id);
      } else {
        await api.addVideoWatchlist(video.id);
      }
      setData((prev) =>
        prev
          ? {
              ...prev,
              items: prev.items.map((item) =>
                item.id === video.id ? { ...item, watchlisted: !video.watchlisted } : item,
              ),
            }
          : prev,
      );
      bumpRefresh();
    } catch {
      // ignore
    }
  };

  const resetFilters = () => {
    setSearchInput('');
    setDebouncedSearch('');
    setCategoryId('all');
    setDurationBucket('all');
    setDatePreset('all');
    setDateFrom('');
    setDateTo('');
    setMinCrp('');
    setPage(1);
  };

  const exportUrl = api.videosExportUrl({ ...queryParams, page: undefined, page_size: undefined });

  return (
    <div className="space-y-4">
      {/* Filter Toolbar */}
      <div className="rounded-xl border border-slate-800/80 bg-[#101726]/80 p-4">
        <div className="flex flex-wrap items-center gap-3">
          {/* Search */}
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search titles, channels, descriptions..."
              className="w-full rounded-lg border border-slate-700/80 bg-[#090d16] py-2 pl-9 pr-3 text-sm text-slate-100 placeholder-slate-500 outline-none transition focus:border-cyan-500/60"
            />
          </div>

          {/* Scope toggle */}
          <div className="inline-flex rounded-lg border border-slate-700/80 bg-[#090d16] p-0.5 text-xs">
            <button
              onClick={() => {
                setScope('discovered');
                setPage(1);
              }}
              className={`rounded-md px-2.5 py-1.5 font-medium transition ${
                scope === 'discovered'
                  ? 'bg-cyan-500/20 text-cyan-200'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Discovered
            </button>
            <button
              onClick={() => {
                setScope('all');
                setPage(1);
              }}
              className={`rounded-md px-2.5 py-1.5 font-medium transition ${
                scope === 'all'
                  ? 'bg-cyan-500/20 text-cyan-200'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              All incl. Baselines
            </button>
          </div>

          {/* Format filter */}
          <div className="inline-flex rounded-lg border border-slate-700/80 bg-[#090d16] p-0.5 text-xs">
            {[
              { id: 'all', label: 'All' },
              { id: '<=180s', label: 'Short <=3m' },
              { id: '>180s', label: 'Long-form' },
            ].map((opt) => (
              <button
                key={opt.id}
                onClick={() => {
                  setDurationBucket(opt.id);
                  setPage(1);
                }}
                className={`rounded-md px-2.5 py-1.5 font-medium transition ${
                  durationBucket === opt.id
                    ? 'bg-slate-700/90 text-white'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          {/* Export CSV */}
          <a
            href={exportUrl}
            download="signal_videos.csv"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-800/70 px-3 py-2 text-xs font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800"
          >
            <Download className="h-3.5 w-3.5 text-cyan-400" />
            Export CSV
          </a>
        </div>

        {/* Second row: Category, Date Range, Min Breakout, Sort */}
        <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-slate-800/70 pt-3 text-xs">
          <select
            value={categoryId}
            onChange={(e) => {
              setCategoryId(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-slate-700/80 bg-[#090d16] px-2.5 py-1.5 text-slate-200 outline-none focus:border-cyan-500/60"
          >
            <option value="all">All Categories</option>
            {filtersMeta?.categories.map((cat) => (
              <option key={cat.id} value={cat.id}>
                {cat.name} ({cat.count})
              </option>
            ))}
          </select>

          <select
            value={datePreset}
            onChange={(e) => {
              setDatePreset(e.target.value as typeof datePreset);
              setPage(1);
            }}
            className="rounded-lg border border-slate-700/80 bg-[#090d16] px-2.5 py-1.5 text-slate-200 outline-none focus:border-cyan-500/60"
          >
            <option value="all">Published: Any time</option>
            <option value="7">Published: Last 7 days</option>
            <option value="14">Published: Last 14 days</option>
            <option value="30">Published: Last 30 days</option>
            <option value="custom">Custom date range...</option>
          </select>

          {datePreset === 'custom' && (
            <div className="flex items-center gap-2">
              <input
                type="date"
                value={dateFrom}
                onChange={(e) => {
                  setDateFrom(e.target.value);
                  setPage(1);
                }}
                className="rounded-lg border border-slate-700/80 bg-[#090d16] px-2 py-1 text-slate-200"
              />
              <span className="text-slate-500">to</span>
              <input
                type="date"
                value={dateTo}
                onChange={(e) => {
                  setDateTo(e.target.value);
                  setPage(1);
                }}
                className="rounded-lg border border-slate-700/80 bg-[#090d16] px-2 py-1 text-slate-200"
              />
            </div>
          )}

          {showMinCrpFilter && (
            <select
              value={minCrp}
              onChange={(e) => {
                setMinCrp(e.target.value);
                setPage(1);
              }}
              className="rounded-lg border border-slate-700/80 bg-[#090d16] px-2.5 py-1.5 text-slate-200 outline-none focus:border-cyan-500/60"
            >
              <option value="">Breakout: Any valid baseline</option>
              <option value="1.5">&ge; 1.5x channel median</option>
              <option value="2">&ge; 2.0x channel median</option>
              <option value="5">&ge; 5.0x channel median</option>
              <option value="10">&ge; 10.0x channel median</option>
            </select>
          )}

          <div className="ml-auto flex items-center gap-2">
            <span className="text-slate-500">Sort:</span>
            <select
              value={sortBy || data?.effective_sort || 'avg_views_per_hour'}
              onChange={(e) => {
                setSortBy(e.target.value);
                setPage(1);
              }}
              className="rounded-lg border border-slate-700/80 bg-[#090d16] px-2.5 py-1.5 text-slate-200 outline-none focus:border-cyan-500/60"
            >
              {SORT_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
            <button
              onClick={() => setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'))}
              title={`Direction: ${sortDir.toUpperCase()}`}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700/80 bg-[#090d16] px-2.5 py-1.5 text-slate-300 hover:border-slate-600"
            >
              {sortDir === 'desc' ? (
                <ArrowDown className="h-3.5 w-3.5" />
              ) : (
                <ArrowUp className="h-3.5 w-3.5" />
              )}
              {sortDir.toUpperCase()}
            </button>
          </div>
        </div>
      </div>

      {/* Results summary */}
      {data && !loading && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
          <span>
            Showing <strong className="text-slate-200 tabular-nums">{data.items.length}</strong> of{' '}
            <strong className="text-slate-200 tabular-nums">{data.total}</strong> videos
            {data.interval_available_count > 0 ? (
              <span className="ml-2 text-emerald-400">
                • {data.interval_available_count} with observed interval growth
              </span>
            ) : (
              <span className="ml-2 text-slate-500">
                • Single snapshot per video (run Refresh Data later to observe interval growth)
              </span>
            )}
          </span>
          <span className="font-mono text-[11px] text-slate-500">
            Sorted by {data.effective_sort} ({data.sort_dir})
          </span>
        </div>
      )}

      {error && <ErrorBanner message={error} onRetry={fetchVideos} />}

      {loading ? (
        <LoadingState label="Querying local SQLite metrics..." />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          title="No matching videos"
          description="Try broadening your search, switching from Discovered to All incl. Baselines, or clearing active filters."
          action={
            <button
              onClick={resetFilters}
              className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
            >
              Reset Filters
            </button>
          }
        />
      ) : (
        <div className="overflow-hidden rounded-xl border border-slate-800/80 bg-[#101726]/70">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[960px] border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-slate-800/80 bg-[#0c1220] text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  <th className="w-10 px-3 py-3 text-center">Save</th>
                  <th className="px-3 py-3">Video &amp; Channel</th>
                  <th className="px-3 py-3 text-right">Views</th>
                  <th
                    className="px-3 py-3 text-right"
                    title="Observed total views divided by age in hours (lifetime average, not current velocity)"
                  >
                    Lifetime VPH
                  </th>
                  <th
                    className="px-3 py-3 text-right"
                    title="Observed delta views / hours between latest two snapshots"
                  >
                    Interval VPH
                  </th>
                  <th
                    className="px-3 py-3 text-right"
                    title="Lifetime Avg VPH divided by median of >=3 same-format channel peers"
                  >
                    Breakout
                  </th>
                  <th className="px-3 py-3 text-right">Views/Sub</th>
                  <th className="px-3 py-3 text-right">Engagement</th>
                  <th className="w-10 px-3 py-3 text-center">YT</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {data.items.map((v) => (
                  <tr key={v.id} className="transition hover:bg-slate-800/35">
                    <td className="px-3 py-3 text-center">
                      <button
                        onClick={() => toggleWatchlist(v)}
                        title={v.watchlisted ? 'Remove from watchlist' : 'Add to watchlist'}
                        className="rounded-md p-1 text-slate-500 transition hover:bg-slate-800 hover:text-amber-300"
                      >
                        <Star
                          className={`h-4 w-4 ${
                            v.watchlisted ? 'fill-amber-400 text-amber-400' : ''
                          }`}
                        />
                      </button>
                    </td>
                    <td className="max-w-[420px] px-3 py-3">
                      <div className="flex items-start gap-3">
                        <Link
                          to={`/videos/${v.id}`}
                          className="relative h-14 w-24 shrink-0 overflow-hidden rounded-md border border-slate-800 bg-slate-900"
                        >
                          {v.thumbnail_url ? (
                            <img
                              src={v.thumbnail_url}
                              alt=""
                              loading="lazy"
                              className="h-full w-full object-cover"
                            />
                          ) : (
                            <div className="flex h-full w-full items-center justify-center text-[10px] text-slate-600">
                              No thumb
                            </div>
                          )}
                          {v.duration_seconds !== null && (
                            <span className="absolute bottom-1 right-1 rounded bg-black/80 px-1 py-0.5 font-mono text-[10px] font-medium text-white tabular-nums">
                              {formatDuration(v.duration_seconds)}
                            </span>
                          )}
                        </Link>
                        <div className="min-w-0 flex-1">
                          <Link
                            to={`/videos/${v.id}`}
                            className="line-clamp-2 text-sm font-medium leading-snug text-slate-100 hover:text-cyan-300"
                          >
                            {v.title}
                          </Link>
                          <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-400">
                            <Link
                              to={`/channels/${v.channel_id}`}
                              className="truncate font-medium text-slate-300 hover:text-cyan-300"
                            >
                              {v.channel_title}
                            </Link>
                            <span className="text-slate-600">•</span>
                            <span>{formatRelativeAge(v.published_at)}</span>
                            <FormatBadge bucket={v.duration_bucket} />
                            <span className="rounded bg-slate-800/80 px-1.5 py-0.5 text-[10px] text-slate-400">
                              {v.category_name}
                            </span>
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-xs text-slate-200 tabular-nums">
                      {formatCompact(v.view_count)}
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-xs font-medium text-cyan-300 tabular-nums">
                      {formatVph(v.avg_views_per_hour)}
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-xs tabular-nums">
                      {v.interval_views_per_hour !== null ? (
                        <span className="font-semibold text-emerald-300">
                          {formatVph(v.interval_views_per_hour)}
                        </span>
                      ) : (
                        <span
                          title={`Needs >= 2 snapshots (${v.snapshot_count} collected)`}
                          className="text-slate-600"
                        >
                          —
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-3 text-right">
                      <BreakoutBadge
                        value={v.channel_relative_performance}
                        peerCount={v.baseline_peer_count}
                      />
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-xs text-slate-300 tabular-nums">
                      {v.views_to_subscriber_ratio !== null
                        ? `${v.views_to_subscriber_ratio.toFixed(2)}x`
                        : '—'}
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-xs text-slate-300 tabular-nums">
                      {formatPercent(v.engagement_pct)}
                    </td>
                    <td className="px-3 py-3 text-center">
                      <a
                        href={v.url}
                        target="_blank"
                        rel="noreferrer"
                        title="Open on YouTube"
                        className="inline-flex rounded-md p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-white"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800/80 bg-[#0c1220] px-4 py-3 text-xs text-slate-400">
            <div className="flex items-center gap-2">
              <span>Rows per page:</span>
              <select
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setPage(1);
                }}
                className="rounded border border-slate-700 bg-[#090d16] px-2 py-1 text-slate-200"
              >
                {[10, 25, 50, 100].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-center gap-3">
              <span className="tabular-nums">
                Page <strong className="text-slate-200">{data.page}</strong> of{' '}
                <strong className="text-slate-200">{data.total_pages}</strong>
              </span>
              <div className="flex items-center gap-1">
                <button
                  disabled={data.page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="inline-flex items-center rounded-md border border-slate-700 bg-slate-800/70 p-1.5 text-slate-200 hover:bg-slate-700 disabled:opacity-40"
                >
                  <ChevronLeft className="h-4 w-4" />
                </button>
                <button
                  disabled={data.page >= data.total_pages}
                  onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
                  className="inline-flex items-center rounded-md border border-slate-700 bg-slate-800/70 p-1.5 text-slate-200 hover:bg-slate-700 disabled:opacity-40"
                >
                  <ChevronRight className="h-4 w-4" />
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
