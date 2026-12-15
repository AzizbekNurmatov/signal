import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, Clock, ExternalLink, Save, Star } from 'lucide-react';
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
import type { ChannelDetailResponse } from '../types';
import {
  formatCompact,
  formatDateTime,
  formatDuration,
  formatNumber,
  formatVph,
} from '../utils/format';
import { BreakoutBadge, ErrorBanner, FormatBadge, LoadingState } from '../components/Badges';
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

  if (loading) return <LoadingState label="Loading channel details..." />;
  if (error || !data) {
    return (
      <div className="space-y-4">
        <button
          onClick={() => navigate(-1)}
          className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-white"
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
    subscribers: s.subscriber_count,
    views: s.view_count,
  }));

  return (
    <div className="space-y-6">
      <button
        onClick={() => navigate(-1)}
        className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-400 hover:text-cyan-300"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back
      </button>

      {/* Channel Header */}
      <div className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-slate-800/80 bg-[#101726]/80 p-5">
        <div>
          <h1 className="text-2xl font-bold text-white">{channel.title}</h1>
          <p className="mt-1 font-mono text-xs text-slate-500">{channel.id}</p>
          <div className="mt-3 flex flex-wrap gap-4 text-xs text-slate-300">
            <span>
              Subscribers:{' '}
              <strong className="font-mono text-white">
                {channel.hidden_subscribers ? 'Hidden' : formatCompact(channel.subscriber_count)}
              </strong>
            </span>
            <span>
              Total Views:{' '}
              <strong className="font-mono text-white">{formatCompact(channel.view_count)}</strong>
            </span>
            <span>
              Tracked Videos:{' '}
              <strong className="font-mono text-white">{channel.tracked_videos}</strong> (
              {channel.discovered_videos} discovered)
            </span>
            <span>
              Median VPH:{' '}
              <strong className="font-mono text-cyan-300">{formatVph(channel.median_avg_vph)}</strong>
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            onClick={toggleWatchlist}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3.5 py-2 text-xs font-semibold transition ${
              channel.watchlisted
                ? 'border-amber-500/40 bg-amber-500/15 text-amber-200'
                : 'border-slate-700 bg-slate-800/80 text-slate-200 hover:bg-slate-800'
            }`}
          >
            <Star
              className={`h-3.5 w-3.5 ${channel.watchlisted ? 'fill-amber-400 text-amber-400' : ''}`}
            />
            {channel.watchlisted ? 'Watchlisted' : 'Watchlist Channel'}
          </button>
          <a
            href={channel.url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
          >
            YouTube <ExternalLink className="h-3.5 w-3.5" />
          </a>
        </div>
      </div>

      {/* Notes */}
      <div className="rounded-xl border border-slate-800/80 bg-[#101726]/80 p-4">
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            type="text"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Channel research notes (saving adds channel to watchlist)..."
            className="flex-1 rounded-lg border border-slate-700/80 bg-[#090d16] px-3 py-2 text-sm text-slate-100 placeholder-slate-500 outline-none focus:border-cyan-500/60"
          />
          <button
            onClick={saveNotes}
            disabled={savingNotes}
            className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-cyan-500/30 bg-cyan-500/15 px-4 py-2 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25"
          >
            <Save className="h-3.5 w-3.5" />
            Save Note
          </button>
        </div>
      </div>

      {/* Channel Snapshot History */}
      <div className="rounded-xl border border-slate-800/80 bg-[#101726]/80 p-5">
        <h2 className="mb-3 text-sm font-semibold text-white">Channel Snapshot History</h2>
        {snapshots.length >= 2 ? (
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData}>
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
                <Line
                  type="monotone"
                  dataKey="views"
                  name="Channel Views"
                  stroke="#818cf8"
                  strokeWidth={2}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <div className="flex items-center gap-2.5 rounded-lg border border-slate-800 bg-[#0b1120] p-3.5 text-xs text-slate-400">
            <Clock className="h-4 w-4 text-amber-400" />
            <span>
              1 channel snapshot recorded ({formatDateTime(snapshots[0]?.observed_at)}). Run Refresh
              Data later to plot channel growth over time.
            </span>
          </div>
        )}
      </div>

      {/* Channel Videos */}
      <div className="overflow-hidden rounded-xl border border-slate-800/80 bg-[#101726]/80">
        <div className="border-b border-slate-800/80 px-5 py-3.5">
          <h2 className="text-sm font-semibold text-white">
            Tracked Videos ({videos.length})
          </h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 bg-[#0c1220] text-slate-400">
                <th className="px-4 py-2.5">Title</th>
                <th className="px-4 py-2.5">Format</th>
                <th className="px-4 py-2.5 text-right">Duration</th>
                <th className="px-4 py-2.5 text-right">Views</th>
                <th className="px-4 py-2.5 text-right">Lifetime VPH</th>
                <th className="px-4 py-2.5 text-right">Breakout</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {videos.map((v) => (
                <tr key={v.id} className="hover:bg-slate-800/30">
                  <td className="max-w-[420px] px-4 py-2.5">
                    <Link
                      to={`/videos/${v.id}`}
                      className="line-clamp-1 font-medium text-slate-100 hover:text-cyan-300"
                    >
                      {v.title}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5">
                    <FormatBadge bucket={v.duration_bucket} />
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-400 tabular-nums">
                    {formatDuration(v.duration_seconds)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-200 tabular-nums">
                    {formatNumber(v.view_count)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-cyan-300 tabular-nums">
                    {formatVph(v.avg_views_per_hour)}
                  </td>
                  <td className="px-4 py-2.5 text-right">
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
    </div>
  );
}
