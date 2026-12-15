import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  Activity,
  ArrowLeft,
  Clock,
  ExternalLink,
  Info,
  Save,
  Star,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../api';
import type { VideoDetailResponse } from '../types';
import {
  formatCompact,
  formatDateTime,
  formatDuration,
  formatNumber,
  formatPercent,
  formatVph,
} from '../utils/format';
import { BreakoutBadge, ErrorBanner, FormatBadge, LoadingState } from '../components/Badges';
import { useAppContext } from '../components/Layout';

export function VideoDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { refreshVersion, bumpRefresh } = useAppContext();

  const [data, setData] = useState<VideoDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notes, setNotes] = useState('');
  const [savingNotes, setSavingNotes] = useState(false);

  const load = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getVideoDetail(id);
      setData(res);
      setNotes(res.video.watchlist_notes ?? '');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load video.');
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load, refreshVersion]);

  const toggleWatchlist = async () => {
    if (!data) return;
    const { video } = data;
    if (video.watchlisted) {
      await api.removeVideoWatchlist(video.id);
      setData({
        ...data,
        video: { ...video, watchlisted: false, watchlist_notes: null },
      });
    } else {
      await api.addVideoWatchlist(video.id, notes);
      setData({
        ...data,
        video: { ...video, watchlisted: true, watchlist_notes: notes },
      });
    }
    bumpRefresh();
  };

  const saveNotes = async () => {
    if (!data) return;
    setSavingNotes(true);
    try {
      await api.addVideoWatchlist(data.video.id, notes);
      setData({
        ...data,
        video: { ...data.video, watchlisted: true, watchlist_notes: notes },
      });
      bumpRefresh();
    } finally {
      setSavingNotes(false);
    }
  };

  if (loading) return <LoadingState label="Loading video analytics..." />;
  if (error || !data) {
    return (
      <div className="space-y-4">
        <button
          onClick={() => navigate(-1)}
          className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back
        </button>
        <ErrorBanner message={error || 'Video not found.'} onRetry={load} />
      </div>
    );
  }

  const { video, channel, snapshots, baseline_peers: peers } = data;
  const chartData = snapshots.map((s) => ({
    label: formatDateTime(s.observed_at),
    views: s.view_count,
    likes: s.like_count,
    intervalVph: s.interval_views_per_hour,
  }));

  return (
    <div className="space-y-6">
      <button
        onClick={() => navigate(-1)}
        className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-400 hover:text-cyan-300"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back
      </button>

      {/* Hero Section */}
      <div className="grid gap-6 rounded-xl border border-slate-800/80 bg-[#101726]/80 p-5 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <div className="relative aspect-video overflow-hidden rounded-lg border border-slate-800 bg-slate-900">
            {video.thumbnail_url ? (
              <img src={video.thumbnail_url} alt="" className="h-full w-full object-cover" />
            ) : (
              <div className="flex h-full items-center justify-center text-sm text-slate-600">
                No thumbnail available
              </div>
            )}
            {video.duration_seconds !== null && (
              <span className="absolute bottom-2 right-2 rounded bg-black/85 px-2 py-0.5 font-mono text-xs font-medium text-white tabular-nums">
                {formatDuration(video.duration_seconds)}
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-col justify-between lg:col-span-7">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <FormatBadge bucket={video.duration_bucket} />
              <span className="rounded-md bg-slate-800 px-2 py-0.5 text-xs text-slate-300">
                {video.category_name}
              </span>
              {video.discovered && (
                <span className="rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 text-xs text-cyan-300">
                  Discovered Hit
                </span>
              )}
              <BreakoutBadge
                value={video.channel_relative_performance}
                peerCount={video.baseline_peer_count}
              />
            </div>

            <h1 className="mt-3 text-xl font-bold leading-snug text-white">{video.title}</h1>

            <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-400">
              {channel ? (
                <Link
                  to={`/channels/${channel.id}`}
                  className="font-semibold text-cyan-300 hover:underline"
                >
                  {channel.title}
                </Link>
              ) : (
                <span>{video.channel_title}</span>
              )}
              <span>•</span>
              <span>
                {channel?.hidden_subscribers
                  ? 'Hidden subscribers'
                  : `${formatCompact(video.subscriber_count)} subscribers`}
              </span>
              <span>•</span>
              <span>Published {formatDateTime(video.published_at)}</span>
              <span>•</span>
              <span>{video.snapshot_count} snapshot(s)</span>
            </div>

            {video.description && (
              <p className="mt-3 line-clamp-3 text-xs leading-relaxed text-slate-400">
                {video.description}
              </p>
            )}
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-800/80 pt-4">
            <a
              href={video.url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-3.5 py-2 text-xs font-semibold text-slate-950 transition hover:bg-cyan-400"
            >
              Watch on YouTube <ExternalLink className="h-3.5 w-3.5" />
            </a>
            <button
              onClick={toggleWatchlist}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3.5 py-2 text-xs font-semibold transition ${
                video.watchlisted
                  ? 'border-amber-500/40 bg-amber-500/15 text-amber-200 hover:bg-amber-500/25'
                  : 'border-slate-700 bg-slate-800/80 text-slate-200 hover:bg-slate-800'
              }`}
            >
              <Star className={`h-3.5 w-3.5 ${video.watchlisted ? 'fill-amber-400 text-amber-400' : ''}`} />
              {video.watchlisted ? 'In Watchlist' : 'Add to Watchlist'}
            </button>
          </div>
        </div>
      </div>

      {/* Metrics Grid */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard label="Observed Views" value={formatNumber(video.view_count)} sub={`As of ${formatDateTime(video.observed_at)}`} />
        <MetricCard
          label="Lifetime Avg VPH"
          value={formatVph(video.avg_views_per_hour)}
          sub={video.age_hours !== null ? `Age: ${video.age_hours.toFixed(1)}h (lifetime average)` : 'Sub-hour or live'}
          accent="text-cyan-300"
        />
        <MetricCard
          label="Observed Interval VPH"
          value={formatVph(video.interval_views_per_hour)}
          sub={
            video.interval_views_per_hour !== null
              ? `Measured over ${video.interval_hours?.toFixed(1)}h interval`
              : `Insufficient data (${video.snapshot_count} snapshot)`
          }
          accent="text-emerald-300"
        />
        <MetricCard
          label="Channel Breakout"
          value={
            video.channel_relative_performance !== null
              ? `${video.channel_relative_performance.toFixed(2)}x`
              : '—'
          }
          sub={
            video.baseline_median_avg_vph !== null
              ? `Median ${formatVph(video.baseline_median_avg_vph)} (${video.baseline_peer_count} peers)`
              : `Needs >=3 same-format peers (${video.baseline_peer_count} found)`
          }
          accent="text-emerald-300"
        />
        <MetricCard label="Likes" value={formatNumber(video.like_count)} sub="Public like count" />
        <MetricCard label="Comments" value={formatNumber(video.comment_count)} sub="Public comment count" />
        <MetricCard
          label="Views / Subscribers"
          value={video.views_to_subscriber_ratio !== null ? `${video.views_to_subscriber_ratio.toFixed(2)}x` : '—'}
          sub="Views / current channel subs"
        />
        <MetricCard
          label="Engagement Rate"
          value={formatPercent(video.engagement_pct)}
          sub="100 × (likes + comments) / views"
        />
      </div>

      {/* Research Notes (saved to SQLite watchlist) */}
      <div className="rounded-xl border border-slate-800/80 bg-[#101726]/80 p-5">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-white">Research Notes</h2>
          <span className="text-[11px] text-slate-500">
            Saving notes automatically adds this video to your local SQLite watchlist
          </span>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            type="text"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Add angle, hook, packaging, or topic notes..."
            className="flex-1 rounded-lg border border-slate-700/80 bg-[#090d16] px-3 py-2 text-sm text-slate-100 placeholder-slate-500 outline-none focus:border-cyan-500/60"
          />
          <button
            onClick={saveNotes}
            disabled={savingNotes}
            className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-cyan-500/30 bg-cyan-500/15 px-4 py-2 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" />
            {savingNotes ? 'Saving...' : 'Save Note'}
          </button>
        </div>
      </div>

      {/* Historical Snapshots Chart & Table */}
      <div className="rounded-xl border border-slate-800/80 bg-[#101726]/80 p-5">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-cyan-400" />
            <div>
              <h2 className="text-sm font-semibold text-white">Observed Snapshot History</h2>
              <p className="text-xs text-slate-400">
                Actual point-in-time observations stored in SQLite (no fabricated history)
              </p>
            </div>
          </div>
          <span className="font-mono text-xs text-slate-400">{snapshots.length} snapshot(s)</span>
        </div>

        {snapshots.length >= 2 ? (
          <div className="space-y-4">
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                  <defs>
                    <linearGradient id="viewsGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#22d3ee" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#22d3ee" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                  <XAxis dataKey="label" tick={{ fill: '#94a3b8', fontSize: 11 }} />
                  <YAxis
                    tick={{ fill: '#94a3b8', fontSize: 11 }}
                    tickFormatter={(v) => formatCompact(v)}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      border: '1px solid #1e293b',
                      borderRadius: '8px',
                      fontSize: '12px',
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="views"
                    name="Views"
                    stroke="#22d3ee"
                    strokeWidth={2}
                    fill="url(#viewsGrad)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="py-2 pr-4">Observed At</th>
                    <th className="py-2 pr-4 text-right">Views</th>
                    <th className="py-2 pr-4 text-right">Delta Views</th>
                    <th className="py-2 pr-4 text-right">Interval (h)</th>
                    <th className="py-2 text-right">Interval VPH</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 font-mono tabular-nums">
                  {snapshots.map((s) => (
                    <tr key={s.observed_at}>
                      <td className="py-2 pr-4 font-sans text-slate-300">
                        {formatDateTime(s.observed_at)}
                      </td>
                      <td className="py-2 pr-4 text-right text-slate-200">
                        {formatNumber(s.view_count)}
                      </td>
                      <td className="py-2 pr-4 text-right text-emerald-300">
                        {s.delta_views !== null ? `+${formatNumber(s.delta_views)}` : '—'}
                      </td>
                      <td className="py-2 pr-4 text-right text-slate-400">
                        {s.interval_hours !== null ? `${s.interval_hours.toFixed(2)}h` : '—'}
                      </td>
                      <td className="py-2 text-right font-semibold text-cyan-300">
                        {formatVph(s.interval_views_per_hour)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          <div className="flex items-start gap-3 rounded-lg border border-slate-800 bg-[#0b1120] p-4 text-xs text-slate-400">
            <Clock className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
            <div>
              <p className="font-medium text-slate-200">
                Single snapshot recorded ({formatDateTime(snapshots[0]?.observed_at)})
              </p>
              <p className="mt-1">
                Signal does not fabricate historical trajectories. Click{' '}
                <strong className="text-slate-200">Refresh Data</strong> in the top bar after some
                time has passed (or run <code className="text-cyan-300">yt refresh</code>) to
                accumulate additional snapshots for growth curves and interval velocity.
              </p>
            </div>
          </div>
        )}
      </div>

      {/* Channel Baseline Peers */}
      <div className="rounded-xl border border-slate-800/80 bg-[#101726]/80 p-5">
        <div className="mb-3 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-white">Channel Baseline Peers</h2>
            <p className="text-xs text-slate-400">
              Same-channel, same-duration-bucket ({video.duration_bucket}) recent uploads used to
              compute the breakout median
            </p>
          </div>
          <span className="text-xs text-slate-400">{peers.length} valid peer(s)</span>
        </div>

        {peers.length === 0 ? (
          <div className="flex items-center gap-2 rounded-lg border border-slate-800 bg-[#0b1120] p-4 text-xs text-slate-400">
            <Info className="h-4 w-4 text-slate-500" />
            No valid same-format baseline peers are stored for this channel.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-2 pr-4">Peer Video</th>
                  <th className="py-2 pr-4 text-right">Duration</th>
                  <th className="py-2 pr-4 text-right">Views</th>
                  <th className="py-2 pr-4 text-right">Lifetime VPH</th>
                  <th className="py-2 text-right">Published</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {peers.map((p) => (
                  <tr key={p.id} className="hover:bg-slate-800/30">
                    <td className="max-w-[420px] py-2.5 pr-4">
                      <Link
                        to={`/videos/${p.id}`}
                        className="line-clamp-1 font-medium text-slate-200 hover:text-cyan-300"
                      >
                        {p.title}
                      </Link>
                    </td>
                    <td className="py-2.5 pr-4 text-right font-mono text-slate-400 tabular-nums">
                      {formatDuration(p.duration_seconds)}
                    </td>
                    <td className="py-2.5 pr-4 text-right font-mono text-slate-200 tabular-nums">
                      {formatCompact(p.view_count)}
                    </td>
                    <td className="py-2.5 pr-4 text-right font-mono text-cyan-300 tabular-nums">
                      {formatVph(p.avg_views_per_hour)}
                    </td>
                    <td className="py-2.5 text-right text-slate-400">
                      {formatDateTime(p.published_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

function MetricCard({
  label,
  value,
  sub,
  accent = 'text-white',
}: {
  label: string;
  value: string;
  sub: string;
  accent?: string;
}) {
  return (
    <div className="rounded-xl border border-slate-800/80 bg-[#101726]/80 p-4">
      <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">{label}</div>
      <div className={`mt-1.5 font-mono text-xl font-bold tabular-nums ${accent}`}>{value}</div>
      <div className="mt-1 text-[11px] text-slate-500">{sub}</div>
    </div>
  );
}
