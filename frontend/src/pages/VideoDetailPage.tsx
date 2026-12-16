import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { AlertTriangle, ArrowLeft, ArrowUpRight, Clock, Save, Star } from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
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
  ComplianceBanner,
  ErrorBanner,
  FormatBadge,
  LoadingState,
  MetricStrip,
  TrendBadge,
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
          className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-[#64748B] hover:text-[#0F172A]"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back
        </button>
        <ErrorBanner message={error || 'Video not found.'} onRetry={load} />
      </div>
    );
  }

  const { video, channel, snapshots, baseline_peers: peers, freshness, compliance } = data;
  const chartData = snapshots.map((s) => ({
    label: formatDateTime(s.observed_at),
    views: s.view_count,
    deltaViews: s.delta_views !== null && s.delta_views >= 0 ? s.delta_views : null,
    velocityVph: s.interval_views_per_hour,
  }));
  const firstObserved = snapshots[0]?.observed_at ?? video.first_observed_at;
  const latestObserved = snapshots[snapshots.length - 1]?.observed_at ?? video.observed_at;

  return (
    <div className="space-y-8">
      <button
        type="button"
        onClick={() => navigate(-1)}
        className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-[#64748B] transition hover:text-[#0F172A]"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back
      </button>

      <ComplianceBanner compliance={compliance} />

      {freshness?.is_stale && (
        <div className="flex items-center gap-2 rounded-[9px] border border-[#D97706]/25 bg-[#FFFBEB]/90 px-4 py-2.5 text-[12.5px] text-[#92400E]">
          <AlertTriangle className="h-4 w-4 shrink-0 text-[#D97706]" />
          <span>
            Stale observation: last snapshot was{' '}
            <span className="font-mono font-semibold">
              {freshness.hours_since_last_observation?.toFixed(1)}h
            </span>{' '}
            ago (threshold {freshness.stale_threshold_hours}h). Refresh to capture current velocity.
          </span>
        </div>
      )}

      {/* Hero Glass Surface */}
      <div className="surface-glass grid gap-6 rounded-[12px] p-6 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <div className="relative aspect-video overflow-hidden rounded-[8px] bg-[#E2E8F0] ring-1 ring-slate-900/[0.08]">
            {video.thumbnail_url ? (
              <img src={video.thumbnail_url} alt="" className="h-full w-full object-cover" />
            ) : (
              <div className="flex h-full items-center justify-center text-[12px] text-[#94A3B8]">
                No thumbnail
              </div>
            )}
            {video.duration_seconds !== null && (
              <span className="absolute bottom-2 right-2 rounded-[4px] bg-slate-950/85 px-1.5 py-0.5 font-mono text-[11px] font-medium text-white tabular-nums">
                {formatDuration(video.duration_seconds)}
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-col justify-between lg:col-span-7">
          <div>
            <div className="flex flex-wrap items-center gap-2 text-[12px]">
              <FormatBadge bucket={video.duration_bucket} />
              <span className="font-medium text-[#475569]">{video.category_name}</span>
              {video.discovered && (
                <>
                  <span className="text-[#CBD5E1]">·</span>
                  <span className="font-medium text-[#4F46E5]">Discovered</span>
                </>
              )}
              <BreakoutBadge
                value={video.channel_relative_performance}
                peerCount={video.baseline_peer_count}
              />
              <TrendBadge
                classification={video.trend_classification}
                reason={video.trend_reason}
              />
            </div>

            <h1 className="mt-3 text-[24px] font-semibold leading-snug tracking-[-0.025em] text-[#0F172A]">
              {video.title}
            </h1>

            {video.trend_reason && (
              <p className="mt-1.5 text-[12.5px] text-[#475569]">{video.trend_reason}</p>
            )}

            <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-[#64748B]">
              {channel ? (
                <Link
                  to={`/channels/${channel.id}`}
                  className="font-semibold text-[#0F172A] transition hover:text-[#4F46E5]"
                >
                  {channel.title}
                </Link>
              ) : (
                <span className="font-semibold text-[#0F172A]">{video.channel_title}</span>
              )}
              <span>·</span>
              <span className="font-mono text-[12.5px] tabular-nums">
                {channel?.hidden_subscribers
                  ? 'Hidden subs'
                  : `${formatCompact(video.subscriber_count)} subs`}
              </span>
              <span>·</span>
              <span>Published {formatDateTime(video.published_at)}</span>
              <span>·</span>
              <span className="font-mono text-[12.5px]">{video.snapshot_count} snap</span>
            </div>

            {video.description && (
              <p className="mt-3 line-clamp-3 text-[13px] leading-relaxed text-[#475569]">
                {video.description}
              </p>
            )}
          </div>

          <div className="mt-5 flex flex-wrap items-center gap-2.5 border-t border-slate-900/[0.06] pt-4">
            <a
              href={video.url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex h-8 items-center gap-1.5 rounded-[7px] bg-[#0F172A] px-3.5 text-[12.5px] font-medium text-white shadow-xs transition hover:bg-[#1E293B]"
            >
              Watch on YouTube <ArrowUpRight className="h-3.5 w-3.5" />
            </a>
            <button
              type="button"
              onClick={toggleWatchlist}
              className={`inline-flex h-8 items-center gap-1.5 rounded-[7px] border px-3 text-[12.5px] font-medium transition ${
                video.watchlisted
                  ? 'border-[#F59E0B]/35 bg-[#FEF3C7]/70 text-[#92400E]'
                  : 'surface-control text-[#334155] hover:border-slate-900/[0.18] hover:text-[#0F172A]'
              }`}
            >
              <Star
                className={`h-3.5 w-3.5 ${
                  video.watchlisted ? 'fill-[#F59E0B] text-[#D97706]' : 'text-[#64748B]'
                }`}
              />
              {video.watchlisted ? 'Watchlisted' : 'Watchlist'}
            </button>
          </div>
        </div>
      </div>

      {/* Primary Metric Strip + Compact Secondary Row */}
      <div className="space-y-3">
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

        <div className="grid grid-cols-2 divide-y border-y border-slate-900/[0.06] sm:grid-cols-4 sm:divide-x sm:divide-y-0 sm:divide-slate-900/[0.06]">
          {[
            {
              label: '24h / 7d Gain',
              value:
                video.views_gained_24h !== null
                  ? `+${formatCompact(video.views_gained_24h)}`
                  : '—',
              sub:
                video.views_gained_7d !== null
                  ? `7d: +${formatCompact(video.views_gained_7d)}`
                  : video.growth_pct_24h !== null
                    ? `${video.growth_pct_24h.toFixed(1)}% in 24h`
                    : 'Needs comparable window',
            },
            {
              label: 'Velocity Ratio & Accel',
              value:
                video.velocity_ratio !== null ? `${video.velocity_ratio.toFixed(2)}x` : '—',
              sub:
                video.view_acceleration !== null
                  ? `${video.view_acceleration > 0 ? '+' : ''}${video.view_acceleration.toFixed(1)} VPH/hr`
                  : 'Needs ≥3 snapshots',
            },
            {
              label: 'Likes / Comments',
              value: `${formatCompact(video.like_count)} / ${formatCompact(video.comment_count)}`,
              sub: `Engagement ${formatPercent(video.engagement_pct)}`,
            },
            {
              label: 'Views / Subs',
              value:
                video.views_to_subscriber_ratio !== null
                  ? `${video.views_to_subscriber_ratio.toFixed(2)}x`
                  : '—',
              sub:
                video.observation_span_hours !== null && video.observation_span_hours > 0
                  ? `Tracked ${video.observation_span_hours.toFixed(1)}h`
                  : 'Single observation',
            },
          ].map((m) => (
            <div key={m.label} className="px-4 py-3 first:pl-2 sm:px-6">
              <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                {m.label}
              </div>
              <div className="mt-1 font-mono text-[17px] font-semibold text-[#0F172A] tabular-nums">
                {m.value}
              </div>
              <div className="mt-0.5 text-[11.5px] text-[#64748B]">{m.sub}</div>
            </div>
          ))}
        </div>
      </div>

      {/* Inline Research Note */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <span className="shrink-0 text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
          Note
        </span>
        <input
          type="text"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="Add angle, packaging, or topic notes (saving adds video to watchlist)..."
          className="surface-control h-9 flex-1 rounded-[7px] px-3 text-[13px] text-[#0F172A] placeholder-[#94A3B8] outline-none transition focus:border-[#4F46E5]/50 focus:ring-2 focus:ring-[#4F46E5]/10"
        />
        <button
          type="button"
          onClick={saveNotes}
          disabled={savingNotes}
          className="surface-control inline-flex h-9 items-center justify-center gap-1.5 rounded-[7px] px-3.5 text-[12.5px] font-medium text-[#0F172A] transition hover:border-slate-900/[0.18] hover:bg-white disabled:opacity-50"
        >
          <Save className="h-3.5 w-3.5 text-[#4F46E5]" />
          {savingNotes ? 'Saving...' : 'Save'}
        </button>
      </div>

      {/* Historical Snapshots Section */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
              Observed Snapshot History
            </h2>
            <p className="mt-0.5 text-[12.5px] text-[#64748B]">
              First observed {formatDateTime(firstObserved)} · Latest{' '}
              {formatDateTime(latestObserved)} · Point-in-time SQLite snapshots (no fabricated
              history)
            </p>
          </div>
          <span className="font-mono text-[12px] text-[#64748B]">
            {snapshots.length} snapshot(s)
          </span>
        </div>

        {snapshots.length >= 2 ? (
          <div className="surface-glass space-y-6 overflow-hidden rounded-[12px] p-6">
            <div className="grid gap-6 lg:grid-cols-2">
              <div>
                <div className="mb-2 text-[12px] font-semibold text-[#334155]">
                  Cumulative Views
                </div>
                <div className="h-56">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={chartData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                      <defs>
                        <linearGradient id="signalViewsGradLight" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor={TOKENS.chart.primary} stopOpacity={0.18} />
                          <stop offset="95%" stopColor={TOKENS.chart.primary} stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid
                        strokeDasharray="3 3"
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
                        name="Cumulative Views"
                        stroke={TOKENS.chart.primary}
                        strokeWidth={2}
                        fill="url(#signalViewsGradLight)"
                        dot={{ r: 3.5, fill: TOKENS.chart.primary, strokeWidth: 0 }}
                        activeDot={{ r: 5, fill: '#4338CA' }}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div>
                <div className="mb-2 text-[12px] font-semibold text-[#334155]">
                  Interval Views Gained &amp; Observed Velocity (VPH)
                </div>
                <div className="h-56">
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart
                      data={chartData}
                      margin={{ top: 8, right: 12, left: -12, bottom: 0 }}
                    >
                      <CartesianGrid
                        strokeDasharray="3 3"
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
                        yAxisId="left"
                        tick={{ fill: TOKENS.chart.axis, fontSize: 11 }}
                        axisLine={false}
                        tickLine={false}
                        tickFormatter={(v) => formatCompact(v)}
                      />
                      <YAxis
                        yAxisId="right"
                        orientation="right"
                        tick={{ fill: '#059669', fontSize: 11 }}
                        axisLine={false}
                        tickLine={false}
                        tickFormatter={(v) => formatCompact(v)}
                      />
                      <Tooltip contentStyle={CHART_TOOLTIP_STYLE} />
                      <Bar
                        yAxisId="left"
                        dataKey="deltaViews"
                        name="Views Gained"
                        fill={TOKENS.chart.secondary}
                        radius={[3, 3, 0, 0]}
                        maxBarSize={28}
                      />
                      <Line
                        yAxisId="right"
                        type="monotone"
                        dataKey="velocityVph"
                        name="Observed VPH"
                        stroke="#059669"
                        strokeWidth={2}
                        dot={{ r: 3.5, fill: '#059669', strokeWidth: 0 }}
                        connectNulls={false}
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>

            <div className="overflow-x-auto border-t border-slate-900/[0.06] pt-4">
              <table className="w-full text-left text-[12.5px]">
                <thead>
                  <tr className="border-b border-slate-900/[0.06] text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                    <th className="py-2 pr-4">Observed</th>
                    <th className="py-2 pr-4 text-right">Views</th>
                    <th className="py-2 pr-4 text-right">Delta</th>
                    <th className="py-2 pr-4 text-right">Interval</th>
                    <th className="py-2 pr-4 text-right">Observed VPH</th>
                    <th className="py-2 text-right">Accel (VPH/h)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-900/[0.05] font-mono tabular-nums">
                  {snapshots.map((s) => (
                    <tr key={s.observed_at}>
                      <td className="py-2.5 pr-4 font-sans text-[#334155]">
                        {formatDateTime(s.observed_at)}
                      </td>
                      <td className="py-2.5 pr-4 text-right font-medium text-[#0F172A]">
                        {formatNumber(s.view_count)}
                      </td>
                      <td className="py-2.5 pr-4 text-right text-[#059669]">
                        {s.delta_views !== null
                          ? `${s.delta_views >= 0 ? '+' : ''}${formatNumber(s.delta_views)}`
                          : '—'}
                      </td>
                      <td className="py-2.5 pr-4 text-right text-[#64748B]">
                        {s.interval_hours !== null ? `${s.interval_hours.toFixed(2)}h` : '—'}
                      </td>
                      <td className="py-2.5 pr-4 text-right font-semibold text-[#4F46E5]">
                        {formatVph(s.interval_views_per_hour)}
                      </td>
                      <td className="py-2.5 text-right text-[#475569]">
                        {s.acceleration !== null
                          ? `${s.acceleration > 0 ? '+' : ''}${s.acceleration.toFixed(2)}`
                          : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          <div className="surface-glass flex items-start gap-2.5 rounded-[10px] p-4 text-[13px] text-[#475569]">
            <Clock className="mt-0.5 h-4 w-4 shrink-0 text-[#64748B]" />
            <div>
              <span className="font-semibold text-[#0F172A]">
                1 snapshot recorded ({formatDateTime(snapshots[0]?.observed_at)}).
              </span>{' '}
              Signal does not fabricate historical curves. Click{' '}
              <span className="font-medium text-[#0F172A]">Refresh</span> after time has elapsed (or
              run{' '}
              <code className="rounded bg-slate-900/[0.05] px-1 py-0.5 text-[12px] text-[#4F46E5]">
                yt refresh
              </code>
              ) to accumulate interval velocity observations.
            </div>
          </div>
        )}
      </section>

      {/* Channel Baseline Peers */}
      <section className="space-y-3">
        <div className="flex items-baseline justify-between">
          <div>
            <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
              Channel Baseline Peers
            </h2>
            <p className="mt-0.5 text-[12.5px] text-[#64748B]">
              Same-channel, same-format ({video.duration_bucket}) recent uploads used for the
              breakout median
            </p>
          </div>
          <span className="font-mono text-[12px] text-[#64748B]">{peers.length} peer(s)</span>
        </div>

        {peers.length === 0 ? (
          <p className="text-[13px] text-[#64748B]">
            No valid same-format baseline peers are stored for this channel.
          </p>
        ) : (
          <div className="surface-glass overflow-hidden rounded-[12px]">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[13px]">
                <thead>
                  <tr className="border-b border-slate-900/[0.065] bg-[#F8FAFC]/80 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                    <th className="py-2.5 pl-4 pr-4">Peer Video</th>
                    <th className="px-3 py-2.5 text-right">Duration</th>
                    <th className="px-3 py-2.5 text-right">Views</th>
                    <th className="px-3 py-2.5 text-right">Lifetime VPH</th>
                    <th className="py-2.5 pl-3 pr-4 text-right">Published</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-900/[0.055]">
                  {peers.map((p) => (
                    <tr key={p.id} className="transition-colors hover:bg-[#4F46E5]/[0.028]">
                      <td className="max-w-[440px] py-2.5 pl-4 pr-4">
                        <Link
                          to={`/videos/${p.id}`}
                          className="line-clamp-1 font-medium text-[#0F172A] hover:text-[#4F46E5]"
                        >
                          {p.title}
                        </Link>
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-[12.5px] text-[#64748B] tabular-nums">
                        {formatDuration(p.duration_seconds)}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-[12.5px] font-medium text-[#0F172A] tabular-nums">
                        {formatCompact(p.view_count)}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-[12.5px] text-[#334155] tabular-nums">
                        {formatVph(p.avg_views_per_hour)}
                      </td>
                      <td className="py-2.5 pl-3 pr-4 text-right text-[12px] text-[#64748B]">
                        {formatDateTime(p.published_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
