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
  Users,
} from 'lucide-react';
import { api, type ChannelQueryParams } from '../api';
import type { ChannelItem, PaginatedChannels } from '../types';
import { formatCompact, formatVph } from '../utils/format';
import { BreakoutBadge, EmptyState, ErrorBanner, LoadingState } from '../components/Badges';
import { useAppContext } from '../components/Layout';

const SORT_OPTIONS = [
  { value: 'subscriber_count', label: 'Subscribers' },
  { value: 'view_count', label: 'Total Channel Views' },
  { value: 'tracked_videos', label: 'Tracked Videos' },
  { value: 'discovered_videos', label: 'Discovered Hits' },
  { value: 'median_avg_vph', label: 'Median Avg VPH' },
  { value: 'max_channel_relative_performance', label: 'Top Breakout (x)' },
  { value: 'title', label: 'Channel Name' },
];

export function ChannelsPage() {
  const { refreshVersion, bumpRefresh } = useAppContext();
  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [watchlistedOnly, setWatchlistedOnly] = useState(false);
  const [sortBy, setSortBy] = useState('subscriber_count');
  const [sortDir, setSortDir] = useState<'desc' | 'asc'>('desc');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);

  const [data, setData] = useState<PaginatedChannels | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedSearch(searchInput);
      setPage(1);
    }, 250);
    return () => window.clearTimeout(t);
  }, [searchInput]);

  const queryParams: ChannelQueryParams = useMemo(
    () => ({
      q: debouncedSearch || undefined,
      watchlisted: watchlistedOnly ? true : undefined,
      sort_by: sortBy,
      sort_dir: sortDir,
      page,
      page_size: pageSize,
    }),
    [debouncedSearch, watchlistedOnly, sortBy, sortDir, page, pageSize],
  );

  const fetchChannels = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.getChannels(queryParams));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load channels.');
    } finally {
      setLoading(false);
    }
  }, [queryParams]);

  useEffect(() => {
    fetchChannels();
  }, [fetchChannels, refreshVersion]);

  const toggleWatchlist = async (ch: ChannelItem) => {
    try {
      if (ch.watchlisted) {
        await api.removeChannelWatchlist(ch.id);
      } else {
        await api.addChannelWatchlist(ch.id);
      }
      setData((prev) =>
        prev
          ? {
              ...prev,
              items: prev.items.map((item) =>
                item.id === ch.id ? { ...item, watchlisted: !ch.watchlisted } : item,
              ),
            }
          : prev,
      );
      bumpRefresh();
    } catch {
      // ignore
    }
  };

  const exportUrl = api.channelsExportUrl({
    ...queryParams,
    page: undefined,
    page_size: undefined,
  });

  return (
    <div className="space-y-5">
      <div>
        <div className="flex items-center gap-2">
          <Users className="h-5 w-5 text-indigo-400" />
          <h1 className="text-2xl font-bold tracking-tight text-white">Channels</h1>
        </div>
        <p className="mt-1 text-sm text-slate-400">
          Compare tracked creators by audience scale, upload velocity, and breakout outliers.
        </p>
      </div>

      {/* Controls */}
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-800/80 bg-[#101726]/80 p-4">
        <div className="relative min-w-[220px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <input
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search channels by name or ID..."
            className="w-full rounded-lg border border-slate-700/80 bg-[#090d16] py-2 pl-9 pr-3 text-sm text-slate-100 placeholder-slate-500 outline-none focus:border-cyan-500/60"
          />
        </div>

        <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-slate-700/80 bg-[#090d16] px-3 py-2 text-xs text-slate-300">
          <input
            type="checkbox"
            checked={watchlistedOnly}
            onChange={(e) => {
              setWatchlistedOnly(e.target.checked);
              setPage(1);
            }}
            className="accent-amber-400"
          />
          Watchlisted only
        </label>

        <div className="flex items-center gap-2 text-xs">
          <span className="text-slate-500">Sort:</span>
          <select
            value={sortBy}
            onChange={(e) => {
              setSortBy(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-slate-700/80 bg-[#090d16] px-2.5 py-2 text-slate-200 outline-none focus:border-cyan-500/60"
          >
            {SORT_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <button
            onClick={() => setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'))}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700/80 bg-[#090d16] px-2.5 py-2 text-slate-300 hover:border-slate-600"
          >
            {sortDir === 'desc' ? (
              <ArrowDown className="h-3.5 w-3.5" />
            ) : (
              <ArrowUp className="h-3.5 w-3.5" />
            )}
            {sortDir.toUpperCase()}
          </button>
        </div>

        <a
          href={exportUrl}
          download="signal_channels.csv"
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-800/70 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
        >
          <Download className="h-3.5 w-3.5 text-cyan-400" />
          Export CSV
        </a>
      </div>

      {error && <ErrorBanner message={error} onRetry={fetchChannels} />}

      {loading ? (
        <LoadingState label="Loading tracked channels..." />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          title="No matching channels"
          description="Try clearing your search or disabling the Watchlisted filter."
        />
      ) : (
        <div className="overflow-hidden rounded-xl border border-slate-800/80 bg-[#101726]/70">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-slate-800/80 bg-[#0c1220] text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  <th className="w-10 px-3 py-3 text-center">Save</th>
                  <th className="px-3 py-3">Channel</th>
                  <th className="px-3 py-3 text-right">Subscribers</th>
                  <th className="px-3 py-3 text-right">Total Views</th>
                  <th className="px-3 py-3 text-right">Tracked / Disc</th>
                  <th className="px-3 py-3 text-right">Format Mix</th>
                  <th className="px-3 py-3 text-right">Median VPH</th>
                  <th className="px-3 py-3 text-right">Top Breakout</th>
                  <th className="w-10 px-3 py-3 text-center">YT</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {data.items.map((ch) => (
                  <tr key={ch.id} className="transition hover:bg-slate-800/35">
                    <td className="px-3 py-3 text-center">
                      <button
                        onClick={() => toggleWatchlist(ch)}
                        title={ch.watchlisted ? 'Remove from watchlist' : 'Add to watchlist'}
                        className="rounded-md p-1 text-slate-500 transition hover:bg-slate-800 hover:text-amber-300"
                      >
                        <Star
                          className={`h-4 w-4 ${
                            ch.watchlisted ? 'fill-amber-400 text-amber-400' : ''
                          }`}
                        />
                      </button>
                    </td>
                    <td className="max-w-[300px] px-3 py-3">
                      <Link
                        to={`/channels/${ch.id}`}
                        className="font-medium text-slate-100 hover:text-cyan-300"
                      >
                        {ch.title}
                      </Link>
                      {ch.top_video && (
                        <div className="mt-0.5 truncate text-xs text-slate-500">
                          Top: {ch.top_video.title}
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-xs text-slate-200 tabular-nums">
                      {ch.hidden_subscribers ? (
                        <span className="text-slate-500">Hidden</span>
                      ) : (
                        formatCompact(ch.subscriber_count)
                      )}
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-xs text-slate-300 tabular-nums">
                      {formatCompact(ch.view_count)}
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-xs tabular-nums">
                      <span className="text-slate-200">{ch.tracked_videos}</span>
                      <span className="text-slate-500"> / {ch.discovered_videos}</span>
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-xs tabular-nums">
                      <span className="text-amber-300">{ch.short_form_videos}S</span>
                      <span className="text-slate-600"> / </span>
                      <span className="text-indigo-300">{ch.long_form_videos}L</span>
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-xs text-cyan-300 tabular-nums">
                      {formatVph(ch.median_avg_vph)}
                    </td>
                    <td className="px-3 py-3 text-right">
                      <BreakoutBadge value={ch.max_channel_relative_performance} />
                    </td>
                    <td className="px-3 py-3 text-center">
                      <a
                        href={ch.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex rounded-md p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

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
                <strong className="text-slate-200">{data.total_pages}</strong> ({data.total}{' '}
                channels)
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
