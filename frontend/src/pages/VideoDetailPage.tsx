import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, ArrowUpRight, Clock, Save, Star } from 'lucide-react';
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
import { CHART_TOOLTIP_STYLE, TOKENS } from '../design/tokens';
import type { VideoDetailResponse } from '../types';
import {
  formatCompact,
  formatDateTime,
  formatDuration,
  formatNumber,
  formatPercent,
  formatVph,
} from '../utils/format';
import {
  BreakoutBadge,
  ErrorBanner,
  FormatBadge,
  LoadingState,
  MetricStrip,
} from '../components/Badges';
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
          className="inline-flex items-center gap-1.5 text-[12px] text-[#8A8A93] hover:text-white"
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
  }));

  return (
    <div className="space-y-8">
      <button
        type="button"
        onClick={() => navigate(-1)}
        className="inline-flex items-center gap-1.5 text-[12px] font-medium text-[#71717A] transition hover:text-[#F3F3F5]"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back
      </button>

      {/* Hero Band — clean horizontal layout without heavy card wrapper */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <div className="relative aspect-video overflow-hidden rounded-[6px] bg-[#141417] ring-1 ring-white/[0.08]">
            {video.thumbnail_url ? (
              <img src={video.thumbnail_url} alt="" className="h-full w-full object-cover" />
            ) : (
              <div className="flex h-full items-center justify-center text-[12px] text-[#52525B]">
                No thumbnail
              </div>
            )}
            {video.duration_seconds !== null && (
              <span className="absolute bottom-2 right-2 rounded-[4px] bg-black/85 px-1.5 py-0.5 font-mono text-[11px] font-medium text-white tabular-nums">
                {formatDuration(video.duration_seconds)}
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-col justify-between lg:col-span-7">
          <div>
            <div className="flex flex-wrap items-center gap-2 text-[11.5px]">
              <FormatBadge bucket={video.duration_bucket} />
              <span className="text-[#8A8A93]">{video.category_name}</span>
              {video.discovered && (
                <>
                  <span className="text-[#3F3F46]">·</span>
                  <span className="text-[#A5B4FC]">Discovered</span>
                </>
              )}
              <BreakoutBadge
                value={video.channel_relative_performance}
                peerCount={video.baseline_peer_count}
              />
            </div>

            <h1 className="mt-2.5 text-[20px] font-medium leading-snug tracking-[-0.02em] text-[#F3F3F5]">
              {video.title}
            </h1>

            <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12.5px] text-[#71717A]">
              {channel ? (
                <Link
                  to={`/channels/${channel.id}`}
                  className="font-medium text-[#D4D4D8] transition hover:text-[#A5B4FC]"
                >
                  {channel.title}
                </Link>
              ) : (
                <span className="text-[#D4D4D8]">{video.channel_title}</span>
              )}
              <span>·</span>
              <span className="font-mono text-[12px] tabular-nums">
                {channel?.hidden_subscribers
                  ? 'Hidden subs'
                  : `${formatCompact(video.subscriber_count)} subs`}
              </span>
              <span>·</span>
              <span>Published {formatDateTime(video.published_at)}</span>
              <span>·</span>
              <span className="font-mono text-[12px]">{video.snapshot_count} snap</span>
            </div>

            {video.description && (
              <p className="mt-3 line-clamp-3 text-[12.5px] leading-relaxed text-[#71717A]">
                {video.description}
              </p>
            )}
          </div>

          <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-white/[0.06] pt-4">
            <a
              href={video.url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex h-8 items-center gap-1.5 rounded-[6px] bg-[#F3F3F5] px-3 text-[12px] font-medium text-[#0A0A0B] transition hover:bg-white"
            >
              Watch on YouTube <ArrowUpRight className="h-3.5 w-3.5" />
            </a>
            <button
              type="button"
              onClick={toggleWatchlist}
              className={`inline-flex h-8 items-center gap-1.5 rounded-[6px] border px-3 text-[12px] font-medium transition ${
                video.watchlisted
                  ? 'border-[#EAB308]/30 bg-[#EAB308]/10 text-[#FDE047]'
                  : 'border-white/[0.10] bg-[#111113] text-[#D4D4D8] hover:border-white/[0.18] hover:text-white'
              }`}
            >
              <Star
                className={`h-3.5 w-3.5 ${
                  video.watchlisted ? 'fill-[#EAB308] text-[#EAB308]' : 'text-[#8A8A93]'
                }`}
              />
              {video.watchlisted ? 'Watchlisted' : 'Watchlist'}
            </button>
          </div>
        </div>
      </div>

      {/* Primary & Secondary Metric Strips */}
      <div className="space-y-0">
        <MetricStrip
          items={[
            {
              label: 'Observed Views',
              value: formatNumber(video.view_count),
              sub: `As of ${formatDateTime(video.observed_at)}`,
            },
            {
              label: 'Lifetime Avg VPH',
              value: formatVph(video.avg_views_per_hour),
              sub:
                video.age_hours !== null
                  ? `Age ${video.age_hours.toFixed(1)}h · lifetime average`
                  : 'Sub-hour or live',
            },
            {
              label: 'Interval VPH',
              value: formatVph(video.interval_views_per_hour),
              sub:
                video.interval_views_per_hour !== null
                  ? `Observed over ${video.interval_hours?.toFixed(1)}h`
                  : `Insufficient data (${video.snapshot_count} snapshot)`,
              emphasis: video.interval_views_per_hour !== null ? 'positive' : 'default',
            },
            {
              label: 'Channel Breakout',
              value:
                video.channel_relative_performance !== null
                  ? `${video.channel_relative_performance.toFixed(2)}x`
                  : '—',
              sub:
                video.baseline_median_avg_vph !== null
                  ? `Median ${formatVph(video.baseline_median_avg_vph)} (${video.baseline_peer_count} peers)`
                  : `Needs ≥3 peers (${video.baseline_peer_count} found)`,
              emphasis:
                video.channel_relative_performance !== null &&
                video.channel_relative_performance >= 2
                  ? 'accent'
                  : 'default',
            },
          ]}
        />
        <div className="grid grid-cols-2 divide-y border-b border-white/[0.07] sm:grid-cols-4 sm:divide-x sm:divide-y-0 sm:divide-white/[0.07]">
          {[
            { label: 'Likes', value: formatNumber(video.like_count) },
            { label: 'Comments', value: formatNumber(video.comment_count) },
            {
              label: 'Views / Subs',
              value:
                video.views_to_subscriber_ratio !== null
                  ? `${video.views_to_subscriber_ratio.toFixed(2)}x`
                  : '—',
            },
            { label: 'Engagement', value: formatPercent(video.engagement_pct) },
          ].map((m) => (
            <div key={m.label} className="py-3 first:pl-0 sm:px-5 sm:first:pl-0">
              <div className="text-[11px] font-medium uppercase tracking-[0.06em] text-[#6E6E77]">
                {m.label}
              </div>
              <div className="mt-1 font-mono text-[15px] font-medium text-[#D4D4D8] tabular-nums">
                {m.value}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Inline Research Notes */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <span className="shrink-0 text-[11.5px] font-medium uppercase tracking-[0.06em] text-[#6E6E77]">
          Note
        </span>
        <input
          type="text"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="Add angle, packaging, or topic notes (saving adds video to watchlist)..."
          className="h-8 flex-1 rounded-[6px] border border-white/[0.08] bg-[#111113] px-3 text-[12.5px] text-[#F3F3F5] placeholder-[#52525B] outline-none transition focus:border-[#818CF8]/60"
        />
        <button
          type="button"
          onClick={saveNotes}
          disabled={savingNotes}
          className="inline-flex h-8 items-center justify-center gap-1.5 rounded-[6px] border border-white/[0.10] bg-[#111113] px-3 text-[12px] font-medium text-[#E4E4E7] transition hover:border-white/[0.18] hover:bg-white/[0.04] disabled:opacity-50"
        >
          <Save className="h-3.5 w-3.5 text-[#A5B4FC]" />
          {savingNotes ? 'Saving...' : 'Save'}
        </button>
      </div>

      {/* Historical Snapshots Section */}
      <section className="space-y-4 border-t border-white/[0.07] pt-6">
        <div className="flex items-baseline justify-between">
          <div>
            <h2 className="text-[13px] font-medium text-[#F3F3F5]">Observed Snapshot History</h2>
            <p className="mt-0.5 text-[12px] text-[#71717A]">
              Point-in-time observations stored in SQLite (no fabricated history)
            </p>
          </div>
          <span className="font-mono text-[11.5px] text-[#71717A]">
            {snapshots.length} snapshot(s)
          </span>
        </div>

        {snapshots.length >= 2 ? (
          <div className="space-y-5">
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chartData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                  <defs>
                    <linearGradient id="signalViewsGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor={TOKENS.chart.primary} stopOpacity={0.22} />
                      <stop offset="95%" stopColor={TOKENS.chart.primary} stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid
                    strokeDasharray="2 3"
                    stroke={TOKENS.chart.grid}
                    vertical={false}
                  />
                  <XAxis
                    dataKey="label"
                    tick={{ fill: TOKENS.chart.axis, fontSize: 11 }}
                    axisLine={{ stroke: TOKENS.border.subtle }}
                    tickLine={false}
                  />
                  <YAxis
                    tick={{ fill: TOKENS.chart.axis, fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    tickFormatter={(v) => formatCompact(v)}
                  />
                  <Tooltip contentStyle={CHART_TOOLTIP_STYLE} />
                  <Area
                    type="monotone"
                    dataKey="views"
                    name="Views"
                    stroke={TOKENS.chart.primary}
                    strokeWidth={1.75}
                    fill="url(#signalViewsGrad)"
                    dot={{ r: 3, fill: TOKENS.chart.primary, strokeWidth: 0 }}
                    activeDot={{ r: 4, fill: '#A5B4FC' }}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>

            <div className="overflow-x-auto border-y border-white/[0.07]">
              <table className="w-full text-left text-[12px]">
                <thead>
                  <tr className="border-b border-white/[0.07] text-[11px] font-medium uppercase tracking-[0.06em] text-[#6E6E77]">
                    <th className="py-2 pr-4">Observed</th>
                    <th className="py-2 pr-4 text-right">Views</th>
                    <th className="py-2 pr-4 text-right">Delta</th>
                    <th className="py-2 pr-4 text-right">Interval</th>
                    <th className="py-2 text-right">Interval VPH</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.05] font-mono tabular-nums">
                  {snapshots.map((s) => (
                    <tr key={s.observed_at} className="hover:bg-white/[0.02]">
                      <td className="py-2 pr-4 font-sans text-[#D4D4D8]">
                        {formatDateTime(s.observed_at)}
                      </td>
                      <td className="py-2 pr-4 text-right text-[#E4E4E7]">
                        {formatNumber(s.view_count)}
                      </td>
                      <td className="py-2 pr-4 text-right text-[#34D399]">
                        {s.delta_views !== null ? `+${formatNumber(s.delta_views)}` : '—'}
                      </td>
                      <td className="py-2 pr-4 text-right text-[#71717A]">
                        {s.interval_hours !== null ? `${s.interval_hours.toFixed(2)}h` : '—'}
                      </td>
                      <td className="py-2 text-right text-[#A5B4FC]">
                        {formatVph(s.interval_views_per_hour)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          <div className="flex items-start gap-2.5 rounded-[6px] border border-white/[0.07] bg-[#111113] p-3.5 text-[12.5px] text-[#8A8A93]">
            <Clock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#71717A]" />
            <div>
              <span className="font-medium text-[#D4D4D8]">
                1 snapshot recorded ({formatDateTime(snapshots[0]?.observed_at)}).
              </span>{' '}
              Signal does not fabricate historical curves. Click{' '}
              <span className="text-[#E4E4E7]">Refresh</span> after time has elapsed (or run{' '}
              <code className="text-[#A5B4FC]">yt refresh</code>) to accumulate interval velocity
              observations.
            </div>
          </div>
        )}
      </section>

      {/* Channel Baseline Peers */}
      <section className="space-y-3 border-t border-white/[0.07] pt-6">
        <div className="flex items-baseline justify-between">
          <div>
            <h2 className="text-[13px] font-medium text-[#F3F3F5]">Channel Baseline Peers</h2>
            <p className="mt-0.5 text-[12px] text-[#71717A]">
              Same-channel, same-format ({video.duration_bucket}) recent uploads used for the
              breakout median
            </p>
          </div>
          <span className="font-mono text-[11.5px] text-[#71717A]">{peers.length} peer(s)</span>
        </div>

        {peers.length === 0 ? (
          <p className="text-[12.5px] text-[#71717A]">
            No valid same-format baseline peers are stored for this channel.
          </p>
        ) : (
          <div className="overflow-x-auto border-y border-white/[0.07]">
            <table className="w-full text-left text-[12.5px]">
              <thead>
                <tr className="border-b border-white/[0.07] text-[11px] font-medium uppercase tracking-[0.06em] text-[#6E6E77]">
                  <th className="py-2 pr-4">Peer Video</th>
                  <th className="py-2 pr-4 text-right">Duration</th>
                  <th className="py-2 pr-4 text-right">Views</th>
                  <th className="py-2 pr-4 text-right">Lifetime VPH</th>
                  <th className="py-2 text-right">Published</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.05]">
                {peers.map((p) => (
                  <tr key={p.id} className="hover:bg-white/[0.025]">
                    <td className="max-w-[440px] py-2 pr-4">
                      <Link
                        to={`/videos/${p.id}`}
                        className="line-clamp-1 font-medium text-[#E4E4E7] hover:text-[#A5B4FC]"
                      >
                        {p.title}
                      </Link>
                    </td>
                    <td className="py-2 pr-4 text-right font-mono text-[12px] text-[#71717A] tabular-nums">
                      {formatDuration(p.duration_seconds)}
                    </td>
                    <td className="py-2 pr-4 text-right font-mono text-[12px] text-[#D4D4D8] tabular-nums">
                      {formatCompact(p.view_count)}
                    </td>
                    <td className="py-2 pr-4 text-right font-mono text-[12px] text-[#E4E4E7] tabular-nums">
                      {formatVph(p.avg_views_per_hour)}
                    </td>
                    <td className="py-2 text-right text-[12px] text-[#71717A]">
                      {formatDateTime(p.published_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
