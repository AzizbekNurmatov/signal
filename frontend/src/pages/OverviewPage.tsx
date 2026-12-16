import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, ArrowUpRight } from 'lucide-react';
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
import { CHART_TOOLTIP_STYLE, TOKENS } from '../design/tokens';
import { formatCompact, formatDuration, formatRelativeAge, formatVph } from '../utils/format';
import {
  BreakoutBadge,
  EmptyState,
  ErrorBanner,
  FormatBadge,
  LoadingState,
  MetricStrip,
  PageHeader,
} from '../components/Badges';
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

  if (loading) return <LoadingState label="Loading overview..." />;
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
    <div className="space-y-8">
      <PageHeader
        title="Overview"
        description={
          <>
            Local snapshot analytics across{' '}
            <span className="font-mono text-[#D4D4D8]">{kpis.discovered_videos}</span> discovered
            videos and{' '}
            <span className="font-mono text-[#D4D4D8]">
              {kpis.total_videos - kpis.discovered_videos}
            </span>{' '}
            baseline uploads.
          </>
        }
      />

      {/* Swiss-grid typographic metric strip — no card clutter or icons */}
      <MetricStrip
        items={[
          {
            label: 'Discovered Videos',
            value: kpis.discovered_videos.toLocaleString(),
            sub: `${kpis.total_videos.toLocaleString()} total incl. baselines`,
          },
          {
            label: 'Tracked Channels',
            value: kpis.total_channels.toLocaleString(),
            sub: `${kpis.videos_with_breakout_baseline.toLocaleString()} videos with ≥3 peers`,
          },
          {
            label: 'Median Lifetime VPH',
            value: formatVph(kpis.median_discovered_vph),
            sub: `${formatCompact(kpis.total_discovered_views)} combined views`,
            emphasis: 'accent',
          },
          {
            label: 'Interval Growth',
            value: kpis.videos_with_interval_growth.toLocaleString(),
            sub:
              kpis.videos_with_interval_growth > 0
                ? `${kpis.total_snapshots.toLocaleString()} snapshots stored`
                : 'Needs 2+ snapshots · run Refresh later',
            emphasis: kpis.videos_with_interval_growth > 0 ? 'positive' : 'default',
          },
        ]}
      />

      {/* Analytical Band: Category Chart + Format Distribution */}
      <div className="grid gap-8 border-b border-white/[0.07] pb-8 lg:grid-cols-12">
        <div className="lg:col-span-8">
          <div className="mb-4 flex items-baseline justify-between">
            <div>
              <h2 className="text-[13px] font-medium text-[#F3F3F5]">Category Distribution</h2>
              <p className="mt-0.5 text-[12px] text-[#71717A]">
                Discovered hits vs. total tracked videos
              </p>
            </div>
            <div className="flex items-center gap-4 text-[11px] text-[#8A8A93]">
              <span className="flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-[2px] bg-[#818CF8]" />
                Discovered
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-[2px] bg-[#27272A] ring-1 ring-white/10" />
                Total Tracked
              </span>
            </div>
          </div>

          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={data.category_breakdown.slice(0, 8)}
                margin={{ top: 4, right: 8, left: -18, bottom: 20 }}
                barGap={3}
              >
                <CartesianGrid
                  strokeDasharray="2 3"
                  stroke={TOKENS.chart.grid}
                  vertical={false}
                />
                <XAxis
                  dataKey="category_name"
                  tick={{ fill: TOKENS.chart.axis, fontSize: 11 }}
                  axisLine={{ stroke: TOKENS.border.subtle }}
                  tickLine={false}
                  interval={0}
                  angle={-14}
                  textAnchor="end"
                  height={44}
                />
                <YAxis
                  tick={{ fill: TOKENS.chart.axis, fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  cursor={{ fill: 'rgba(255,255,255,0.03)' }}
                  contentStyle={CHART_TOOLTIP_STYLE}
                />
                <Bar
                  dataKey="discovered_count"
                  name="Discovered"
                  fill={TOKENS.chart.primary}
                  radius={[2, 2, 0, 0]}
                  maxBarSize={24}
                />
                <Bar
                  dataKey="video_count"
                  name="Total Tracked"
                  fill={TOKENS.chart.secondary}
                  radius={[2, 2, 0, 0]}
                  maxBarSize={24}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="flex flex-col justify-between lg:col-span-4 lg:border-l lg:border-white/[0.06] lg:pl-8">
          <div>
            <h2 className="text-[13px] font-medium text-[#F3F3F5]">Format Split</h2>
            <p className="mt-0.5 text-[12px] text-[#71717A]">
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
                    <div className="flex items-baseline justify-between text-[12px]">
                      <span className="text-[#D4D4D8]">{item.label}</span>
                      <span className="font-mono text-[11.5px] text-[#8A8A93] tabular-nums">
                        {item.discovered_count} disc · {pct}%
                      </span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
                      <div
                        className={`h-full rounded-full ${
                          isShort ? 'bg-[#818CF8]' : 'bg-[#52525B]'
                        }`}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <p className="mt-6 border-t border-white/[0.06] pt-3.5 text-[11.5px] leading-relaxed text-[#71717A]">
            YouTube Data API v3 does not expose a guaranteed Shorts flag. Signal uses{' '}
            <code className="text-[#A1A1AA]">&le;180s</code> as a short-form proxy and compares
            breakout peers strictly within the same duration bucket.
          </p>
        </div>
      </div>

      {/* Preview Lists: Top Breakout & Top Velocity */}
      <div className="grid gap-8 xl:grid-cols-2">
        {/* Top Breakout */}
        <div>
          <div className="mb-3 flex items-baseline justify-between">
            <div>
              <h2 className="text-[13px] font-medium text-[#F3F3F5]">Top Breakout Outliers</h2>
              <p className="mt-0.5 text-[12px] text-[#71717A]">
                Highest multiple vs. same-channel recent peers
              </p>
            </div>
            <Link
              to="/breakout"
              className="inline-flex items-center gap-1 text-[12px] font-medium text-[#A5B4FC] transition hover:text-white"
            >
              View all <ArrowRight className="h-3 w-3" />
            </Link>
          </div>

          <div className="divide-y divide-white/[0.05] border-y border-white/[0.07]">
            {data.top_breakout.map((v) => (
              <div
                key={v.id}
                className="group flex items-center justify-between gap-3 py-2.5 transition-colors hover:bg-white/[0.02]"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <Link
                    to={`/videos/${v.id}`}
                    className="relative h-10 w-[72px] shrink-0 overflow-hidden rounded-[4px] bg-[#161619] ring-1 ring-white/[0.08]"
                  >
                    {v.thumbnail_url && (
                      <img src={v.thumbnail_url} alt="" className="h-full w-full object-cover" />
                    )}
                    {v.duration_seconds !== null && (
                      <span className="absolute bottom-0.5 right-0.5 rounded-[2px] bg-black/80 px-1 font-mono text-[9px] text-white">
                        {formatDuration(v.duration_seconds)}
                      </span>
                    )}
                  </Link>
                  <div className="min-w-0">
                    <Link
                      to={`/videos/${v.id}`}
                      className="line-clamp-1 text-[13px] font-medium text-[#EDEDEF] transition-colors hover:text-[#A5B4FC]"
                    >
                      {v.title}
                    </Link>
                    <div className="mt-0.5 flex items-center gap-1.5 text-[11.5px] text-[#71717A]">
                      <span className="truncate text-[#A1A1AA]">{v.channel_title}</span>
                      <span>·</span>
                      <span className="font-mono tabular-nums">{formatCompact(v.view_count)}</span>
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
                    className="text-[#52525B] transition hover:text-[#F3F3F5]"
                  >
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  </a>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Top Velocity */}
        <div>
          <div className="mb-3 flex items-baseline justify-between">
            <div>
              <h2 className="text-[13px] font-medium text-[#F3F3F5]">
                {usingInterval ? 'Top Observed Velocity' : 'Top Lifetime Average VPH'}
              </h2>
              <p className="mt-0.5 text-[12px] text-[#71717A]">
                {usingInterval
                  ? 'Ranked by observed interval views/hour'
                  : 'Ranked by lifetime average views/hour (1 snapshot)'}
              </p>
            </div>
            <Link
              to="/trending"
              className="inline-flex items-center gap-1 text-[12px] font-medium text-[#A5B4FC] transition hover:text-white"
            >
              View all <ArrowRight className="h-3 w-3" />
            </Link>
          </div>

          <div className="divide-y divide-white/[0.05] border-y border-white/[0.07]">
            {data.top_trending.map((v) => (
              <div
                key={v.id}
                className="group flex items-center justify-between gap-3 py-2.5 transition-colors hover:bg-white/[0.02]"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <Link
                    to={`/videos/${v.id}`}
                    className="relative h-10 w-[72px] shrink-0 overflow-hidden rounded-[4px] bg-[#161619] ring-1 ring-white/[0.08]"
                  >
                    {v.thumbnail_url && (
                      <img src={v.thumbnail_url} alt="" className="h-full w-full object-cover" />
                    )}
                    {v.duration_seconds !== null && (
                      <span className="absolute bottom-0.5 right-0.5 rounded-[2px] bg-black/80 px-1 font-mono text-[9px] text-white">
                        {formatDuration(v.duration_seconds)}
                      </span>
                    )}
                  </Link>
                  <div className="min-w-0">
                    <Link
                      to={`/videos/${v.id}`}
                      className="line-clamp-1 text-[13px] font-medium text-[#EDEDEF] transition-colors hover:text-[#A5B4FC]"
                    >
                      {v.title}
                    </Link>
                    <div className="mt-0.5 flex items-center gap-1.5 text-[11.5px] text-[#71717A]">
                      <span className="truncate text-[#A1A1AA]">{v.channel_title}</span>
                      <span>·</span>
                      <span>{formatRelativeAge(v.published_at)}</span>
                      <FormatBadge bucket={v.duration_bucket} />
                    </div>
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <span
                    className={`font-mono text-[12px] font-medium tabular-nums ${
                      usingInterval ? 'text-[#34D399]' : 'text-[#E4E4E7]'
                    }`}
                  >
                    {formatVph(usingInterval ? v.interval_views_per_hour : v.avg_views_per_hour)}
                  </span>
                  <a
                    href={v.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-[#52525B] transition hover:text-[#F3F3F5]"
                  >
                    <ArrowUpRight className="h-3.5 w-3.5" />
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
