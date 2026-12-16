import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, ArrowUpRight, Clock, Save, Star } from 'lucide-react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../api';
import { CHART_TOOLTIP_STYLE, TOKENS } from '../design/tokens';
import type { ChannelDetailResponse } from '../types';
import {
  formatCompact,
  formatDateTime,
  formatDuration,
  formatNumber,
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

export function ChannelDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { refreshVersion, bumpRefresh } = useAppContext();

  const [data, setData] = useState<ChannelDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notes, setNotes] = useState('');
  const [savingNotes, setSavingNotes] = useState(false);

  const load = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getChannelDetail(id);
      setData(res);
      setNotes(res.channel.watchlist_notes ?? '');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load channel.');
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load, refreshVersion]);

  const toggleWatchlist = async () => {
    if (!data) return;
    const { channel } = data;
    if (channel.watchlisted) {
      await api.removeChannelWatchlist(channel.id);
      setData({ ...data, channel: { ...channel, watchlisted: false, watchlist_notes: null } });
    } else {
      await api.addChannelWatchlist(channel.id, notes);
      setData({ ...data, channel: { ...channel, watchlisted: true, watchlist_notes: notes } });
    }
    bumpRefresh();
  };

  const saveNotes = async () => {
    if (!data) return;
    setSavingNotes(true);
    try {
      await api.addChannelWatchlist(data.channel.id, notes);
      setData({
        ...data,
        channel: { ...data.channel, watchlisted: true, watchlist_notes: notes },
      });
      bumpRefresh();
    } finally {
      setSavingNotes(false);
    }
  };

  if (loading) return <LoadingState label="Loading channel..." />;
  if (error || !data) {
    return (
      <div className="space-y-4">
        <button
          onClick={() => navigate(-1)}
          className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-[#64748B] hover:text-[#0F172A]"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back
        </button>
        <ErrorBanner message={error || 'Channel not found.'} onRetry={load} />
      </div>
    );
  }

  const { channel, snapshots, videos } = data;
  const chartData = snapshots.map((s) => ({
    label: formatDateTime(s.observed_at),
    views: s.view_count,
  }));

  return (
    <div className="space-y-8">
      <button
        type="button"
        onClick={() => navigate(-1)}
        className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-[#64748B] transition hover:text-[#0F172A]"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back
      </button>

      {/* Channel Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[28px] font-semibold leading-tight tracking-[-0.03em] text-[#0F172A]">
            {channel.title}
          </h1>
          <p className="mt-1 font-mono text-[12px] text-[#64748B]">{channel.id}</p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={toggleWatchlist}
            className={`inline-flex h-8 items-center gap-1.5 rounded-[7px] border px-3 text-[12.5px] font-medium transition ${
              channel.watchlisted
                ? 'border-[#F59E0B]/35 bg-[#FEF3C7]/70 text-[#92400E]'
                : 'surface-control text-[#334155] hover:border-slate-900/[0.18] hover:text-[#0F172A]'
            }`}
          >
            <Star
              className={`h-3.5 w-3.5 ${
                channel.watchlisted ? 'fill-[#F59E0B] text-[#D97706]' : 'text-[#64748B]'
              }`}
            />
            {channel.watchlisted ? 'Watchlisted' : 'Watchlist'}
          </button>
          <a
            href={channel.url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex h-8 items-center gap-1.5 rounded-[7px] bg-[#0F172A] px-3.5 text-[12.5px] font-medium text-white shadow-xs transition hover:bg-[#1E293B]"
          >
            Open Channel <ArrowUpRight className="h-3.5 w-3.5" />
          </a>
        </div>
      </div>

      <MetricStrip
        items={[
          {
            label: 'Subscribers',
            value: channel.hidden_subscribers ? 'Hidden' : formatCompact(channel.subscriber_count),
            sub: 'Current rounded count',
          },
          {
            label: 'Total Views',
            value: formatCompact(channel.view_count),
            sub: `${formatNumber(channel.video_count)} public uploads`,
          },
          {
            label: 'Tracked Videos',
            value: String(channel.tracked_videos),
            sub: `${channel.discovered_videos} discovered · ${channel.short_form_videos}S / ${channel.long_form_videos}L`,
          },
          {
            label: 'Median VPH',
            value: formatVph(channel.median_avg_vph),
            sub:
              channel.max_channel_relative_performance !== null
                ? `Top breakout ${channel.max_channel_relative_performance.toFixed(1)}x`
                : 'No breakout baseline',
            emphasis: 'accent',
          },
        ]}
      />

      {/* Inline Notes */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <span className="shrink-0 text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
          Note
        </span>
        <input
          type="text"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="Channel research notes (saving adds channel to watchlist)..."
          className="surface-control h-9 flex-1 rounded-[7px] px-3 text-[13px] text-[#0F172A] placeholder-[#94A3B8] outline-none transition focus:border-[#4F46E5]/50 focus:ring-2 focus:ring-[#4F46E5]/10"
        />
        <button
          type="button"
          onClick={saveNotes}
          disabled={savingNotes}
          className="surface-control inline-flex h-9 items-center justify-center gap-1.5 rounded-[7px] px-3.5 text-[12.5px] font-medium text-[#0F172A] transition hover:border-slate-900/[0.18] hover:bg-white"
        >
          <Save className="h-3.5 w-3.5 text-[#4F46E5]" />
          Save
        </button>
      </div>

      {/* Snapshot History */}
      <section className="space-y-3">
        <div className="flex items-baseline justify-between">
          <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
            Channel Snapshot History
          </h2>
          <span className="font-mono text-[12px] text-[#64748B]">
            {snapshots.length} snapshot(s)
          </span>
        </div>
        {snapshots.length >= 2 ? (
          <div className="surface-glass rounded-[12px] p-6">
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                  <CartesianGrid
                    strokeDasharray="3 3"
                    stroke={TOKENS.chart.grid}
                    vertical={false}
                  />
                  <XAxis
                    dataKey="label"
                    tick={{ fill: TOKENS.chart.axis, fontSize: 11.5 }}
                    axisLine={{ stroke: TOKENS.border.subtle }}
                    tickLine={false}
                  />
                  <YAxis
                    tick={{ fill: TOKENS.chart.axis, fontSize: 11.5 }}
                    axisLine={false}
                    tickLine={false}
                    tickFormatter={(v) => formatCompact(v)}
                  />
                  <Tooltip contentStyle={CHART_TOOLTIP_STYLE} />
                  <Line
                    type="monotone"
                    dataKey="views"
                    name="Channel Views"
                    stroke={TOKENS.chart.primary}
                    strokeWidth={2}
                    dot={{ r: 3.5, fill: TOKENS.chart.primary, strokeWidth: 0 }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        ) : (
          <div className="surface-glass flex items-center gap-2.5 rounded-[10px] p-4 text-[13px] text-[#475569]">
            <Clock className="h-4 w-4 shrink-0 text-[#64748B]" />
            <span>
              1 channel snapshot recorded ({formatDateTime(snapshots[0]?.observed_at)}). Click{' '}
              <span className="font-medium text-[#0F172A]">Refresh</span> later to track channel
              growth over time.
            </span>
          </div>
        )}
      </section>

      {/* Channel Videos Table */}
      <section className="space-y-3">
        <div className="flex items-baseline justify-between">
          <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
            Tracked Videos
          </h2>
          <span className="font-mono text-[12px] text-[#64748B]">{videos.length} videos</span>
        </div>

        <div className="surface-glass overflow-hidden rounded-[12px]">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead>
                <tr className="border-b border-slate-900/[0.065] bg-[#F8FAFC]/80 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                  <th className="py-2.5 pl-4 pr-4">Title</th>
                  <th className="px-3 py-2.5">Format</th>
                  <th className="px-3 py-2.5 text-right">Duration</th>
                  <th className="px-3 py-2.5 text-right">Views</th>
                  <th className="px-3 py-2.5 text-right">Lifetime VPH</th>
                  <th className="py-2.5 pl-3 pr-4 text-right">Breakout</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-900/[0.055]">
                {videos.map((v) => (
                  <tr key={v.id} className="transition-colors hover:bg-[#4F46E5]/[0.028]">
                    <td className="max-w-[440px] py-3 pl-4 pr-4">
                      <Link
                        to={`/videos/${v.id}`}
                        className="line-clamp-1 font-medium text-[#0F172A] hover:text-[#4F46E5]"
                      >
                        {v.title}
                      </Link>
                    </td>
                    <td className="px-3 py-3">
                      <FormatBadge bucket={v.duration_bucket} />
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-[12.5px] text-[#64748B] tabular-nums">
                      {formatDuration(v.duration_seconds)}
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-[12.5px] font-medium text-[#0F172A] tabular-nums">
                      {formatNumber(v.view_count)}
                    </td>
                    <td className="px-3 py-3 text-right font-mono text-[12.5px] text-[#334155] tabular-nums">
                      {formatVph(v.avg_views_per_hour)}
                    </td>
                    <td className="py-3 pl-3 pr-4 text-right">
                      <BreakoutBadge
                        value={v.channel_relative_performance}
                        peerCount={v.baseline_peer_count}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </div>
  );
}
