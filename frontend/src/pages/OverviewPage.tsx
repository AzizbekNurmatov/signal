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
  ComplianceBanner,
  EmptyState,
  ErrorBanner,
  FormatBadge,
  LoadingState,
  MetricStrip,
  PageHeader,
} from '../components/Badges';
import { CollectionHealthPanel } from '../components/CollectionHealthPanel';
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
      <div className="space-y-6">
        {data?.collection_health && (
          <CollectionHealthPanel health={data.collection_health} compact />
        )}
        <EmptyState
          title="No videos collected yet"
          description={'Run `yt collect --mode discover` or `yt schedule` for live YouTube collection, or `yt dev --demo` for isolated synthetic demo data.'}
        />
      </div>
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
            <span className="font-mono font-medium text-[#0F172A]">{kpis.discovered_videos}</span>{' '}
            discovered videos and{' '}
            <span className="font-mono font-medium text-[#0F172A]">
              {kpis.total_videos - kpis.discovered_videos}
            </span>{' '}
            channel baseline uploads.
          </>
        }
      />

      <ComplianceBanner compliance={data.compliance} />

      {data.collection_health && (
        <CollectionHealthPanel health={data.collection_health} compact />
      )}

      {/* Unified Glass Metric Strip */}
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
                : 'Needs 2+ snapshots · refresh later',
            emphasis: kpis.videos_with_interval_growth > 0 ? 'positive' : 'default',
          },
        ]}
      />

      {/* Analytical Band — single cohesive glass surface split internally */}
      <div className="surface-glass grid divide-y divide-slate-900/[0.06] overflow-hidden rounded-[12px] lg:grid-cols-12 lg:divide-x lg:divide-y-0">
        <div className="p-6 lg:col-span-8">
          <div className="mb-5 flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
                Category Distribution
              </h2>
              <p className="mt-0.5 text-[12.5px] text-[#64748B]">
                Discovered hits compared with total tracked videos
              </p>
            </div>
            <div className="flex items-center gap-4 text-[12px] text-[#64748B]">
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-[3px] bg-[#4F46E5]" />
                Discovered
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-[3px] bg-[#CBD5E1]" />
                Total Tracked
              </span>
            </div>
          </div>

          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={data.category_breakdown.slice(0, 8)}
                margin={{ top: 4, right: 8, left: -16, bottom: 20 }}
                barGap={4}
              >
                <CartesianGrid
                  strokeDasharray="3 3"
                  stroke={TOKENS.chart.grid}
                  vertical={false}
                />
                <XAxis
                  dataKey="category_name"
                  tick={{ fill: TOKENS.chart.axis, fontSize: 11.5 }}
                  axisLine={{ stroke: TOKENS.border.subtle }}
                  tickLine={false}
                  interval={0}
                  angle={-14}
                  textAnchor="end"
                  height={46}
                />
                <YAxis
                  tick={{ fill: TOKENS.chart.axis, fontSize: 11.5 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  cursor={{ fill: 'rgba(79, 70, 229, 0.04)' }}
                  contentStyle={CHART_TOOLTIP_STYLE}
                />
                <Bar
                  dataKey="discovered_count"
                  name="Discovered"
                  fill={TOKENS.chart.primary}
                  radius={[3, 3, 0, 0]}
                  maxBarSize={24}
                />
                <Bar
                  dataKey="video_count"
                  name="Total Tracked"
                  fill={TOKENS.chart.secondary}
                  radius={[3, 3, 0, 0]}
                  maxBarSize={24}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="flex flex-col justify-between bg-[#F8FAFC]/55 p-6 lg:col-span-4">
          <div>
            <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
              Format Split
            </h2>
            <p className="mt-0.5 text-[12.5px] text-[#64748B]">
              Separated by duration bucket (&le;180s vs &gt;180s)
            </p>

            <div className="mt-6 space-y-5">
              {data.format_breakdown.map((item) => {
                const pct =
                  kpis.total_videos > 0
                    ? Math.round((item.all_count / kpis.total_videos) * 100)
                    : 0;
                const isShort = item.bucket === '<=180s';
                return (
                  <div key={item.bucket} className="space-y-2">
                    <div className="flex items-baseline justify-between text-[13px]">
                      <span className="font-medium text-[#0F172A]">{item.label}</span>
                      <span className="font-mono text-[12px] text-[#64748B] tabular-nums">
                        {item.discovered_count} disc · {pct}%
                      </span>
                    </div>
                    <div className="h-2 overflow-hidden rounded-full bg-slate-900/[0.07]">
                      <div
                        className={`h-full rounded-full ${
                          isShort ? 'bg-[#4F46E5]' : 'bg-[#94A3B8]'
                        }`}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <p className="mt-6 border-t border-slate-900/[0.06] pt-4 text-[12px] leading-relaxed text-[#64748B]">
            YouTube Data API v3 does not expose a guaranteed Shorts flag. Signal uses{' '}
            <code className="rounded bg-slate-900/[0.05] px-1 py-0.5 text-[11px] text-[#334155]">
              &le;180s
            </code>{' '}
            as a short-form proxy and compares breakout peers strictly within the same duration
            bucket.
          </p>
        </div>
      </div>

      {/* Preview Lists: Top Breakout & Top Velocity */}
      <div className="grid gap-8 xl:grid-cols-2">
        {/* Top Breakout */}
        <div>
          <div className="mb-3 flex items-baseline justify-between">
            <div>
              <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
                Top Breakout Outliers
              </h2>
              <p className="mt-0.5 text-[12.5px] text-[#64748B]">
                Highest multiple vs. same-channel recent peers
              </p>
            </div>
            <Link
              to="/breakout"
              className="inline-flex items-center gap-1 text-[12.5px] font-medium text-[#4F46E5] transition hover:text-[#3730A3]"
            >
              View all <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          <div className="surface-glass divide-y divide-slate-900/[0.055] overflow-hidden rounded-[12px]">
            {data.top_breakout.map((v) => (
              <div
                key={v.id}
                className="group flex items-center justify-between gap-3 px-4 py-3 transition-colors hover:bg-[#4F46E5]/[0.028]"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <Link
                    to={`/videos/${v.id}`}
                    className="relative h-11 w-[78px] shrink-0 overflow-hidden rounded-[5px] bg-[#E2E8F0] ring-1 ring-slate-900/[0.08]"
                  >
                    {v.thumbnail_url && (
                      <img src={v.thumbnail_url} alt="" className="h-full w-full object-cover" />
                    )}
                    {v.duration_seconds !== null && (
                      <span className="absolute bottom-0.5 right-0.5 rounded-[2px] bg-slate-950/80 px-1 font-mono text-[9px] text-white">
                        {formatDuration(v.duration_seconds)}
                      </span>
                    )}
                  </Link>
                  <div className="min-w-0">
                    <Link
                      to={`/videos/${v.id}`}
                      className="line-clamp-1 text-[13.5px] font-medium text-[#0F172A] transition-colors hover:text-[#4F46E5]"
                    >
                      {v.title}
                    </Link>
                    <div className="mt-0.5 flex items-center gap-1.5 text-[12px] text-[#64748B]">
                      <span className="truncate font-medium text-[#475569]">{v.channel_title}</span>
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
                    className="text-[#94A3B8] transition hover:text-[#0F172A]"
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
              <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
                {usingInterval ? 'Top Observed Velocity' : 'Top Lifetime Average VPH'}
              </h2>
              <p className="mt-0.5 text-[12.5px] text-[#64748B]">
                {usingInterval
                  ? 'Ranked by observed interval views/hour'
                  : 'Ranked by lifetime average views/hour (1 snapshot)'}
              </p>
            </div>
            <Link
              to="/trending"
              className="inline-flex items-center gap-1 text-[12.5px] font-medium text-[#4F46E5] transition hover:text-[#3730A3]"
            >
              View all <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          <div className="surface-glass divide-y divide-slate-900/[0.055] overflow-hidden rounded-[12px]">
            {data.top_trending.map((v) => (
              <div
                key={v.id}
                className="group flex items-center justify-between gap-3 px-4 py-3 transition-colors hover:bg-[#4F46E5]/[0.028]"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <Link
                    to={`/videos/${v.id}`}
                    className="relative h-11 w-[78px] shrink-0 overflow-hidden rounded-[5px] bg-[#E2E8F0] ring-1 ring-slate-900/[0.08]"
                  >
                    {v.thumbnail_url && (
                      <img src={v.thumbnail_url} alt="" className="h-full w-full object-cover" />
                    )}
                    {v.duration_seconds !== null && (
                      <span className="absolute bottom-0.5 right-0.5 rounded-[2px] bg-slate-950/80 px-1 font-mono text-[9px] text-white">
                        {formatDuration(v.duration_seconds)}
                      </span>
                    )}
                  </Link>
                  <div className="min-w-0">
                    <Link
                      to={`/videos/${v.id}`}
                      className="line-clamp-1 text-[13.5px] font-medium text-[#0F172A] transition-colors hover:text-[#4F46E5]"
                    >
                      {v.title}
                    </Link>
                    <div className="mt-0.5 flex items-center gap-1.5 text-[12px] text-[#64748B]">
                      <span className="truncate font-medium text-[#475569]">{v.channel_title}</span>
                      <span>·</span>
                      <span>{formatRelativeAge(v.published_at)}</span>
                      <FormatBadge bucket={v.duration_bucket} />
                    </div>
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <span
                    className={`font-mono text-[12.5px] font-semibold tabular-nums ${
                      usingInterval ? 'text-[#059669]' : 'text-[#0F172A]'
                    }`}
                  >
                    {formatVph(usingInterval ? v.interval_views_per_hour : v.avg_views_per_hour)}
                  </span>
                  <a
                    href={v.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-[#94A3B8] transition hover:text-[#0F172A]"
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
