import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  Edit3,
  ExternalLink,
  Info,
  X,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../api';
import {
  BreakoutBadge,
  ComplianceBanner,
  EmptyState,
  ErrorBanner,
  FormatBadge,
  LoadingState,
  MetricStrip,
  TrendBadge,
} from '../components/Badges';
import { CHART_TOOLTIP_STYLE, TOKENS } from '../design/tokens';
import type { NicheRadarDetailResponse, NicheRadarHistoryResponse } from '../types';
import { formatCompact, formatDateTime, formatVph } from '../utils/format';

const COMPONENT_LABELS: Record<string, string> = {
  demand: 'Demand & Audience Interest',
  momentum: 'Observed Growth & Momentum',
  small_creator_success: 'Small Creator Success',
  breakout_frequency: 'Breakout Frequency',
  competitive_accessibility: 'Sampled Competitive Accessibility',
};

const CONFIDENCE_LABELS: Record<string, string> = {
  sample_size: 'Sample Size',
  unique_creators: 'Unique Creators',
  metadata_completeness: 'Metadata Completeness',
  observation_history: 'Observation History',
  data_freshness: 'Data Freshness',
  baseline_availability: 'Channel Baseline Coverage',
};

export function NicheDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [detail, setDetail] = useState<NicheRadarDetailResponse | null>(null);
  const [history, setHistory] = useState<NicheRadarHistoryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [editingName, setEditingName] = useState(false);
  const [nameDraft, setNameDraft] = useState('');
  const [savingName, setSavingName] = useState(false);

  const load = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      const [det, hist] = await Promise.all([
        api.getNicheRadarDetail(id),
        api.getNicheRadarHistory(id),
      ]);
      setDetail(det);
      setHistory(hist);
      setNameDraft(det.niche.name);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load niche detail.');
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  const handleSaveRename = async () => {
    if (!id) return;
    setSavingName(true);
    try {
      const res = await api.renameNiche(id, nameDraft.trim() || null);
      setDetail((prev) =>
        prev
          ? {
              ...prev,
              niche: {
                ...prev.niche,
                name: res.display_label,
                custom_label: res.custom_label,
              },
            }
          : prev,
      );
      setEditingName(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to rename niche.');
    } finally {
      setSavingName(false);
    }
  };

  if (loading) return <LoadingState label="Loading niche intelligence..." />;
  if (error || !detail) {
    return (
      <div className="space-y-4">
        <Link
          to="/niche-radar"
          className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-[#475569] hover:text-[#0F172A]"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Niche Radar
        </Link>
        <ErrorBanner message={error || 'Niche not found.'} onRetry={load} />
      </div>
    );
  }

  const {
    niche,
    score_breakdown,
    confidence_breakdown,
    creator_segments,
    pattern_analysis,
    format_distribution,
    successful_videos,
    successful_small_creators,
    related_niches,
  } = detail;

  const historyChartData = (history?.points ?? []).map((p, idx) => ({
    label: p.observed_at ? new Date(p.observed_at).toLocaleDateString() : `Run ${idx + 1}`,
    opportunity: p.opportunity_score,
    medianViews: p.median_views,
    confidence: p.confidence_score,
  }));

  const segmentChartData = (creator_segments.segments ?? []).map((s) => ({
    label: s.label,
    medianViews: s.median_views ?? 0,
    videos: s.video_count,
    breakouts: s.breakout_count,
  }));

  return (
    <div className="space-y-7">
      {/* Breadcrumb + Header */}
      <div className="space-y-3">
        <Link
          to="/niche-radar"
          className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-[#475569] transition hover:text-[#0F172A]"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Niche Radar
        </Link>

        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-2">
            {editingName ? (
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={nameDraft}
                  onChange={(e) => setNameDraft(e.target.value)}
                  placeholder={niche.auto_label}
                  className="surface-control h-9 w-80 rounded-[7px] px-3 text-[16px] font-semibold text-[#0F172A] focus:border-[#4F46E5] focus:outline-none"
                />
                <button
                  type="button"
                  disabled={savingName}
                  onClick={handleSaveRename}
                  className="inline-flex h-9 items-center gap-1 rounded-[7px] bg-[#0F172A] px-3 text-[12.5px] font-medium text-white hover:bg-[#1E293B]"
                >
                  <Check className="h-3.5 w-3.5" /> Save
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setNameDraft(niche.name);
                    setEditingName(false);
                  }}
                  className="surface-control inline-flex h-9 items-center rounded-[7px] px-2.5 text-[#64748B] hover:text-[#0F172A]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-[28px] font-semibold leading-tight tracking-[-0.03em] text-[#0F172A]">
                  {niche.name}
                </h1>
                <button
                  type="button"
                  onClick={() => setEditingName(true)}
                  title="Rename niche"
                  className="rounded-[6px] p-1.5 text-[#94A3B8] transition hover:bg-slate-900/[0.05] hover:text-[#0F172A]"
                >
                  <Edit3 className="h-4 w-4" />
                </button>
                <span className="rounded-[5px] bg-slate-900/[0.05] px-2 py-0.5 text-[11.5px] font-medium text-[#475569]">
                  {niche.broad_category}
                </span>
                <span className="rounded-[5px] border border-slate-900/[0.09] px-2 py-0.5 font-mono text-[11px] text-[#64748B]">
                  {niche.content_type === 'short_form' ? 'Shorts (≤3m)' : 'Long-Form (>3m)'}
                </span>
              </div>
            )}

            <p className="max-w-3xl text-[13.5px] leading-relaxed text-[#475569]">
              {niche.description}
            </p>

            {niche.keywords.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                {niche.keywords.map((kw) => (
                  <span
                    key={kw}
                    className="rounded-full border border-slate-900/[0.08] bg-white/80 px-2.5 py-0.5 font-mono text-[11px] text-[#475569]"
                  >
                    {kw}
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="text-right font-mono text-[11.5px] text-[#64748B]">
            <div>Last updated {formatDateTime(niche.observed_at)}</div>
            {niche.scoring_version && <div>Scoring {niche.scoring_version}</div>}
          </div>
        </div>
      </div>

      <ComplianceBanner compliance={detail.compliance} />

      {/* Top KPI Strip */}
      <MetricStrip
        items={[
          {
            label: 'Opportunity Score',
            value:
              niche.opportunity_score !== null ? `${niche.opportunity_score.toFixed(1)}` : '—',
            sub: niche.is_provisional ? 'Provisional · out of 100' : 'Out of 100',
            emphasis: 'accent',
          },
          {
            label: 'Evidence Confidence',
            value:
              niche.confidence_score !== null ? `${Math.round(niche.confidence_score)}%` : '—',
            sub: `Level: ${niche.confidence_label}`,
          },
          {
            label: 'Sampled Depth',
            value: `${niche.sampled_videos} / ${niche.unique_creators}`,
            sub: 'Videos / unique creators',
          },
          {
            label: 'Breakouts & Small Ch.',
            value:
              niche.breakout_frequency !== null
                ? `${Math.round(niche.breakout_frequency * 100)}%`
                : String(niche.breakout_count),
            sub: `${niche.small_creator_unique_count} small creators (<100k)`,
            emphasis: 'positive',
          },
        ]}
      />

      {/* Score Breakdown + Evidence Confidence */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Opportunity Score Breakdown */}
        <div className="surface-glass rounded-[12px] p-6">
          <div className="mb-4 flex items-baseline justify-between">
            <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
              Opportunity Score Breakdown
            </h2>
            {score_breakdown.is_provisional && (
              <span className="rounded border border-[#D97706]/25 bg-[#FFFBEB] px-2 py-0.5 text-[11px] font-medium text-[#B45309]">
                Provisional
              </span>
            )}
          </div>
          <p className="mb-4 text-[12.5px] leading-relaxed text-[#475569]">
            {score_breakdown.explanation}
          </p>
          <div className="space-y-3">
            {Object.entries(score_breakdown.components ?? {}).map(([key, comp]) => (
              <div key={key} className="space-y-1">
                <div className="flex items-center justify-between text-[12px]">
                  <span className="font-medium text-[#334155]">
                    {COMPONENT_LABELS[key] ?? key}
                  </span>
                  <span className="font-mono text-[11.5px] text-[#64748B] tabular-nums">
                    {comp.available && comp.score !== null
                      ? `${comp.score.toFixed(0)}/100 · wt ${Math.round(comp.effective_weight * 100)}%`
                      : `Unavailable (base ${Math.round(comp.base_weight * 100)}%)`}
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-slate-900/[0.06]">
                  {comp.available && comp.score !== null ? (
                    <div
                      className="h-full rounded-full bg-[#4F46E5]"
                      style={{ width: `${Math.min(100, Math.max(2, comp.score))}%` }}
                    />
                  ) : (
                    <div className="h-full w-full bg-slate-900/[0.03]" />
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Evidence Confidence & Limitations */}
        <div className="surface-glass rounded-[12px] p-6">
          <div className="mb-4 flex items-baseline justify-between">
            <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
              Evidence Confidence &amp; Limitations
            </h2>
            <span className="font-mono text-[12px] font-semibold capitalize text-[#0F172A]">
              {confidence_breakdown.label} ({Math.round(confidence_breakdown.score)}/100)
            </span>
          </div>
          <div className="space-y-2.5">
            {Object.entries(confidence_breakdown.components ?? {}).map(([key, val]) => (
              <div key={key} className="space-y-1">
                <div className="flex items-center justify-between text-[12px]">
                  <span className="text-[#475569]">{CONFIDENCE_LABELS[key] ?? key}</span>
                  <span className="font-mono text-[11.5px] text-[#334155] tabular-nums">
                    {Math.round(val)}/100
                  </span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-900/[0.06]">
                  <div
                    className="h-full rounded-full bg-[#0F172A]/75"
                    style={{ width: `${Math.min(100, Math.max(2, val))}%` }}
                  />
                </div>
              </div>
            ))}
          </div>

          {confidence_breakdown.limitations?.length > 0 && (
            <div className="mt-4 space-y-1.5 rounded-[8px] border border-[#D97706]/20 bg-[#FFFBEB]/70 p-3 text-[12px] text-[#92400E]">
              {confidence_breakdown.limitations.map((lim, i) => (
                <div key={i} className="flex items-start gap-2">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#D97706]" />
                  <span>{lim}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Historical Performance */}
      <div className="surface-glass rounded-[12px] p-6">
        <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
              Historical Niche Performance
            </h2>
            <p className="mt-0.5 text-[12.5px] text-[#64748B]">
              Opportunity score trajectory across persisted niche analysis snapshots
            </p>
          </div>
          <span className="font-mono text-[11.5px] text-[#64748B]">
            {historyChartData.length} snapshot{historyChartData.length === 1 ? '' : 's'}
          </span>
        </div>
        {historyChartData.length < 2 ? (
          <div className="flex items-center gap-2 rounded-[8px] border border-slate-900/[0.06] bg-white/60 px-4 py-5 text-[12.5px] text-[#64748B]">
            <Info className="h-4 w-4 shrink-0 text-[#4F46E5]" />
            <span>
              Historical trend lines require at least 2 niche analysis runs over time. Run{' '}
              <code className="font-mono text-[11.5px] text-[#334155]">yt niches analyze</code>{' '}
              after collecting new snapshots to build niche history.
            </span>
          </div>
        ) : (
          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={historyChartData} margin={{ top: 6, right: 16, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={TOKENS.chart.grid} vertical={false} />
                <XAxis
                  dataKey="label"
                  tick={{ fill: TOKENS.chart.axis, fontSize: 11.5 }}
                  axisLine={{ stroke: TOKENS.border.subtle }}
                  tickLine={false}
                />
                <YAxis
                  domain={[0, 100]}
                  tick={{ fill: TOKENS.chart.axis, fontSize: 11.5 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip contentStyle={CHART_TOOLTIP_STYLE} />
                <Area
                  type="monotone"
                  dataKey="opportunity"
                  name="Opportunity Score"
                  stroke={TOKENS.chart.primary}
                  fill={TOKENS.chart.primarySoft}
                  strokeWidth={2}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      {/* Creator-Size Performance Distribution */}
      <div className="surface-glass rounded-[12px] p-6">
        <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
              Creator-Size Performance Distribution
            </h2>
            <p className="mt-0.5 text-[12.5px] text-[#64748B]">
              Micro (&lt;1k), Small (1k–10k), Emerging (10k–100k), Established (100k–1M), Large
              (1M+)
            </p>
          </div>
          {creator_segments.dominant_channel_warning && (
            <span className="inline-flex items-center gap-1 rounded border border-[#D97706]/25 bg-[#FFFBEB] px-2 py-0.5 text-[11px] font-medium text-[#B45309]">
              <AlertTriangle className="h-3 w-3" /> Dominant channel concentration
            </span>
          )}
        </div>

        {segmentChartData.length === 0 ? (
          <EmptyState
            title="No creator segment data"
            description="Channel subscriber metadata is unavailable for videos in this niche."
          />
        ) : (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
            <div className="h-56 lg:col-span-2">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={segmentChartData}
                  margin={{ top: 4, right: 8, left: -12, bottom: 8 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke={TOKENS.chart.grid} vertical={false} />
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
                  <Bar
                    dataKey="medianViews"
                    name="Median Views"
                    fill={TOKENS.chart.primary}
                    radius={[4, 4, 0, 0]}
                    maxBarSize={28}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="overflow-x-auto lg:col-span-3">
              <table className="w-full border-collapse text-left text-[12.5px]">
                <thead>
                  <tr className="border-b border-slate-900/[0.065] text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                    <th className="py-2 pr-3">Segment</th>
                    <th className="px-2 py-2 text-right">Videos</th>
                    <th className="px-2 py-2 text-right">Creators</th>
                    <th className="px-2 py-2 text-right">Med. Views</th>
                    <th className="px-2 py-2 text-right">Med. CRP</th>
                    <th className="px-2 py-2 text-right">Views/Sub</th>
                    <th className="py-2 pl-2 text-right">Breakouts</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-900/[0.05]">
                  {creator_segments.segments.map((seg) => (
                    <tr key={seg.segment}>
                      <td className="py-2 pr-3 font-medium text-[#0F172A]">
                        {seg.label}
                        {seg.is_small_creator && (
                          <span className="ml-1.5 rounded bg-[#059669]/[0.09] px-1.5 py-[1px] text-[10px] font-medium text-[#047857]">
                            Small
                          </span>
                        )}
                      </td>
                      <td className="px-2 py-2 text-right font-mono tabular-nums">
                        {seg.video_count}
                      </td>
                      <td className="px-2 py-2 text-right font-mono tabular-nums">
                        {seg.unique_creators}
                      </td>
                      <td className="px-2 py-2 text-right font-mono tabular-nums">
                        {formatCompact(seg.median_views)}
                      </td>
                      <td className="px-2 py-2 text-right font-mono tabular-nums">
                        {seg.median_crp !== null ? `${seg.median_crp.toFixed(2)}x` : '—'}
                      </td>
                      <td className="px-2 py-2 text-right font-mono tabular-nums">
                        {seg.median_views_to_subs !== null
                          ? `${seg.median_views_to_subs.toFixed(2)}x`
                          : '—'}
                      </td>
                      <td className="py-2 pl-2 text-right font-mono font-semibold text-[#4F46E5] tabular-nums">
                        {seg.breakout_count}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      {/* Title Pattern Analysis */}
      <div className="surface-glass rounded-[12px] p-6">
        <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
              Title Pattern Analysis
            </h2>
            <p className="mt-0.5 text-[12px] text-[#64748B]">{pattern_analysis.caveat}</p>
          </div>
        </div>
        {(pattern_analysis.title_patterns ?? []).length === 0 ? (
          <p className="text-[12.5px] text-[#64748B]">
            No recurring title patterns detected in this sampled niche.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] border-collapse text-left text-[12.5px]">
              <thead>
                <tr className="border-b border-slate-900/[0.065] text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                  <th className="py-2 pr-3">Pattern</th>
                  <th className="px-2 py-2 text-right">Sample n</th>
                  <th className="px-2 py-2 text-right">Share</th>
                  <th className="px-2 py-2 text-right">Med. Views (With)</th>
                  <th className="px-2 py-2 text-right">Med. Views (Without)</th>
                  <th className="py-2 pl-2 text-right">Observed Lift</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-900/[0.05]">
                {pattern_analysis.title_patterns.map((p) => (
                  <tr key={p.pattern}>
                    <td className="py-2.5 pr-3 font-medium text-[#0F172A]">
                      {p.label}
                      {p.low_sample_warning && (
                        <span className="ml-1.5 rounded bg-slate-900/[0.05] px-1.5 py-[1px] text-[10px] text-[#94A3B8]">
                          low n
                        </span>
                      )}
                    </td>
                    <td className="px-2 py-2.5 text-right font-mono tabular-nums">
                      {p.sample_count}
                    </td>
                    <td className="px-2 py-2.5 text-right font-mono text-[#64748B] tabular-nums">
                      {p.share_pct}%
                    </td>
                    <td className="px-2 py-2.5 text-right font-mono tabular-nums">
                      {formatCompact(p.median_views_with)}
                    </td>
                    <td className="px-2 py-2.5 text-right font-mono text-[#64748B] tabular-nums">
                      {formatCompact(p.median_views_without)}
                    </td>
                    <td className="py-2.5 pl-2 text-right font-mono font-semibold tabular-nums">
                      {p.views_lift_ratio !== null ? (
                        <span
                          className={
                            p.views_lift_ratio >= 1.25
                              ? 'text-[#059669]'
                              : p.views_lift_ratio <= 0.8
                                ? 'text-[#DC2626]'
                                : 'text-[#475569]'
                          }
                        >
                          {p.views_lift_ratio.toFixed(2)}x
                        </span>
                      ) : (
                        '—'
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Duration Ranges + Content Format Distribution */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="surface-glass rounded-[12px] p-6">
          <h2 className="mb-3 text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
            Duration Range Performance
          </h2>
          <div className="space-y-2.5">
            {(pattern_analysis.duration_ranges ?? []).map((d) => (
              <div
                key={d.range}
                className="flex items-center justify-between rounded-[7px] border border-slate-900/[0.06] bg-white/60 px-3 py-2 text-[12.5px]"
              >
                <div>
                  <span className="font-mono font-medium text-[#0F172A]">{d.range}</span>
                  <span className="ml-2 text-[11.5px] text-[#64748B]">
                    {d.sample_count} videos ({d.share_pct}%)
                  </span>
                </div>
                <div className="font-mono text-[12px] text-[#334155] tabular-nums">
                  {formatCompact(d.median_views)} views · {formatVph(d.median_vph)}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="surface-glass rounded-[12px] p-6">
          <h2 className="mb-3 text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
            Content Format Distribution
          </h2>
          <div className="space-y-2.5">
            {(format_distribution ?? []).map((f) => (
              <div
                key={f.format}
                className="flex items-center justify-between rounded-[7px] border border-slate-900/[0.06] bg-white/60 px-3 py-2 text-[12.5px]"
              >
                <div>
                  <span className="font-medium capitalize text-[#0F172A]">{f.format}</span>
                  <span className="ml-2 text-[11.5px] text-[#64748B]">
                    {f.sample_count} videos ({f.share_pct}%)
                  </span>
                </div>
                <div className="font-mono text-[12px] text-[#334155] tabular-nums">
                  {formatCompact(f.median_views)} views
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Successful Videos + Successful Smaller Creators */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="surface-glass overflow-hidden rounded-[12px] lg:col-span-2">
          <div className="border-b border-slate-900/[0.065] px-5 py-4">
            <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
              Representative &amp; Successful Videos
            </h2>
            <p className="mt-0.5 text-[12px] text-[#64748B]">
              Ranked by breakout status, channel-relative performance, and views
            </p>
          </div>
          <div className="divide-y divide-slate-900/[0.055]">
            {successful_videos.map((v) => (
              <div
                key={v.id}
                className="flex items-start justify-between gap-3 px-5 py-3.5 transition hover:bg-[#4F46E5]/[0.025]"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <Link
                      to={`/videos/${encodeURIComponent(v.id)}`}
                      className="truncate text-[13.5px] font-medium text-[#0F172A] hover:text-[#4F46E5]"
                    >
                      {v.title}
                    </Link>
                    <a
                      href={v.url}
                      target="_blank"
                      rel="noreferrer"
                      className="shrink-0 text-[#94A3B8] hover:text-[#0F172A]"
                      title="Open on YouTube"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-[11.5px] text-[#64748B]">
                    <Link
                      to={`/channels/${encodeURIComponent(v.channel_id)}`}
                      className="font-medium text-[#475569] hover:text-[#4F46E5]"
                    >
                      {v.channel_title}
                    </Link>
                    <span className="font-mono text-[11px]">
                      {v.subscriber_count !== null
                        ? `${formatCompact(v.subscriber_count)} subs`
                        : 'subs hidden'}
                    </span>
                    <FormatBadge bucket={v.duration_bucket} />
                    <TrendBadge
                      classification={v.trend_classification}
                      reason={v.trend_reason}
                    />
                  </div>
                </div>
                <div className="shrink-0 text-right">
                  <div className="font-mono text-[12.5px] font-semibold text-[#0F172A] tabular-nums">
                    {formatCompact(v.view_count)} views
                  </div>
                  <div className="mt-1">
                    <BreakoutBadge
                      value={v.channel_relative_performance}
                      peerCount={v.baseline_peer_count}
                    />
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Successful Smaller Creators */}
        <div className="surface-glass overflow-hidden rounded-[12px]">
          <div className="border-b border-slate-900/[0.065] px-5 py-4">
            <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
              Successful Smaller Creators
            </h2>
            <p className="mt-0.5 text-[12px] text-[#64748B]">
              Micro, Small &amp; Emerging channels (&lt;100k subs)
            </p>
          </div>
          {successful_small_creators.length === 0 ? (
            <div className="px-5 py-8 text-center text-[12.5px] text-[#64748B]">
              No channels under 100k subscribers sampled in this niche yet.
            </div>
          ) : (
            <div className="divide-y divide-slate-900/[0.055]">
              {successful_small_creators.map((c) => (
                <div key={c.channel_id} className="px-5 py-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <Link
                      to={`/channels/${encodeURIComponent(c.channel_id)}`}
                      className="truncate text-[13px] font-medium text-[#0F172A] hover:text-[#4F46E5]"
                    >
                      {c.channel_title}
                    </Link>
                    <span className="shrink-0 rounded bg-[#059669]/[0.09] px-1.5 py-[1px] font-mono text-[10.5px] font-medium capitalize text-[#047857]">
                      {c.creator_segment}
                    </span>
                  </div>
                  <div className="mt-1 flex items-center justify-between font-mono text-[11.5px] text-[#64748B] tabular-nums">
                    <span>{formatCompact(c.subscriber_count)} subs</span>
                    <span>
                      {formatCompact(c.median_views)} med. views
                      {c.max_crp !== null ? ` · ${c.max_crp.toFixed(1)}x` : ''}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Related Niches */}
      {related_niches.length > 0 && (
        <div className="surface-glass rounded-[12px] p-6">
          <h2 className="mb-3 text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
            Related Niches
          </h2>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {related_niches.map((rel) => (
              <Link
                key={rel.id}
                to={`/niche-radar/${encodeURIComponent(rel.id)}`}
                className="rounded-[9px] border border-slate-900/[0.07] bg-white/75 p-3.5 transition hover:border-[#4F46E5]/35 hover:bg-white"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-medium text-[#0F172A]">{rel.name}</span>
                  <span className="font-mono text-[12px] font-semibold text-[#4F46E5] tabular-nums">
                    {rel.opportunity_score !== null ? rel.opportunity_score.toFixed(1) : '—'}
                  </span>
                </div>
                <div className="mt-1 flex items-center justify-between text-[11.5px] text-[#64748B]">
                  <span>{rel.broad_category}</span>
                  <span className="font-mono text-[11px]">
                    sim {Math.round(rel.similarity * 100)}% · {rel.sampled_videos} vids
                  </span>
                </div>
              </Link>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
