import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpRight, Download, Trash2 } from 'lucide-react';
import { api } from '../api';
import type { WatchlistResponse } from '../types';
import { formatCompact, formatDateTime, formatVph } from '../utils/format';
import {
  BreakoutBadge,
  EmptyState,
  ErrorBanner,
  FormatBadge,
  LoadingState,
  PageHeader,
  SegmentedControl,
} from '../components/Badges';
import { useAppContext } from '../components/Layout';

export function WatchlistPage() {
  const { refreshVersion, bumpRefresh } = useAppContext();
  const [tab, setTab] = useState<'videos' | 'channels'>('videos');
  const [data, setData] = useState<WatchlistResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.getWatchlist());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load watchlist.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load, refreshVersion]);

  const removeVideo = async (id: string) => {
    await api.removeVideoWatchlist(id);
    bumpRefresh();
  };

  const removeChannel = async (id: string) => {
    await api.removeChannelWatchlist(id);
    bumpRefresh();
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Watchlist"
        description="Saved videos and channels persisted in your local SQLite database."
        actions={
          <a
            href={
              tab === 'videos'
                ? api.videosExportUrl({ scope: 'all', watchlisted: true })
                : api.channelsExportUrl({ watchlisted: true })
            }
            download={
              tab === 'videos' ? 'signal_watchlist_videos.csv' : 'signal_watchlist_channels.csv'
            }
            className="inline-flex h-8 items-center gap-1.5 rounded-[6px] border border-white/[0.08] bg-[#111113] px-2.5 text-[12px] font-medium text-[#D4D4D8] transition hover:border-white/[0.16] hover:bg-white/[0.04] hover:text-white"
          >
            <Download className="h-3.5 w-3.5 text-[#8A8A93]" />
            Export CSV
          </a>
        }
      />

      <div className="border-b border-white/[0.06] pb-3">
        <SegmentedControl
          value={tab}
          onChange={setTab}
          options={[
            { id: 'videos', label: `Videos (${data?.videos.length ?? 0})` },
            { id: 'channels', label: `Channels (${data?.channels.length ?? 0})` },
          ]}
        />
      </div>

      {error && <ErrorBanner message={error} onRetry={load} />}

      {loading ? (
        <LoadingState label="Loading watchlist..." />
      ) : tab === 'videos' ? (
        !data || data.videos.length === 0 ? (
          <EmptyState
            title="No saved videos"
            description="Star any video in Trending, Breakout, or Video Detail to save it here for ongoing research."
          />
        ) : (
          <div className="divide-y divide-white/[0.05] border-b border-white/[0.07]">
            {data.videos.map((v) => (
              <div
                key={v.id}
                className="flex flex-wrap items-center justify-between gap-4 py-3 transition-colors hover:bg-white/[0.02]"
              >
                <div className="flex min-w-0 flex-1 items-center gap-3">
                  <Link
                    to={`/videos/${v.id}`}
                    className="h-[45px] w-20 shrink-0 overflow-hidden rounded-[4px] bg-[#161619] ring-1 ring-white/[0.08]"
                  >
                    {v.thumbnail_url && (
                      <img src={v.thumbnail_url} alt="" className="h-full w-full object-cover" />
                    )}
                  </Link>
                  <div className="min-w-0">
                    <Link
                      to={`/videos/${v.id}`}
                      className="line-clamp-1 text-[13px] font-medium text-[#EDEDEF] hover:text-[#A5B4FC]"
                    >
                      {v.title}
                    </Link>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-[11.5px] text-[#71717A]">
                      <Link to={`/channels/${v.channel_id}`} className="text-[#A1A1AA] hover:text-white">
                        {v.channel_title}
                      </Link>
                      <span>·</span>
                      <span className="font-mono tabular-nums">{formatCompact(v.view_count)} views</span>
                      <span>·</span>
                      <span className="font-mono text-[#D4D4D8] tabular-nums">
                        {formatVph(v.avg_views_per_hour)}
                      </span>
                      <FormatBadge bucket={v.duration_bucket} />
                      <BreakoutBadge
                        value={v.channel_relative_performance}
                        peerCount={v.baseline_peer_count}
                      />
                    </div>
                    {v.watchlist_notes && (
                      <p className="mt-1 text-[12px] text-[#A5B4FC]">Note: {v.watchlist_notes}</p>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-[11px] text-[#52525B]">
                    {formatDateTime(v.watchlist_added_at)}
                  </span>
                  <a
                    href={v.url}
                    target="_blank"
                    rel="noreferrer"
                    className="rounded p-1 text-[#52525B] transition hover:text-[#F3F3F5]"
                  >
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  </a>
                  <button
                    type="button"
                    onClick={() => removeVideo(v.id)}
                    title="Remove from watchlist"
                    className="rounded p-1 text-[#52525B] transition hover:text-[#F87171]"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )
      ) : !data || data.channels.length === 0 ? (
        <EmptyState
          title="No saved channels"
          description="Star any channel in Channels or Channel Detail to monitor it here."
        />
      ) : (
        <div className="divide-y divide-white/[0.05] border-b border-white/[0.07]">
          {data.channels.map((ch) => (
            <div
              key={ch.id}
              className="flex flex-wrap items-center justify-between gap-4 py-3 transition-colors hover:bg-white/[0.02]"
            >
              <div>
                <Link
                  to={`/channels/${ch.id}`}
                  className="text-[13px] font-medium text-[#EDEDEF] hover:text-[#A5B4FC]"
                >
                  {ch.title}
                </Link>
                <div className="mt-1 flex flex-wrap items-center gap-2 text-[11.5px] text-[#71717A]">
                  <span className="font-mono tabular-nums">
                    {formatCompact(ch.subscriber_count)} subs
                  </span>
                  <span>·</span>
                  <span className="font-mono tabular-nums">{ch.tracked_videos} tracked</span>
                  <span>·</span>
                  <span className="font-mono text-[#D4D4D8] tabular-nums">
                    {formatVph(ch.median_avg_vph)} median
                  </span>
                </div>
                {ch.watchlist_notes && (
                  <p className="mt-1 text-[12px] text-[#A5B4FC]">Note: {ch.watchlist_notes}</p>
                )}
              </div>
              <div className="flex items-center gap-2">
                <a
                  href={ch.url}
                  target="_blank"
                  rel="noreferrer"
                  className="rounded p-1 text-[#52525B] transition hover:text-[#F3F3F5]"
                >
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </a>
                <button
                  type="button"
                  onClick={() => removeChannel(ch.id)}
                  title="Remove from watchlist"
                  className="rounded p-1 text-[#52525B] transition hover:text-[#F87171]"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
