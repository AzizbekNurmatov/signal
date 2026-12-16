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
import { api, type ChannelQueryParams } from '../api';
import type { ChannelItem, PaginatedChannels } from '../types';
import { formatCompact, formatVph } from '../utils/format';
import {
  BreakoutBadge,
  EmptyState,
  ErrorBanner,
  LoadingState,
  PageHeader,
  SegmentedControl,
} from '../components/Badges';
import { useAppContext } from '../components/Layout';

const SORT_OPTIONS = [
  { value: 'subscriber_count', label: 'Subscribers' },
  { value: 'view_count', label: 'Total Views' },
  { value: 'tracked_videos', label: 'Tracked Videos' },
  { value: 'discovered_videos', label: 'Discovered Hits' },
  { value: 'median_avg_vph', label: 'Median VPH' },
  { value: 'max_channel_relative_performance', label: 'Top Breakout' },
  { value: 'title', label: 'Name' },
];

export function ChannelsPage() {
  const { refreshVersion, bumpRefresh } = useAppContext();
  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [filterMode, setFilterMode] = useState<'all' | 'watchlisted'>('all');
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
      watchlisted: filterMode === 'watchlisted' ? true : undefined,
      sort_by: sortBy,
      sort_dir: sortDir,
      page,
      page_size: pageSize,
    }),
    [debouncedSearch, filterMode, sortBy, sortDir, page, pageSize],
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
      <PageHeader
        title="Channels"
        description="Compare tracked creators by audience scale, upload velocity, and breakout outliers."
      />

      {/* Unified Filter Strip */}
      <div className="flex flex-wrap items-center gap-2 border-y border-white/[0.06] py-3">
        <div className="relative min-w-[220px] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#6E6E77]" />
          <input
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Filter channels by name or ID..."
            className="h-8 w-full rounded-[6px] border border-white/[0.08] bg-[#111113] pl-8 pr-3 text-[12.5px] text-[#F3F3F5] placeholder-[#6E6E77] outline-none transition hover:border-white/[0.15] focus:border-[#818CF8]/60"
          />
        </div>

        <SegmentedControl
          value={filterMode}
          onChange={(next) => {
            setFilterMode(next);
            setPage(1);
          }}
          options={[
            { id: 'all', label: 'All' },
            { id: 'watchlisted', label: 'Watchlisted' },
          ]}
        />

        <div className="flex items-center gap-1.5">
          <span className="text-[11.5px] text-[#6E6E77]">Sort</span>
          <select
            value={sortBy}
            onChange={(e) => {
              setSortBy(e.target.value);
              setPage(1);
            }}
            className="h-8 rounded-[6px] border border-white/[0.08] bg-[#111113] px-2.5 text-[12px] text-[#D4D4D8] outline-none transition hover:border-white/[0.15] focus:border-[#818CF8]/60"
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
            className="inline-flex h-8 w-8 items-center justify-center rounded-[6px] border border-white/[0.08] bg-[#111113] text-[#A1A1AA] transition hover:border-white/[0.16] hover:text-white"
          >
            {sortDir === 'desc' ? (
              <ArrowDown className="h-3.5 w-3.5" />
            ) : (
              <ArrowUp className="h-3.5 w-3.5" />
            )}
          </button>
        </div>

        <a
          href={exportUrl}
          download="signal_channels.csv"
          className="inline-flex h-8 items-center gap-1.5 rounded-[6px] border border-white/[0.08] bg-[#111113] px-2.5 text-[12px] font-medium text-[#D4D4D8] transition hover:border-white/[0.16] hover:bg-white/[0.04] hover:text-white"
        >
          <Download className="h-3.5 w-3.5 text-[#8A8A93]" />
          Export CSV
        </a>
      </div>

      {error && <ErrorBanner message={error} onRetry={fetchChannels} />}

      {loading ? (
        <LoadingState label="Loading tracked channels..." />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          title="No matching channels"
          description="Try clearing your search or switching back to All channels."
        />
      ) : (
        <div>
          <div className="overflow-x-auto border-y border-white/[0.07]">
            <table className="w-full min-w-[880px] border-collapse text-left">
              <thead>
                <tr className="border-b border-white/[0.07] text-[11px] font-medium uppercase tracking-[0.06em] text-[#6E6E77]">
                  <th className="w-9 py-2.5 pl-1 pr-2 text-center" aria-label="Watchlist" />
                  <th className="py-2.5 pr-4">Channel</th>
                  <th className="px-3 py-2.5 text-right">Subscribers</th>
                  <th className="px-3 py-2.5 text-right">Total Views</th>
                  <th className="px-3 py-2.5 text-right">Tracked / Disc</th>
                  <th className="px-3 py-2.5 text-right">Format</th>
                  <th className="px-3 py-2.5 text-right">Median VPH</th>
                  <th className="px-3 py-2.5 text-right">Top Breakout</th>
                  <th className="w-8 py-2.5 pl-2 pr-1 text-right" aria-label="YouTube link" />
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.05]">
                {data.items.map((ch) => (
                  <tr
                    key={ch.id}
                    className="group transition-colors hover:bg-white/[0.025]"
                  >
                    <td className="py-2.5 pl-1 pr-2 text-center">
                      <button
                        type="button"
                        onClick={() => toggleWatchlist(ch)}
                        title={ch.watchlisted ? 'Remove from watchlist' : 'Add to watchlist'}
                        className="rounded p-1 text-[#52525B] transition hover:text-[#EAB308]"
                      >
                        <Star
                          className={`h-3.5 w-3.5 ${
                            ch.watchlisted ? 'fill-[#EAB308] text-[#EAB308]' : ''
                          }`}
                        />
                      </button>
                    </td>
                    <td className="max-w-[340px] py-2.5 pr-4">
                      <Link
                        to={`/channels/${ch.id}`}
                        className="text-[13px] font-medium text-[#EDEDEF] transition-colors hover:text-[#A5B4FC]"
                      >
                        {ch.title}
                      </Link>
                      {ch.top_video && (
                        <div className="mt-0.5 truncate text-[11.5px] text-[#71717A]">
                          {ch.top_video.title}
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-[12.5px] text-[#E4E4E7] tabular-nums">
                      {ch.hidden_subscribers ? (
                        <span className="text-[#52525B]">Hidden</span>
                      ) : (
                        formatCompact(ch.subscriber_count)
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-[12.5px] text-[#A1A1AA] tabular-nums">
                      {formatCompact(ch.view_count)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-[12.5px] tabular-nums">
                      <span className="text-[#D4D4D8]">{ch.tracked_videos}</span>
                      <span className="text-[#52525B]"> / {ch.discovered_videos}</span>
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-[11.5px] text-[#8A8A93] tabular-nums">
                      {ch.short_form_videos}S · {ch.long_form_videos}L
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-[12.5px] text-[#E4E4E7] tabular-nums">
                      {formatVph(ch.median_avg_vph)}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <BreakoutBadge value={ch.max_channel_relative_performance} />
                    </td>
                    <td className="py-2.5 pl-2 pr-1 text-right">
                      <a
                        href={ch.url}
                        target="_blank"
                        rel="noreferrer"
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
                {data.page} / {data.total_pages} · {data.total} channels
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
