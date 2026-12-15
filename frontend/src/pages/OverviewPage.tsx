import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  ArrowRight,
  ExternalLink,
  Flame,
  Info,
  TrendingUp,
  Users,
  Video,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../api';
import type { OverviewResponse } from '../types';
import { formatCompact, formatDuration, formatRelativeAge, formatVph } from '../utils/format';
import { BreakoutBadge, EmptyState, ErrorBanner, FormatBadge, LoadingState } from '../components/Badges';
import { useAppContext } from '../components/Layout';

export function OverviewPage() {
  const { refreshVersion } = useAppContext();
  const [data, setData] = useState<OverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.getOverview());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load overview.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load, refreshVersion]);

  if (loading) return <LoadingState label="Loading Signal overview..." />;
  if (error) return <ErrorBanner message={error} onRetry={load} />;
  if (!data || data.kpis.total_videos === 0) {
    return (
      <EmptyState
        title="No videos collected yet"
        description={'Run `yt discover --query "space exploration"` or `yt demo` in the CLI to populate the local SQLite database.'}
      />
    );
  }

  const { kpis } = data;
  const usingInterval = data.trending_metric_used === 'interval_views_per_hour';

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white">Research Overview</h1>
        <p className="mt-1 text-sm text-slate-400">
          Local snapshot analytics across{' '}
          <span className="font-medium text-slate-200">{kpis.discovered_videos}</span> discovered
          videos and{' '}
          <span className="font-medium text-slate-200">
            {kpis.total_videos - kpis.discovered_videos}
          </span>{' '}
          channel baseline uploads.
        </p>
      </div>

      {/* KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-xl border border-slate-800/80 bg-[#101726]/80 p-5">
          <div className="flex items-center justify-between text-xs font-medium text-slate-400">
            <span>Discovered Videos</span>
            <Video className="h-4 w-4 text-cyan-400" />
          </div>
          <div className="mt-2 text-2xl font-bold text-white tabular-nums">
            {kpis.discovered_videos.toLocaleString()}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {kpis.total_videos.toLocaleString()} total incl. channel baselines
          </div>
        </div>

        <div className="rounded-xl border border-slate-800/80 bg-[#101726]/80 p-5">
          <div className="flex items-center justify-between text-xs font-medium text-slate-400">
            <span>Tracked Channels</span>
            <Users className="h-4 w-4 text-indigo-400" />
          </div>
          <div className="mt-2 text-2xl font-bold text-white tabular-nums">
            {kpis.total_channels.toLocaleString()}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {kpis.videos_with_breakout_baseline.toLocaleString()} videos with &ge;3 baseline peers
          </div>
        </div>

        <div className="rounded-xl border border-slate-800/80 bg-[#101726]/80 p-5">
          <div className="flex items-center justify-between text-xs font-medium text-slate-400">
            <span>Median Lifetime VPH</span>
            <TrendingUp className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="mt-2 text-2xl font-bold text-white tabular-nums">
            {formatVph(kpis.median_discovered_vph)}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {formatCompact(kpis.total_discovered_views)} combined views (discovered)
          </div>
        </div>

        <div className="rounded-xl border border-slate-800/80 bg-[#101726]/80 p-5">
          <div className="flex items-center justify-between text-xs font-medium text-slate-400">
            <span>Observed Interval Growth</span>
            <Activity className="h-4 w-4 text-amber-400" />
          </div>
          <div className="mt-2 text-2xl font-bold text-white tabular-nums">
            {kpis.videos_with_interval_growth.toLocaleString()}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {kpis.videos_with_interval_growth > 0
              ? `${kpis.total_snapshots.toLocaleString()} total snapshots stored`
              : 'Needs 2+ snapshots — click Refresh Data later'}
          </div>
        </div>
      </div>

      {/* Charts Row */}
      <div className="grid gap-4 lg:grid-cols-3">
        {/* Category Distribution */}
        <div className="rounded-xl border border-slate-800/80 bg-[#101726]/80 p-5 lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-white">Category Distribution</h2>
              <p className="text-xs text-slate-400">
                Discovered hits vs total tracked videos per YouTube category
              </p>
            </div>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={data.category_breakdown.slice(0, 8)}
                margin={{ top: 4, right: 12, left: -12, bottom: 24 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                <XAxis
                  dataKey="category_name"
                  tick={{ fill: '#94a3b8', fontSize: 11 }}
                  axisLine={{ stroke: '#1e293b' }}
                  tickLine={false}
                  interval={0}
                  angle={-15}
                  textAnchor="end"
                  height={48}
                />
                <YAxis
                  tick={{ fill: '#94a3b8', fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    border: '1px solid #1e293b',
                    borderRadius: '8px',
                    fontSize: '12px',
                  }}
                />
                <Bar dataKey="discovered_count" name="Discovered" fill="#22d3ee" radius={[4, 4, 0, 0]} />
                <Bar dataKey="video_count" name="Total Tracked" fill="#334155" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Format Breakdown */}
        <div className="flex flex-col justify-between rounded-xl border border-slate-800/80 bg-[#101726]/80 p-5">
          <div>
            <h2 className="text-sm font-semibold text-white">Format Split</h2>
            <p className="text-xs text-slate-400">
              Separated by duration bucket (&le;180s vs &gt;180s)
            </p>

            <div className="mt-5 space-y-4">
              {data.format_breakdown.map((item) => {
                const pct =
                  kpis.total_videos > 0
                    ? Math.round((item.all_count / kpis.total_videos) * 100)
                    : 0;
                const isShort = item.bucket === '<=180s';
                return (
                  <div key={item.bucket} className="space-y-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-slate-200">{item.label}</span>
                      <span className="font-mono text-slate-400 tabular-nums">
                        {item.discovered_count} disc / {item.all_count} total ({pct}%)
                      </span>
                    </div>
                    <div className="h-2.5 overflow-hidden rounded-full bg-slate-800">
                      <div
                        className={`h-full rounded-full ${
                          isShort ? 'bg-amber-400' : 'bg-indigo-400'
                        }`}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="mt-6 rounded-lg border border-slate-800 bg-[#0b1120] p-3 text-[11px] leading-relaxed text-slate-400">
            <div className="mb-1 flex items-center gap-1.5 font-medium text-slate-300">
              <Info className="h-3.5 w-3.5 text-cyan-400" />
              Format &amp; Metric Note
            </div>
            YouTube Data API v3 does not expose an explicit Shorts flag. Signal uses the V1{' '}
            <code className="text-slate-200">&le;180s</code> duration bucket as a short-form proxy
            and only compares breakout peers within the same duration bucket.
          </div>
        </div>
      </div>

      {/* Preview Tables */}
      <div className="grid gap-6 xl:grid-cols-2">
        {/* Top Breakout */}
        <div className="rounded-xl border border-slate-800/80 bg-[#101726]/80 p-5">
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Flame className="h-4 w-4 text-emerald-400" />
              <div>
                <h2 className="text-sm font-semibold text-white">Top Breakout Videos</h2>
                <p className="text-xs text-slate-400">
                  Highest channel-relative performance vs recent peers
                </p>
              </div>
            </div>
            <Link
              to="/breakout"
              className="inline-flex items-center gap-1 text-xs font-medium text-cyan-300 hover:text-cyan-200"
            >
              View all <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
          <div className="divide-y divide-slate-800/70">
            {data.top_breakout.map((v) => (
              <div key={v.id} className="flex items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                <div className="flex min-w-0 items-center gap-3">
                  <Link
                    to={`/videos/${v.id}`}
                    className="relative h-11 w-20 shrink-0 overflow-hidden rounded border border-slate-800 bg-slate-900"
                  >
                    {v.thumbnail_url && (
                      <img src={v.thumbnail_url} alt="" className="h-full w-full object-cover" />
                    )}
                    {v.duration_seconds !== null && (
                      <span className="absolute bottom-0.5 right-0.5 rounded bg-black/80 px-1 font-mono text-[9px] text-white">
                        {formatDuration(v.duration_seconds)}
                      </span>
                    )}
                  </Link>
                  <div className="min-w-0">
                    <Link
                      to={`/videos/${v.id}`}
                      className="line-clamp-1 text-xs font-medium text-slate-100 hover:text-cyan-300"
                    >
                      {v.title}
                    </Link>
                    <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-slate-400">
                      <span className="truncate">{v.channel_title}</span>
                      <span>•</span>
                      <span>{formatCompact(v.view_count)} views</span>
                      <FormatBadge bucket={v.duration_bucket} />
                    </div>
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <BreakoutBadge
                    value={v.channel_relative_performance}
                    peerCount={v.baseline_peer_count}
                  />
                  <a
                    href={v.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-slate-500 hover:text-white"
                  >
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Top Velocity / Trending */}
        <div className="rounded-xl border border-slate-800/80 bg-[#101726]/80 p-5">
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <TrendingUp className="h-4 w-4 text-cyan-400" />
              <div>
                <h2 className="text-sm font-semibold text-white">
                  {usingInterval ? 'Top Observed Velocity' : 'Top Lifetime Average VPH'}
                </h2>
                <p className="text-xs text-slate-400">
                  {usingInterval
                    ? 'Ranked by observed interval views/hour between snapshots'
                    : 'Ranked by lifetime average views/hour (1 snapshot collected so far)'}
                </p>
              </div>
            </div>
            <Link
              to="/trending"
              className="inline-flex items-center gap-1 text-xs font-medium text-cyan-300 hover:text-cyan-200"
            >
              View all <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
          <div className="divide-y divide-slate-800/70">
            {data.top_trending.map((v) => (
              <div key={v.id} className="flex items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                <div className="flex min-w-0 items-center gap-3">
                  <Link
                    to={`/videos/${v.id}`}
                    className="relative h-11 w-20 shrink-0 overflow-hidden rounded border border-slate-800 bg-slate-900"
                  >
                    {v.thumbnail_url && (
                      <img src={v.thumbnail_url} alt="" className="h-full w-full object-cover" />
                    )}
                    {v.duration_seconds !== null && (
                      <span className="absolute bottom-0.5 right-0.5 rounded bg-black/80 px-1 font-mono text-[9px] text-white">
                        {formatDuration(v.duration_seconds)}
                      </span>
                    )}
                  </Link>
                  <div className="min-w-0">
                    <Link
                      to={`/videos/${v.id}`}
                      className="line-clamp-1 text-xs font-medium text-slate-100 hover:text-cyan-300"
                    >
                      {v.title}
                    </Link>
                    <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-slate-400">
                      <span className="truncate">{v.channel_title}</span>
                      <span>•</span>
                      <span>{formatRelativeAge(v.published_at)}</span>
                      <FormatBadge bucket={v.duration_bucket} />
                    </div>
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-cyan-300 tabular-nums">
                    {formatVph(usingInterval ? v.interval_views_per_hour : v.avg_views_per_hour)}
                  </span>
                  <a
                    href={v.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-slate-500 hover:text-white"
                  >
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
