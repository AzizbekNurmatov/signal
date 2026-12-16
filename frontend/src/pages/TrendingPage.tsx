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
import { api, type TrendQueryParams } from '../api';
import type { FiltersResponse, TrendsResponse, VideoItem } from '../types';
import {
  formatCompact,
  formatDuration,
  formatNumber,
  formatRelativeAge,
  formatVph,
} from '../utils/format';
import {
  BreakoutBadge,
  ComplianceBanner,
  EmptyState,
  ErrorBanner,
  FormatBadge,
  LoadingState,
  PageHeader,
  SegmentedControl,
  TrendBadge,
} from '../components/Badges';
import { useAppContext } from '../components/Layout';

const CLASSIFICATIONS = [
  { id: 'all', label: 'All' },
  { id: 'emerging', label: 'Emerging' },
  { id: 'accelerating', label: 'Accelerating' },
  { id: 'sustained', label: 'Sustained' },
  { id: 'breakout', label: 'Breakout' },
  { id: 'declining', label: 'Declining' },
  { id: 'insufficient_data', label: 'Insufficient' },
] as const;

const SORT_OPTIONS = [
  { value: 'recent_velocity_vph', label: 'Observed Velocity' },
  { value: 'view_acceleration', label: 'Acceleration' },
  { value: 'velocity_ratio', label: 'Velocity Ratio' },
  { value: 'views_gained_24h', label: '24h Views Gained' },
  { value: 'growth_pct_24h', label: '24h Growth %' },
  { value: 'channel_relative_performance', label: 'Breakout (x)' },
  { value: 'avg_views_per_hour', label: 'Lifetime VPH' },
  { value: 'view_count', label: 'Total Views' },
];

const SELECT_CLS =
  'surface-control h-8 rounded-[7px] px-2.5 text-[12px] font-medium text-[#334155] outline-none transition hover:border-slate-900/[0.16] focus:border-[#4F46E5]/50 focus:ring-2 focus:ring-[#4F46E5]/10';

export function TrendingPage() {
  const { refreshVersion, bumpRefresh } = useAppContext();
  const [filtersMeta, setFiltersMeta] = useState<FiltersResponse | null>(null);

  const [classification, setClassification] = useState<string>('all');
  const [scope, setScope] = useState<'discovered' | 'all'>('discovered');
  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [categoryId, setCategoryId] = useState('all');
  const [durationBucket, setDurationBucket] = useState<'all' | '<=180s' | '>180s'>('all');
  const [days, setDays] = useState<string>('all');
  const [sortBy, setSortBy] = useState<string>('');
  const [sortDir, setSortDir] = useState<'desc' | 'asc'>('desc');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);

  const [data, setData] = useState<TrendsResponse | null>(null);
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

  const queryParams: TrendQueryParams = useMemo(
    () => ({
      classification,
      scope,
      q: debouncedSearch || undefined,
      category_id: categoryId !== 'all' ? categoryId : undefined,
      duration_bucket: durationBucket !== 'all' ? durationBucket : undefined,
      days: days !== 'all' ? Number(days) : undefined,
      sort_by: sortBy || undefined,
      sort_dir: sortDir,
      page,
      page_size: pageSize,
    }),
    [classification, scope, debouncedSearch, categoryId, durationBucket, days, sortBy, sortDir, page, pageSize],
  );

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.getTrends(queryParams));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load trends.');
    } finally {
      setLoading(false);
    }
  }, [queryParams]);

  useEffect(() => {
    load();
  }, [load, refreshVersion]);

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

  const counts = data?.classification_counts ?? {};
  const totalScoped = Object.values(counts).reduce((a, b) => a + b, 0);

  const exportUrl = api.videosExportUrl({
    scope,
    q: debouncedSearch || undefined,
    category_id: categoryId !== 'all' ? categoryId : undefined,
    duration_bucket: durationBucket !== 'all' ? durationBucket : undefined,
    days: days !== 'all' ? Number(days) : undefined,
    trend_classification: classification !== 'all' ? classification : undefined,
    sort_by: sortBy || data?.effective_sort,
    sort_dir: sortDir,
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Trends"
        description={
          <>
            Deterministic trend classifications from observed snapshot velocity, acceleration, and
            channel-relative baselines. Hover any badge for the exact classification reason.
          </>
        }
      />

      <ComplianceBanner compliance={data?.compliance} />

      {/* Classification Tabs */}
      <div className="flex flex-wrap items-center gap-1.5">
        {CLASSIFICATIONS.map((tab) => {
          const active = classification === tab.id;
          const cnt = tab.id === 'all' ? totalScoped : (counts[tab.id] ?? 0);
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => {
                setClassification(tab.id);
                setSortBy('');
                setSortDir(tab.id === 'declining' ? 'asc' : 'desc');
                setPage(1);
              }}
              className={`inline-flex h-8 items-center gap-1.5 rounded-[7px] border px-3 text-[12.5px] font-medium transition ${
                active
                  ? 'border-[#4F46E5]/30 bg-[#4F46E5]/[0.09] text-[#3730A3] shadow-xs'
                  : 'surface-control text-[#475569] hover:border-slate-900/[0.16] hover:text-[#0F172A]'
              }`}
            >
              <span>{tab.label}</span>
              <span
                className={`font-mono text-[11px] tabular-nums ${
                  active ? 'text-[#4F46E5]' : 'text-[#94A3B8]'
                }`}
              >
                {cnt}
              </span>
            </button>
          );
        })}
      </div>

      {/* Filter Bar */}
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#94A3B8]" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Filter titles, channels, descriptions..."
              className="surface-control h-8 w-full rounded-[7px] pl-8 pr-3 text-[12.5px] text-[#0F172A] placeholder-[#94A3B8] outline-none transition hover:border-slate-900/[0.16] focus:border-[#4F46E5]/50 focus:ring-2 focus:ring-[#4F46E5]/10"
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
            download="signal_trends.csv"
            className="surface-control inline-flex h-8 items-center gap-1.5 rounded-[7px] px-2.5 text-[12px] font-medium text-[#334155] transition hover:border-slate-900/[0.18] hover:bg-white hover:text-[#0F172A]"
          >
            <Download className="h-3.5 w-3.5 text-[#64748B]" />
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
            value={days}
            onChange={(e) => {
              setDays(e.target.value);
              setPage(1);
            }}
            className={SELECT_CLS}
          >
            <option value="all">Any publish date</option>
            <option value="7">Published last 7d</option>
            <option value="14">Published last 14d</option>
            <option value="30">Published last 30d</option>
          </select>

          <div className="ml-auto flex items-center gap-1.5">
            <span className="text-[12px] text-[#64748B]">Sort</span>
            <select
              value={sortBy || data?.effective_sort || 'recent_velocity_vph'}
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
              className="surface-control inline-flex h-8 w-8 items-center justify-center rounded-[7px] text-[#475569] transition hover:border-slate-900/[0.18] hover:text-[#0F172A]"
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

      {error && <ErrorBanner message={error} onRetry={load} />}

      {loading ? (
        <LoadingState label="Computing observed trend classifications..." />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          title="No videos match this trend filter"
          description="Try switching classification tabs, expanding to All Tracked, or collecting additional snapshots over time."
          action={
            <button
              onClick={() => {
                setClassification('all');
                setCategoryId('all');
                setDurationBucket('all');
                setDays('all');
                setSearchInput('');
                setPage(1);
              }}
              className="surface-control h-8 rounded-[7px] px-3 text-[12px] font-medium text-[#0F172A] hover:bg-white"
            >
              Reset filters
            </button>
          }
        />
      ) : (
        <div className="surface-glass overflow-hidden rounded-[12px]">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1020px] border-collapse text-left">
              <thead>
                <tr className="border-b border-slate-900/[0.065] bg-[#F8FAFC]/80 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                  <th className="w-10 py-3 pl-3 pr-2 text-center" aria-label="Watchlist" />
                  <th className="py-3 pr-4">Video</th>
                  <th className="px-3 py-3">Trend</th>
                  <th
                    className="px-3 py-3 text-right"
                    title="Observed views/hour across the latest snapshot interval (distinct from lifetime average)"
                  >
                    Observed VPH
                  </th>
                  <th
                    className="px-3 py-3 text-right"
                    title="Recent velocity divided by previous interval velocity"
                  >
                    Vel. Ratio
                  </th>
                  <th
                    className="px-3 py-3 text-right"
                    title="Change in observed velocity per elapsed hour (VPH/hr)"
                  >
                    Accel.
                  </th>
                  <th
                    className="px-3 py-3 text-right"
                    title="Observed views gained over comparable ~24h snapshot window"
                  >
                    24h Gain
                  </th>
                  <th className="px-3 py-3 text-right">Breakout</th>
                  <th className="px-3 py-3 text-right">Views</th>
                  <th className="w-10 py-3 pl-2 pr-3 text-right" aria-label="YouTube link" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-900/[0.055]">
                {data.items.map((v) => (
                  <tr
                    key={v.id}
                    className="group transition-colors hover:bg-[#4F46E5]/[0.028]"
                  >
                    <td className="py-3 pl-3 pr-2 text-center">
                      <button
                        type="button"
                        onClick={() => toggleWatchlist(v)}
                        title={v.watchlisted ? 'Remove from watchlist' : 'Add to watchlist'}
                        className="rounded p-1 text-[#CBD5E1] transition hover:text-[#D97706]"
                      >
                        <Star
                          className={`h-3.5 w-3.5 ${
                            v.watchlisted ? 'fill-[#F59E0B] text-[#D97706]' : ''
                          }`}
                        />
                      </button>
                    </td>
                    <td className="max-w-[380px] py-3 pr-4">
                      <div className="flex items-center gap-3">
                        <Link
                          to={`/videos/${v.id}`}
                          className="relative h-[44px] w-[78px] shrink-0 overflow-hidden rounded-[6px] bg-[#E2E8F0] ring-1 ring-slate-900/[0.08]"
                        >
                          {v.thumbnail_url ? (
                            <img
                              src={v.thumbnail_url}
                              alt=""
                              loading="lazy"
                              className="h-full w-full object-cover"
                            />
                          ) : (
                            <div className="flex h-full w-full items-center justify-center text-[10px] text-[#94A3B8]">
                              —
                            </div>
                          )}
                          {v.duration_seconds !== null && (
                            <span className="absolute bottom-1 right-1 rounded-[3px] bg-slate-950/80 px-1 py-[1px] font-mono text-[9.5px] font-medium text-white tabular-nums">
                              {formatDuration(v.duration_seconds)}
                            </span>
                          )}
                        </Link>
                        <div className="min-w-0 flex-1">
                          <Link
                            to={`/videos/${v.id}`}
                            className="line-clamp-1 text-[13.5px] font-medium text-[#0F172A] transition-colors hover:text-[#4F46E5]"
                          >
                            {v.title}
                          </Link>
                          <div className="mt-0.5 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[11.5px] text-[#64748B]">
                            <Link
                              to={`/channels/${v.channel_id}`}
                              className="truncate font-medium text-[#475569] hover:text-[#4F46E5]"
                            >
                              {v.channel_title}
                            </Link>
                            <span className="text-[#CBD5E1]">·</span>
                            <span>{formatRelativeAge(v.published_at)}</span>
                            <span className="text-[#CBD5E1]">·</span>
                            <span className="font-mono">{v.snapshot_count} snap</span>
                            <FormatBadge bucket={v.duration_bucket} />
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-3">
                      <TrendBadge
                        classification={v.trend_classification}
                        reason={v.trend_reason}
                      />
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-[13px] tabular-nums">
                      {v.recent_velocity_vph !== null ? (
                        <span className="font-medium text-[#059669]">
                          {formatVph(v.recent_velocity_vph)}
                        </span>
                      ) : (
                        <span className="text-[#CBD5E1]" title="Needs >=2 snapshots">
                          —
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-[12.5px] tabular-nums">
                      {v.velocity_ratio !== null ? (
                        <span
                          className={
                            v.velocity_ratio >= 1.25
                              ? 'font-medium text-[#059669]'
                              : v.velocity_ratio <= 0.7
                                ? 'text-[#DC2626]'
                                : 'text-[#475569]'
                          }
                        >
                          {v.velocity_ratio.toFixed(2)}x
                        </span>
                      ) : (
                        <span className="text-[#CBD5E1]">—</span>
                      )}
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-[12.5px] tabular-nums">
                      {v.view_acceleration !== null ? (
                        <span
                          className={
                            v.view_acceleration > 0
                              ? 'text-[#059669]'
                              : v.view_acceleration < 0
                                ? 'text-[#DC2626]'
                                : 'text-[#64748B]'
                          }
                        >
                          {v.view_acceleration > 0 ? '+' : ''}
                          {v.view_acceleration.toFixed(1)}
                        </span>
                      ) : (
                        <span className="text-[#CBD5E1]">—</span>
                      )}
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-[12.5px] tabular-nums">
                      {v.views_gained_24h !== null ? (
                        <span className="text-[#0F172A]">
                          +{formatCompact(v.views_gained_24h)}
                        </span>
                      ) : v.views_gained_latest !== null ? (
                        <span
                          className="text-[#64748B]"
                          title={`Latest interval (${v.interval_hours?.toFixed(1)}h); 24h window not yet available`}
                        >
                          +{formatNumber(v.views_gained_latest)}*
                        </span>
                      ) : (
                        <span className="text-[#CBD5E1]">—</span>
                      )}
                    </td>
                    <td className="px-3 py-3 text-right">
                      <BreakoutBadge
                        value={v.channel_relative_performance}
                        peerCount={v.baseline_peer_count}
                      />
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-[13px] font-medium text-[#0F172A] tabular-nums">
                      {formatCompact(v.view_count)}
                    </td>
                    <td className="py-3 pl-2 pr-3 text-right">
                      <a
                        href={v.url}
                        target="_blank"
                        rel="noreferrer"
                        title="Open on YouTube"
                        className="inline-flex rounded p-1 text-[#94A3B8] transition hover:text-[#0F172A]"
                      >
                        <ArrowUpRight className="h-3.5 w-3.5" />
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-900/[0.06] bg-[#F8FAFC]/70 px-4 py-2.5 text-[12px] text-[#64748B]">
            <div className="flex items-center gap-2">
              <span>Rows</span>
              <select
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setPage(1);
                }}
                className="h-7 rounded-[6px] border border-slate-900/[0.10] bg-white px-2 text-[12px] text-[#0F172A] outline-none"
              >
                {[10, 25, 50, 100].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
              <span className="text-[11.5px] text-[#94A3B8]">
                * Latest interval gain shown when 24h anchor snapshot is unavailable
              </span>
            </div>
            <div className="flex items-center gap-3">
              <span className="font-mono text-[12px] tabular-nums">
                {data.page} / {data.total_pages}
              </span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={data.page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="inline-flex h-7 w-7 items-center justify-center rounded-[6px] border border-slate-900/[0.10] bg-white text-[#334155] transition hover:border-slate-900/[0.20] disabled:opacity-35"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  disabled={data.page >= data.total_pages}
                  onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
                  className="inline-flex h-7 w-7 items-center justify-center rounded-[6px] border border-slate-900/[0.10] bg-white text-[#334155] transition hover:border-slate-900/[0.20] disabled:opacity-35"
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
