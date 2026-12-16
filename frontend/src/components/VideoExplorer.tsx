import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowDown,
  ArrowUp,
  ArrowUpRight,
  ChevronLeft,
  ChevronRight,
  Download,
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
import {
  BreakoutBadge,
  EmptyState,
  ErrorBanner,
  FormatBadge,
  LoadingState,
  SegmentedControl,
} from './Badges';
import { useAppContext } from './Layout';

interface VideoExplorerProps {
  view: 'trending' | 'breakout' | 'all';
  defaultSort?: string;
  showMinCrpFilter?: boolean;
}

const SORT_OPTIONS = [
  { value: 'avg_views_per_hour', label: 'Lifetime VPH' },
  { value: 'interval_views_per_hour', label: 'Interval VPH' },
  { value: 'channel_relative_performance', label: 'Breakout (x)' },
  { value: 'view_count', label: 'Total Views' },
  { value: 'views_to_subscriber_ratio', label: 'Views / Sub' },
  { value: 'engagement_pct', label: 'Engagement %' },
  { value: 'published_at', label: 'Published' },
];

const SELECT_CLS =
  'h-8 rounded-[6px] border border-white/[0.08] bg-[#111113] px-2.5 text-[12px] text-[#D4D4D8] outline-none transition hover:border-white/[0.15] focus:border-[#818CF8]/60';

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
  const [durationBucket, setDurationBucket] = useState<'all' | '<=180s' | '>180s'>('all');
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
      setData(await api.getVideos(queryParams));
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
      {/* Unified Filter Strip — no heavy box wrapper */}
      <div className="space-y-2.5 border-y border-white/[0.06] py-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#6E6E77]" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Filter titles, channels, descriptions..."
              className="h-8 w-full rounded-[6px] border border-white/[0.08] bg-[#111113] pl-8 pr-3 text-[12.5px] text-[#F3F3F5] placeholder-[#6E6E77] outline-none transition hover:border-white/[0.15] focus:border-[#818CF8]/60"
            />
          </div>

          <SegmentedControl
            value={scope}
            onChange={(next) => {
              setScope(next);
              setPage(1);
            }}
            options={[
              { id: 'discovered', label: 'Discovered' },
              { id: 'all', label: 'All Tracked' },
            ]}
          />

          <SegmentedControl
            value={durationBucket}
            onChange={(next) => {
              setDurationBucket(next);
              setPage(1);
            }}
            options={[
              { id: 'all', label: 'All' },
              { id: '<=180s', label: '≤3m' },
              { id: '>180s', label: 'Long' },
            ]}
          />

          <a
            href={exportUrl}
            download="signal_videos.csv"
            className="inline-flex h-8 items-center gap-1.5 rounded-[6px] border border-white/[0.08] bg-[#111113] px-2.5 text-[12px] font-medium text-[#D4D4D8] transition hover:border-white/[0.16] hover:bg-white/[0.04] hover:text-white"
          >
            <Download className="h-3.5 w-3.5 text-[#8A8A93]" />
            Export CSV
          </a>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={categoryId}
            onChange={(e) => {
              setCategoryId(e.target.value);
              setPage(1);
            }}
            className={SELECT_CLS}
          >
            <option value="all">All categories</option>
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
            className={SELECT_CLS}
          >
            <option value="all">Any publish date</option>
            <option value="7">Last 7 days</option>
            <option value="14">Last 14 days</option>
            <option value="30">Last 30 days</option>
            <option value="custom">Custom range...</option>
          </select>

          {datePreset === 'custom' && (
            <div className="flex items-center gap-1.5">
              <input
                type="date"
                value={dateFrom}
                onChange={(e) => {
                  setDateFrom(e.target.value);
                  setPage(1);
                }}
                className={SELECT_CLS}
              />
              <span className="text-[11px] text-[#6E6E77]">to</span>
              <input
                type="date"
                value={dateTo}
                onChange={(e) => {
                  setDateTo(e.target.value);
                  setPage(1);
                }}
                className={SELECT_CLS}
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
              className={SELECT_CLS}
            >
              <option value="">Any valid baseline</option>
              <option value="1.5">&ge; 1.5x median</option>
              <option value="2">&ge; 2.0x median</option>
              <option value="5">&ge; 5.0x median</option>
              <option value="10">&ge; 10.0x median</option>
            </select>
          )}

          <div className="ml-auto flex items-center gap-1.5">
            <span className="text-[11.5px] text-[#6E6E77]">Sort</span>
            <select
              value={sortBy || data?.effective_sort || 'avg_views_per_hour'}
              onChange={(e) => {
                setSortBy(e.target.value);
                setPage(1);
              }}
              className={SELECT_CLS}
            >
              {SORT_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'))}
              title={`Direction: ${sortDir.toUpperCase()}`}
              className="inline-flex h-8 w-8 items-center justify-center rounded-[6px] border border-white/[0.08] bg-[#111113] text-[#A1A1AA] transition hover:border-white/[0.16] hover:text-white"
            >
              {sortDir === 'desc' ? (
                <ArrowDown className="h-3.5 w-3.5" />
              ) : (
                <ArrowUp className="h-3.5 w-3.5" />
              )}
            </button>
          </div>
        </div>
      </div>

      {/* Subtle meta status line */}
      {data && !loading && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] text-[#71717A]">
          <span>
            <span className="font-mono text-[#D4D4D8] tabular-nums">{data.items.length}</span> of{' '}
            <span className="font-mono text-[#D4D4D8] tabular-nums">{data.total}</span> videos
            {data.interval_available_count > 0 ? (
              <span className="ml-2 text-[#A1A1AA]">
                · {data.interval_available_count} with observed interval growth
              </span>
            ) : (
              <span className="ml-2 text-[#52525B]">
                · Single snapshot stored (refresh later for interval growth)
              </span>
            )}
          </span>
          <span className="font-mono text-[11px] text-[#52525B]">
            {data.effective_sort} · {data.sort_dir}
          </span>
        </div>
      )}

      {error && <ErrorBanner message={error} onRetry={fetchVideos} />}

      {loading ? (
        <LoadingState label="Querying local SQLite..." />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          title="No matching videos"
          description="Try broadening your query, switching from Discovered to All Tracked, or resetting active filters."
          action={
            <button
              onClick={resetFilters}
              className="h-8 rounded-[6px] border border-white/[0.10] bg-[#111113] px-3 text-[12px] font-medium text-[#E4E4E7] hover:bg-white/[0.05]"
            >
              Reset filters
            </button>
          }
        />
      ) : (
        <div>
          <div className="overflow-x-auto border-y border-white/[0.07]">
            <table className="w-full min-w-[940px] border-collapse text-left">
              <thead>
                <tr className="border-b border-white/[0.07] text-[11px] font-medium uppercase tracking-[0.06em] text-[#6E6E77]">
                  <th className="w-9 py-2.5 pl-1 pr-2 text-center" aria-label="Watchlist" />
                  <th className="py-2.5 pr-4">Video</th>
                  <th className="px-3 py-2.5 text-right">Views</th>
                  <th
                    className="px-3 py-2.5 text-right"
                    title="Observed total views divided by age in hours (lifetime average, not current velocity)"
                  >
                    Lifetime VPH
                  </th>
                  <th
                    className="px-3 py-2.5 text-right"
                    title="Observed delta views / hours between latest two snapshots"
                  >
                    Interval VPH
                  </th>
                  <th
                    className="px-3 py-2.5 text-right"
                    title="Lifetime Avg VPH divided by median of >=3 same-format channel peers"
                  >
                    Breakout
                  </th>
                  <th className="px-3 py-2.5 text-right">Views / Sub</th>
                  <th className="px-3 py-2.5 text-right">Eng.</th>
                  <th className="w-8 py-2.5 pl-2 pr-1 text-right" aria-label="YouTube link" />
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.05]">
                {data.items.map((v) => (
                  <tr
                    key={v.id}
                    className="group transition-colors hover:bg-white/[0.025]"
                  >
                    <td className="py-2.5 pl-1 pr-2 text-center">
                      <button
                        type="button"
                        onClick={() => toggleWatchlist(v)}
                        title={v.watchlisted ? 'Remove from watchlist' : 'Add to watchlist'}
                        className="rounded p-1 text-[#52525B] transition hover:text-[#EAB308]"
                      >
                        <Star
                          className={`h-3.5 w-3.5 ${
                            v.watchlisted ? 'fill-[#EAB308] text-[#EAB308]' : ''
                          }`}
                        />
                      </button>
                    </td>
                    <td className="max-w-[440px] py-2.5 pr-4">
                      <div className="flex items-center gap-3">
                        <Link
                          to={`/videos/${v.id}`}
                          className="relative h-[45px] w-20 shrink-0 overflow-hidden rounded-[4px] bg-[#161619] ring-1 ring-white/[0.08]"
                        >
                          {v.thumbnail_url ? (
                            <img
                              src={v.thumbnail_url}
                              alt=""
                              loading="lazy"
                              className="h-full w-full object-cover transition duration-200 group-hover:scale-[1.03]"
                            />
                          ) : (
                            <div className="flex h-full w-full items-center justify-center text-[10px] text-[#52525B]">
                              —
                            </div>
                          )}
                          {v.duration_seconds !== null && (
                            <span className="absolute bottom-1 right-1 rounded-[3px] bg-black/80 px-1 py-[1px] font-mono text-[9.5px] font-medium text-[#F3F3F5] tabular-nums">
                              {formatDuration(v.duration_seconds)}
                            </span>
                          )}
                        </Link>
                        <div className="min-w-0 flex-1">
                          <Link
                            to={`/videos/${v.id}`}
                            className="line-clamp-1 text-[13px] font-medium text-[#EDEDEF] transition-colors hover:text-[#A5B4FC]"
                          >
                            {v.title}
                          </Link>
                          <div className="mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[11.5px] text-[#71717A]">
                            <Link
                              to={`/channels/${v.channel_id}`}
                              className="truncate text-[#A1A1AA] hover:text-[#F3F3F5]"
                            >
                              {v.channel_title}
                            </Link>
                            <span className="text-[#3F3F46]">·</span>
                            <span>{formatRelativeAge(v.published_at)}</span>
                            <span className="text-[#3F3F46]">·</span>
                            <span>{v.category_name}</span>
                            <FormatBadge bucket={v.duration_bucket} />
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-[12.5px] text-[#D4D4D8] tabular-nums">
                      {formatCompact(v.view_count)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-[12.5px] text-[#E4E4E7] tabular-nums">
                      {formatVph(v.avg_views_per_hour)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-[12.5px] tabular-nums">
                      {v.interval_views_per_hour !== null ? (
                        <span className="text-[#34D399]">
                          {formatVph(v.interval_views_per_hour)}
                        </span>
                      ) : (
                        <span
                          title={`Needs >= 2 snapshots (${v.snapshot_count} collected)`}
                          className="text-[#3F3F46]"
                        >
                          —
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <BreakoutBadge
                        value={v.channel_relative_performance}
                        peerCount={v.baseline_peer_count}
                      />
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-[12px] text-[#A1A1AA] tabular-nums">
                      {v.views_to_subscriber_ratio !== null
                        ? `${v.views_to_subscriber_ratio.toFixed(2)}x`
                        : '—'}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-[12px] text-[#A1A1AA] tabular-nums">
                      {formatPercent(v.engagement_pct)}
                    </td>
                    <td className="py-2.5 pl-2 pr-1 text-right">
                      <a
                        href={v.url}
                        target="_blank"
                        rel="noreferrer"
                        title="Open on YouTube"
                        className="inline-flex rounded p-1 text-[#52525B] transition hover:text-[#F3F3F5]"
                      >
                        <ArrowUpRight className="h-3.5 w-3.5" />
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Minimal Pagination Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3 pt-3 text-[12px] text-[#71717A]">
            <div className="flex items-center gap-2">
              <span>Rows</span>
              <select
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setPage(1);
                }}
                className="h-7 rounded-[5px] border border-white/[0.08] bg-[#111113] px-2 text-[12px] text-[#D4D4D8] outline-none"
              >
                {[10, 25, 50, 100].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-center gap-3">
              <span className="font-mono text-[11.5px] tabular-nums">
                {data.page} / {data.total_pages}
              </span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={data.page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="inline-flex h-7 w-7 items-center justify-center rounded-[5px] border border-white/[0.08] bg-[#111113] text-[#D4D4D8] transition hover:border-white/[0.16] disabled:opacity-35"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  disabled={data.page >= data.total_pages}
                  onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
                  className="inline-flex h-7 w-7 items-center justify-center rounded-[5px] border border-white/[0.08] bg-[#111113] text-[#D4D4D8] transition hover:border-white/[0.16] disabled:opacity-35"
                >
                  <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
