import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bookmark, Download, ExternalLink, Trash2 } from 'lucide-react';
import { api } from '../api';
import type { WatchlistResponse } from '../types';
import { formatCompact, formatDateTime, formatVph } from '../utils/format';
import { BreakoutBadge, EmptyState, ErrorBanner, FormatBadge, LoadingState } from '../components/Badges';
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
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Bookmark className="h-5 w-5 text-amber-400" />
            <h1 className="text-2xl font-bold tracking-tight text-white">Watchlist</h1>
          </div>
          <p className="mt-1 text-sm text-slate-400">
            Saved videos and channels persisted in your local SQLite database.
          </p>
        </div>

        <a
          href={
            tab === 'videos'
              ? api.videosExportUrl({ scope: 'all', watchlisted: true })
              : api.channelsExportUrl({ watchlisted: true })
          }
          download={tab === 'videos' ? 'signal_watchlist_videos.csv' : 'signal_watchlist_channels.csv'}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
        >
          <Download className="h-3.5 w-3.5 text-cyan-400" />
          Export Watchlist CSV
        </a>
      </div>

      {/* Tabs */}
      <div className="inline-flex rounded-lg border border-slate-800 bg-[#101726] p-1 text-xs">
        <button
          onClick={() => setTab('videos')}
          className={`rounded-md px-3.5 py-1.5 font-medium transition ${
            tab === 'videos' ? 'bg-cyan-500/20 text-cyan-200' : 'text-slate-400 hover:text-white'
          }`}
        >
          Videos ({data?.videos.length ?? 0})
        </button>
        <button
          onClick={() => setTab('channels')}
          className={`rounded-md px-3.5 py-1.5 font-medium transition ${
            tab === 'channels' ? 'bg-cyan-500/20 text-cyan-200' : 'text-slate-400 hover:text-white'
          }`}
        >
          Channels ({data?.channels.length ?? 0})
        </button>
      </div>

      {error && <ErrorBanner message={error} onRetry={load} />}

      {loading ? (
        <LoadingState label="Loading watchlist..." />
      ) : tab === 'videos' ? (
        !data || data.videos.length === 0 ? (
          <EmptyState
            title="No videos in your watchlist yet"
            description="Click the star icon on any video in Trending, Breakout, or Video Detail to save it here."
          />
        ) : (
          <div className="divide-y divide-slate-800/70 overflow-hidden rounded-xl border border-slate-800/80 bg-[#101726]/80">
            {data.videos.map((v) => (
              <div key={v.id} className="flex flex-wrap items-center justify-between gap-4 p-4">
                <div className="flex min-w-0 flex-1 items-start gap-3">
                  <Link
                    to={`/videos/${v.id}`}
                    className="h-14 w-24 shrink-0 overflow-hidden rounded border border-slate-800 bg-slate-900"
                  >
                    {v.thumbnail_url && (
                      <img src={v.thumbnail_url} alt="" className="h-full w-full object-cover" />
                    )}
                  </Link>
                  <div className="min-w-0">
                    <Link
                      to={`/videos/${v.id}`}
                      className="line-clamp-1 text-sm font-medium text-white hover:text-cyan-300"
                    >
                      {v.title}
                    </Link>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-400">
                      <Link to={`/channels/${v.channel_id}`} className="hover:text-cyan-300">
                        {v.channel_title}
                      </Link>
                      <span>•</span>
                      <span>{formatCompact(v.view_count)} views</span>
                      <span>•</span>
                      <span className="font-mono text-cyan-300">{formatVph(v.avg_views_per_hour)}</span>
                      <FormatBadge bucket={v.duration_bucket} />
                      <BreakoutBadge value={v.channel_relative_performance} peerCount={v.baseline_peer_count} />
                    </div>
                    {v.watchlist_notes && (
                      <p className="mt-1.5 text-xs text-amber-200/90">Note: {v.watchlist_notes}</p>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-[11px] text-slate-500">
                    Saved {formatDateTime(v.watchlist_added_at)}
                  </span>
                  <a
                    href={v.url}
                    target="_blank"
                    rel="noreferrer"
                    className="rounded-md p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
                  >
                    <ExternalLink className="h-4 w-4" />
                  </a>
                  <button
                    onClick={() => removeVideo(v.id)}
                    title="Remove from watchlist"
                    className="rounded-md p-1.5 text-slate-400 hover:bg-rose-950/60 hover:text-rose-300"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )
      ) : !data || data.channels.length === 0 ? (
        <EmptyState
          title="No channels in your watchlist yet"
          description="Star any channel in the Channels view or Channel Detail page to monitor it here."
        />
      ) : (
        <div className="divide-y divide-slate-800/70 overflow-hidden rounded-xl border border-slate-800/80 bg-[#101726]/80">
          {data.channels.map((ch) => (
            <div key={ch.id} className="flex flex-wrap items-center justify-between gap-4 p-4">
              <div>
                <Link
                  to={`/channels/${ch.id}`}
                  className="text-sm font-semibold text-white hover:text-cyan-300"
                >
                  {ch.title}
                </Link>
                <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-400">
                  <span>{formatCompact(ch.subscriber_count)} subs</span>
                  <span>•</span>
                  <span>{ch.tracked_videos} tracked videos</span>
                  <span>•</span>
                  <span className="font-mono text-cyan-300">{formatVph(ch.median_avg_vph)} median</span>
                </div>
                {ch.watchlist_notes && (
                  <p className="mt-1 text-xs text-amber-200/90">Note: {ch.watchlist_notes}</p>
                )}
              </div>
              <div className="flex items-center gap-2">
                <a
                  href={ch.url}
                  target="_blank"
                  rel="noreferrer"
                  className="rounded-md p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
                >
                  <ExternalLink className="h-4 w-4" />
                </a>
                <button
                  onClick={() => removeChannel(ch.id)}
                  title="Remove from watchlist"
                  className="rounded-md p-1.5 text-slate-400 hover:bg-rose-950/60 hover:text-rose-300"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
