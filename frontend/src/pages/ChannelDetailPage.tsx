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
          className="inline-flex items-center gap-1.5 text-[12px] text-[#8A8A93] hover:text-white"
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
        className="inline-flex items-center gap-1.5 text-[12px] font-medium text-[#71717A] transition hover:text-[#F3F3F5]"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back
      </button>

      {/* Channel Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-medium tracking-[-0.025em] text-[#F3F3F5]">
            {channel.title}
          </h1>
          <p className="mt-1 font-mono text-[11.5px] text-[#6E6E77]">{channel.id}</p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={toggleWatchlist}
            className={`inline-flex h-8 items-center gap-1.5 rounded-[6px] border px-3 text-[12px] font-medium transition ${
              channel.watchlisted
                ? 'border-[#EAB308]/30 bg-[#EAB308]/10 text-[#FDE047]'
                : 'border-white/[0.10] bg-[#111113] text-[#D4D4D8] hover:border-white/[0.18] hover:text-white'
            }`}
          >
            <Star
              className={`h-3.5 w-3.5 ${
                channel.watchlisted ? 'fill-[#EAB308] text-[#EAB308]' : 'text-[#8A8A93]'
              }`}
            />
            {channel.watchlisted ? 'Watchlisted' : 'Watchlist'}
          </button>
          <a
            href={channel.url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex h-8 items-center gap-1.5 rounded-[6px] bg-[#F3F3F5] px-3 text-[12px] font-medium text-[#0A0A0B] transition hover:bg-white"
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
        <span className="shrink-0 text-[11.5px] font-medium uppercase tracking-[0.06em] text-[#6E6E77]">
          Note
        </span>
        <input
          type="text"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="Channel research notes (saving adds channel to watchlist)..."
          className="h-8 flex-1 rounded-[6px] border border-white/[0.08] bg-[#111113] px-3 text-[12.5px] text-[#F3F3F5] placeholder-[#52525B] outline-none transition focus:border-[#818CF8]/60"
        />
        <button
          type="button"
          onClick={saveNotes}
          disabled={savingNotes}
          className="inline-flex h-8 items-center justify-center gap-1.5 rounded-[6px] border border-white/[0.10] bg-[#111113] px-3 text-[12px] font-medium text-[#E4E4E7] transition hover:border-white/[0.18] hover:bg-white/[0.04]"
        >
          <Save className="h-3.5 w-3.5 text-[#A5B4FC]" />
          Save
        </button>
      </div>

      {/* Snapshot History */}
      <section className="space-y-3 border-t border-white/[0.07] pt-6">
        <div className="flex items-baseline justify-between">
          <h2 className="text-[13px] font-medium text-[#F3F3F5]">Channel Snapshot History</h2>
          <span className="font-mono text-[11.5px] text-[#71717A]">
            {snapshots.length} snapshot(s)
          </span>
        </div>
        {snapshots.length >= 2 ? (
          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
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
                <Line
                  type="monotone"
                  dataKey="views"
                  name="Channel Views"
                  stroke={TOKENS.chart.primary}
                  strokeWidth={1.75}
                  dot={{ r: 3, fill: TOKENS.chart.primary, strokeWidth: 0 }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <div className="flex items-center gap-2.5 rounded-[6px] border border-white/[0.07] bg-[#111113] p-3.5 text-[12.5px] text-[#8A8A93]">
            <Clock className="h-3.5 w-3.5 shrink-0 text-[#71717A]" />
            <span>
              1 channel snapshot recorded ({formatDateTime(snapshots[0]?.observed_at)}). Click{' '}
              <span className="text-[#E4E4E7]">Refresh</span> later to track channel growth over
              time.
            </span>
          </div>
        )}
      </section>

      {/* Channel Videos Table */}
      <section className="space-y-3 border-t border-white/[0.07] pt-6">
        <div className="flex items-baseline justify-between">
          <h2 className="text-[13px] font-medium text-[#F3F3F5]">Tracked Videos</h2>
          <span className="font-mono text-[11.5px] text-[#71717A]">{videos.length} videos</span>
        </div>

        <div className="overflow-x-auto border-y border-white/[0.07]">
          <table className="w-full text-left text-[12.5px]">
            <thead>
              <tr className="border-b border-white/[0.07] text-[11px] font-medium uppercase tracking-[0.06em] text-[#6E6E77]">
                <th className="py-2 pr-4">Title</th>
                <th className="px-3 py-2">Format</th>
                <th className="px-3 py-2 text-right">Duration</th>
                <th className="px-3 py-2 text-right">Views</th>
                <th className="px-3 py-2 text-right">Lifetime VPH</th>
                <th className="py-2 pl-3 text-right">Breakout</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.05]">
              {videos.map((v) => (
                <tr key={v.id} className="hover:bg-white/[0.025]">
                  <td className="max-w-[440px] py-2.5 pr-4">
                    <Link
                      to={`/videos/${v.id}`}
                      className="line-clamp-1 font-medium text-[#EDEDEF] hover:text-[#A5B4FC]"
                    >
                      {v.title}
                    </Link>
                  </td>
                  <td className="px-3 py-2.5">
                    <FormatBadge bucket={v.duration_bucket} />
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-[12px] text-[#71717A] tabular-nums">
                    {formatDuration(v.duration_seconds)}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-[12px] text-[#D4D4D8] tabular-nums">
                    {formatNumber(v.view_count)}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-[12px] text-[#E4E4E7] tabular-nums">
                    {formatVph(v.avg_views_per_hour)}
                  </td>
                  <td className="py-2.5 pl-3 text-right">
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
      </section>
    </div>
  );
}
