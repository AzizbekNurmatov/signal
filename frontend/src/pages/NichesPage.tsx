import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, Info } from 'lucide-react';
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
import { CHART_TOOLTIP_STYLE, TOKENS } from '../design/tokens';
import type { NicheItem, NicheTrendsResponse } from '../types';
import { formatCompact, formatVph } from '../utils/format';
import {
  ComplianceBanner,
  EmptyState,
  ErrorBanner,
  LoadingState,
  MetricStrip,
  PageHeader,
  SegmentedControl,
} from '../components/Badges';
import { useAppContext } from '../components/Layout';

export function NichesPage() {
  const { refreshVersion } = useAppContext();
  const [data, setData] = useState<NicheTrendsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<'categories' | 'topics'>('categories');

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.getNicheTrends());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load niche trends.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load, refreshVersion]);

  if (loading) return <LoadingState label="Aggregating niche and topic trends..." />;
  if (error) return <ErrorBanner message={error} onRetry={load} />;
  if (!data || data.dataset_context.tracked_videos === 0) {
    return (
      <EmptyState
        title="No niche data yet"
        description="Run discovery across queries or categories to compare niche performance over time."
      />
    );
  }

  const rows: NicheItem[] = tab === 'categories' ? data.categories : data.topics;
  const chartRows = rows.slice(0, 8).map((r) => ({
    name: r.name.length > 22 ? `${r.name.slice(0, 21)}…` : r.name,
    medianVph: r.median_recent_vph ?? 0,
    positiveSignals: r.breakout_count + r.accelerating_count + r.emerging_count,
  }));

  return (
    <div className="space-y-8">
      <PageHeader
        title="Niche Intelligence"
        description="Category and discovery-topic performance across your tracked dataset, separating sample additions from observed velocity."
        actions={
          <SegmentedControl
            value={tab}
            onChange={setTab}
            options={[
              { id: 'categories', label: `Categories (${data.categories.length})` },
              { id: 'topics', label: `Discovery Topics (${data.topics.length})` },
            ]}
          />
        }
      />

      <ComplianceBanner compliance={data.compliance} />

      <MetricStrip
        items={[
          {
            label: 'Tracked Sample',
            value: data.dataset_context.tracked_videos.toLocaleString(),
            sub: `${data.dataset_context.videos_with_history.toLocaleString()} with ≥2 snapshots`,
          },
          {
            label: 'New in Sample (24h)',
            value: data.dataset_context.newly_discovered_24h.toLocaleString(),
            sub: 'Sample composition change',
          },
          {
            label: 'New in Sample (7d)',
            value: data.dataset_context.newly_discovered_7d.toLocaleString(),
            sub: 'Newly discovered videos',
          },
          {
            label: 'Tracked Niches',
            value: `${data.categories.length} / ${data.topics.length}`,
            sub: 'Categories / discovery topics',
            emphasis: 'accent',
          },
        ]}
      />

      {/* Dataset boundary disclosure */}
      <div className="flex items-start gap-2.5 rounded-[10px] border border-slate-900/[0.08] bg-white/70 px-4 py-3 text-[12.5px] text-[#475569]">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#4F46E5]" />
        <span>{data.dataset_context.note}</span>
      </div>

      {rows.length === 0 ? (
        <EmptyState
          title={`No ${tab === 'categories' ? 'categories' : 'discovery topics'} available`}
          description="Collect videos using `yt discover` or `yt collect --mode discover` to populate this view."
        />
      ) : (
        <>
          {/* Comparative Bar Chart */}
          <div className="surface-glass rounded-[12px] p-6">
            <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
              <div>
                <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
                  Median Observed Velocity by {tab === 'categories' ? 'Category' : 'Topic'}
                </h2>
                <p className="mt-0.5 text-[12.5px] text-[#64748B]">
                  Observed interval VPH across videos with 2+ snapshots (top 8 niches)
                </p>
              </div>
            </div>
            <div className="h-60">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartRows} margin={{ top: 4, right: 12, left: -12, bottom: 20 }}>
                  <CartesianGrid
                    strokeDasharray="3 3"
                    stroke={TOKENS.chart.grid}
                    vertical={false}
                  />
                  <XAxis
                    dataKey="name"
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
                    tickFormatter={(v) => formatCompact(v)}
                  />
                  <Tooltip
                    cursor={{ fill: 'rgba(79, 70, 229, 0.04)' }}
                    contentStyle={CHART_TOOLTIP_STYLE}
                  />
                  <Bar
                    dataKey="medianVph"
                    name="Median Observed VPH"
                    fill={TOKENS.chart.primary}
                    radius={[4, 4, 0, 0]}
                    maxBarSize={32}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Niche Comparison Table */}
          <div className="surface-glass overflow-hidden rounded-[12px]">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[920px] border-collapse text-left text-[13px]">
                <thead>
                  <tr className="border-b border-slate-900/[0.065] bg-[#F8FAFC]/80 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                    <th className="py-3 pl-4 pr-4">{tab === 'categories' ? 'Category' : 'Discovery Topic'}</th>
                    <th className="px-3 py-3 text-right">Tracked (Hist.)</th>
                    <th
                      className="px-3 py-3 text-right"
                      title="Newly added to local tracked sample (sample change, not velocity)"
                    >
                      New 24h / 7d
                    </th>
                    <th className="px-3 py-3 text-right">Median Obs. VPH</th>
                    <th className="px-3 py-3 text-right">Vel. Ratio</th>
                    <th className="px-3 py-3 text-right">Breakouts</th>
                    <th className="px-3 py-3 text-right">Rising</th>
                    <th className="py-3 pl-3 pr-4 text-right">Declining</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-900/[0.055]">
                  {rows.map((r) => (
                    <tr key={r.id} className="transition-colors hover:bg-[#4F46E5]/[0.028]">
                      <td className="py-3 pl-4 pr-4">
                        <div className="flex items-center gap-2">
                          <span className="font-medium text-[#0F172A]">{r.name}</span>
                          {r.sample_size_warning && (
                            <span
                              title={`Small historical sample (${r.videos_with_history} videos with >=2 snapshots)`}
                              className="inline-flex items-center gap-1 rounded-[4px] border border-[#D97706]/25 bg-[#FFFBEB] px-1.5 py-[1px] text-[10.5px] font-medium text-[#B45309]"
                            >
                              <AlertTriangle className="h-3 w-3" /> Low n
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-3 py-3 text-right font-mono text-[12.5px] text-[#334155] tabular-nums">
                        {r.tracked_videos}{' '}
                        <span className="text-[#94A3B8]">({r.videos_with_history})</span>
                      </td>
                      <td className="px-3 py-3 text-right font-mono text-[12.5px] text-[#64748B] tabular-nums">
                        +{r.newly_discovered_24h} / +{r.newly_discovered_7d}
                      </td>
                      <td className="px-3 py-3 text-right font-mono text-[12.5px] font-medium text-[#059669] tabular-nums">
                        {formatVph(r.median_recent_vph)}
                      </td>
                      <td className="px-3 py-3 text-right font-mono text-[12.5px] text-[#475569] tabular-nums">
                        {r.median_velocity_ratio !== null
                          ? `${r.median_velocity_ratio.toFixed(2)}x`
                          : '—'}
                      </td>
                      <td className="px-3 py-3 text-right font-mono text-[12.5px] tabular-nums">
                        <span className="font-semibold text-[#4F46E5]">{r.breakout_count}</span>
                        {r.breakout_rate_pct !== null && (
                          <span className="ml-1 text-[11px] text-[#94A3B8]">
                            ({r.breakout_rate_pct}%)
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-3 text-right font-mono text-[12.5px] text-[#059669] tabular-nums">
                        {r.emerging_count + r.accelerating_count}
                      </td>
                      <td className="py-3 pl-3 pr-4 text-right font-mono text-[12.5px] text-[#DC2626] tabular-nums">
                        {r.declining_count}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
