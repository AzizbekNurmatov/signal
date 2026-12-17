import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  ChevronRight,
  Compass,
  Info,
  Loader2,
  Play,
  Search,
} from 'lucide-react';
import {
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from 'recharts';
import { api } from '../api';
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
import { CHART_TOOLTIP_STYLE, TOKENS } from '../design/tokens';
import type {
  ConfidenceLabel,
  NicheLandscapePoint,
  NicheRadarListResponse,
  NicheRadarOverviewResponse,
  NicheRadarStatusResponse,
} from '../types';
import { formatDateTime, formatVph } from '../utils/format';

function ConfidenceBadge({
  label,
  score,
}: {
  label: ConfidenceLabel;
  score: number | null;
}) {
  const styles: Record<string, string> = {
    high: 'border-[#059669]/25 bg-[#059669]/[0.09] text-[#047857]',
    moderate: 'border-[#0284C7]/25 bg-[#0284C7]/[0.08] text-[#0369A1]',
    low: 'border-[#D97706]/25 bg-[#FFFBEB] text-[#B45309]',
    insufficient: 'border-slate-900/[0.08] bg-slate-900/[0.03] text-[#94A3B8]',
  };
  const cls = styles[label] ?? styles.insufficient;
  return (
    <span
      title={score !== null ? `Evidence confidence: ${score.toFixed(0)}/100` : 'Insufficient evidence'}
      className={`inline-flex items-center gap-1 rounded-[5px] border px-2 py-[2px] text-[11px] font-medium capitalize ${cls}`}
    >
      {label}
      {score !== null && (
        <span className="font-mono text-[10.5px] opacity-80 tabular-nums">
          {Math.round(score)}
        </span>
      )}
    </span>
  );
}

function OpportunityScoreCell({
  score,
  isProvisional,
  explanation,
}: {
  score: number | null;
  isProvisional: boolean;
  explanation?: string;
}) {
  if (score === null) {
    return (
      <span
        title={explanation || 'Unranked — insufficient evidence'}
        className="font-mono text-[12px] text-[#94A3B8]"
      >
        Unranked
      </span>
    );
  }
  const color =
    score >= 65
      ? 'text-[#4338CA] bg-[#4F46E5]/[0.09] border-[#4F46E5]/25'
      : score >= 45
        ? 'text-[#047857] bg-[#059669]/[0.08] border-[#059669]/20'
        : 'text-[#475569] bg-slate-900/[0.04] border-slate-900/[0.08]';
  return (
    <div className="inline-flex items-center gap-1.5" title={explanation}>
      <span
        className={`inline-flex items-center rounded-[5px] border px-2 py-[2px] font-mono text-[12.5px] font-semibold tabular-nums ${color}`}
      >
        {score.toFixed(1)}
      </span>
      {isProvisional && (
        <span
          title="Provisional score (some scoring components unavailable or low confidence)"
          className="rounded border border-[#D97706]/25 bg-[#FFFBEB] px-1 py-[1px] text-[9.5px] font-medium text-[#B45309]"
        >
          Prov.
        </span>
      )}
    </div>
  );
}

function dotColor(score: number | null): string {
  if (score === null) return '#94A3B8';
  if (score >= 65) return '#4F46E5';
  if (score >= 45) return '#059669';
  return '#64748B';
}

export function NicheRadarPage() {
  const navigate = useNavigate();
  const { refreshVersion } = useAppContext();

  const [contentType, setContentType] = useState<'long_form' | 'short_form' | 'all'>('long_form');
  const [broadCategory, setBroadCategory] = useState('all');
  const [minConfidence, setMinConfidence] = useState('all');
  const [days, setDays] = useState<string>('all');
  const [searchInput, setSearchInput] = useState('');
  const [debouncedQ, setDebouncedQ] = useState('');
  const [sortBy, setSortBy] = useState('opportunity_score');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');

  const [overview, setOverview] = useState<NicheRadarOverviewResponse | null>(null);
  const [listData, setListData] = useState<NicheRadarListResponse | null>(null);
  const [status, setStatus] = useState<NicheRadarStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedQ(searchInput.trim()), 250);
    return () => window.clearTimeout(t);
  }, [searchInput]);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, ls, st] = await Promise.all([
        api.getNicheRadarOverview(contentType),
        api.getNicheRadarNiches({
          q: debouncedQ || undefined,
          broad_category: broadCategory !== 'all' ? broadCategory : undefined,
          content_type: contentType,
          days: days !== 'all' ? Number(days) : undefined,
          min_confidence: minConfidence !== 'all' ? minConfidence : undefined,
          sort_by: sortBy,
          sort_dir: sortDir,
          page: 1,
          page_size: 50,
        }),
        api.getNicheRadarStatus(),
      ]);
      setOverview(ov);
      setListData(ls);
      setStatus(st);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load Niche Radar.');
    } finally {
      setLoading(false);
    }
  }, [contentType, broadCategory, minConfidence, days, debouncedQ, sortBy, sortDir]);

  useEffect(() => {
    loadAll();
  }, [loadAll, refreshVersion]);

  // Poll status while analysis is running
  useEffect(() => {
    if (!status?.is_running) return;
    const timer = window.setInterval(async () => {
      try {
        const st = await api.getNicheRadarStatus();
        setStatus(st);
        if (!st.is_running) {
          setActionNotice(st.latest_run?.message || 'Niche analysis finished.');
          loadAll();
        }
      } catch {
        // ignore transient poll error
      }
    }, 1200);
    return () => window.clearInterval(timer);
  }, [status?.is_running, loadAll]);

  const handleRunAnalysis = async () => {
    setActionNotice(null);
    try {
      const res = await api.triggerNicheAnalysis(false);
      setActionNotice(res.message || 'Niche analysis started.');
      setStatus(await api.getNicheRadarStatus());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start niche analysis.');
    }
  };

  const toggleSort = (col: string) => {
    if (sortBy === col) {
      setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'));
    } else {
      setSortBy(col);
      setSortDir('desc');
    }
  };

  const renderSortIcon = (col: string) => {
    if (sortBy !== col) return null;
    return sortDir === 'desc' ? (
      <ArrowDown className="ml-1 inline h-3 w-3 text-[#4F46E5]" />
    ) : (
      <ArrowUp className="ml-1 inline h-3 w-3 text-[#4F46E5]" />
    );
  };

  if (loading && !overview) return <LoadingState label="Loading Niche Radar..." />;
  if (error && !overview) return <ErrorBanner message={error} onRetry={loadAll} />;

  const kpis = overview?.kpis;
  const landscape: NicheLandscapePoint[] = overview?.landscape ?? [];
  const rows = listData?.items ?? [];
  const hasAnalysis = Boolean(overview?.last_analysis);

  return (
    <div className="space-y-7">
      <PageHeader
        title="Niche Radar"
        description="Semantic niche discovery, small-creator opportunity scoring, and content pattern intelligence across your sampled dataset."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {overview?.is_demo && (
              <span className="rounded-[6px] border border-[#4F46E5]/25 bg-[#4F46E5]/[0.08] px-2.5 py-1 font-mono text-[11px] font-medium text-[#4338CA]">
                SYNTHETIC DEMO DATA
              </span>
            )}
            <button
              type="button"
              onClick={handleRunAnalysis}
              disabled={status?.is_running}
              className="inline-flex h-8 items-center gap-1.5 rounded-[7px] bg-[#0F172A] px-3.5 text-[12.5px] font-medium text-white shadow-xs transition hover:bg-[#1E293B] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {status?.is_running ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              {status?.is_running ? 'Analyzing...' : 'Run Niche Analysis'}
            </button>
          </div>
        }
      />

      <ComplianceBanner compliance={overview?.compliance} />

      {/* Live analysis progress / status notice */}
      {status?.is_running && (
        <div className="surface-glass rounded-[10px] px-4 py-3">
          <div className="flex items-center justify-between text-[12.5px]">
            <span className="flex items-center gap-2 font-medium text-[#0F172A]">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-[#4F46E5]" />
              {status.stage || 'Running semantic niche analysis...'}
            </span>
            <span className="font-mono text-[11.5px] text-[#64748B] tabular-nums">
              {Math.round((status.progress || 0) * 100)}%
            </span>
          </div>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-900/[0.07]">
            <div
              className="h-full rounded-full bg-[#4F46E5] transition-all duration-300"
              style={{ width: `${Math.max(8, Math.round((status.progress || 0) * 100))}%` }}
            />
          </div>
        </div>
      )}

      {status?.last_error && !status.is_running && (
        <ErrorBanner message={`Last niche analysis failed: ${status.last_error}`} />
      )}

      {actionNotice && !status?.is_running && (
        <div className="flex items-center justify-between rounded-[9px] border border-slate-900/[0.08] bg-white/80 px-4 py-2.5 text-[12.5px] text-[#334155]">
          <span>{actionNotice}</span>
          <button
            type="button"
            onClick={() => setActionNotice(null)}
            className="text-[11.5px] font-medium text-[#64748B] hover:text-[#0F172A]"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Overview KPI Strip */}
      <MetricStrip
        items={[
          {
            label: 'Discovered Niches',
            value: String(kpis?.discovered_niches ?? 0),
            sub: `${kpis?.sample_coverage_pct ?? 0}% of ${kpis?.tracked_videos ?? 0} videos clustered`,
          },
          {
            label: 'High-Opportunity',
            value: String(kpis?.high_opportunity_niches ?? 0),
            sub: 'Score ≥ 65 / 100',
            emphasis: 'accent',
          },
          {
            label: 'Small Creator Friendly',
            value: String(kpis?.strong_small_creator_niches ?? 0),
            sub: 'Strong <100k sub traction',
            emphasis: 'positive',
          },
          {
            label: 'Positive Momentum',
            value: String(kpis?.positive_momentum_niches ?? 0),
            sub: overview?.last_analysis?.finished_at
              ? `Analyzed ${formatDateTime(overview.last_analysis.finished_at)}`
              : 'Not yet analyzed',
          },
        ]}
      />

      {/* Dataset boundary & model disclosure */}
      <div className="flex flex-wrap items-start justify-between gap-2 rounded-[10px] border border-slate-900/[0.08] bg-white/70 px-4 py-3 text-[12px] text-[#475569]">
        <div className="flex items-start gap-2.5">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#4F46E5]" />
          <span>{overview?.dataset_note}</span>
        </div>
        {overview?.last_analysis && (
          <span className="font-mono text-[11px] text-[#64748B]">
            Model: {overview.last_analysis.embedding_model} · {overview.last_analysis.unclassified_videos}{' '}
            unclassified
          </span>
        )}
      </div>

      {!hasAnalysis ? (
        <EmptyState
          title="Niche analysis has not been run yet"
          description="Click 'Run Niche Analysis' above (or run `yt niches analyze`) to categorize videos, compute semantic embeddings, cluster niches with HDBSCAN, and calculate opportunity scores."
          action={
            <button
              type="button"
              onClick={handleRunAnalysis}
              disabled={status?.is_running}
              className="inline-flex h-8 items-center gap-1.5 rounded-[7px] bg-[#4F46E5] px-3.5 text-[12.5px] font-medium text-white hover:bg-[#4338CA]"
            >
              <Compass className="h-3.5 w-3.5" />
              Run First Analysis
            </button>
          }
        />
      ) : (
        <>
          {/* Opportunity Landscape Scatter Plot */}
          {landscape.length > 0 && (
            <div className="surface-glass rounded-[12px] p-6">
              <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
                <div>
                  <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
                    Opportunity Landscape
                  </h2>
                  <p className="mt-0.5 text-[12.5px] text-[#64748B]">
                    Demand vs. sampled competitive accessibility (click any niche to inspect detail;
                    indigo ≥65, emerald 45–64)
                  </p>
                </div>
                <span className="font-mono text-[11px] text-[#64748B]">
                  {landscape.length} plotted niches
                </span>
              </div>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <ScatterChart margin={{ top: 10, right: 20, bottom: 20, left: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke={TOKENS.chart.grid} />
                    <XAxis
                      type="number"
                      dataKey="demand_score"
                      name="Demand"
                      domain={[0, 100]}
                      tick={{ fill: TOKENS.chart.axis, fontSize: 11.5 }}
                      axisLine={{ stroke: TOKENS.border.subtle }}
                      tickLine={false}
                      label={{
                        value: 'Demand & Audience Interest (0–100)',
                        position: 'insideBottom',
                        offset: -10,
                        fill: TOKENS.text.tertiary,
                        fontSize: 11.5,
                      }}
                    />
                    <YAxis
                      type="number"
                      dataKey="competitive_accessibility_score"
                      name="Accessibility"
                      domain={[0, 100]}
                      tick={{ fill: TOKENS.chart.axis, fontSize: 11.5 }}
                      axisLine={false}
                      tickLine={false}
                      label={{
                        value: 'Accessibility',
                        angle: -90,
                        position: 'insideLeft',
                        fill: TOKENS.text.tertiary,
                        fontSize: 11.5,
                      }}
                    />
                    <ZAxis
                      type="number"
                      dataKey="sampled_videos"
                      range={[70, 320]}
                      name="Sampled Videos"
                    />
                    <Tooltip
                      cursor={{ strokeDasharray: '3 3' }}
                      contentStyle={CHART_TOOLTIP_STYLE}
                      content={({ active, payload }) => {
                        if (!active || !payload?.length) return null;
                        const pt = payload[0].payload as NicheLandscapePoint;
                        return (
                          <div
                            style={CHART_TOOLTIP_STYLE}
                            className="space-y-1 text-[12px]"
                          >
                            <div className="font-semibold text-[#0F172A]">{pt.name}</div>
                            <div className="text-[11px] text-[#64748B]">
                              {pt.broad_category} ·{' '}
                              {pt.content_type === 'short_form' ? 'Shorts' : 'Long-form'}
                            </div>
                            <div className="pt-1 font-mono text-[11.5px] tabular-nums">
                              Opportunity:{' '}
                              <span className="font-semibold text-[#4F46E5]">
                                {pt.opportunity_score !== null
                                  ? `${pt.opportunity_score.toFixed(1)}/100`
                                  : 'Unranked'}
                              </span>
                            </div>
                            <div className="font-mono text-[11px] text-[#475569] tabular-nums">
                              Demand {pt.demand_score?.toFixed(0) ?? '—'} · Accessibility{' '}
                              {pt.competitive_accessibility_score?.toFixed(0) ?? '—'}
                            </div>
                            <div className="font-mono text-[11px] text-[#64748B] tabular-nums">
                              {pt.sampled_videos} videos · {pt.unique_creators} creators
                            </div>
                          </div>
                        );
                      }}
                    />
                    <Scatter
                      data={landscape}
                      onClick={(entry) => {
                        if (entry?.id) navigate(`/niche-radar/${encodeURIComponent(entry.id)}`);
                      }}
                      className="cursor-pointer"
                    >
                      {landscape.map((pt) => (
                        <Cell
                          key={pt.id}
                          fill={dotColor(pt.opportunity_score)}
                          fillOpacity={0.82}
                          stroke="#ffffff"
                          strokeWidth={1.5}
                        />
                      ))}
                    </Scatter>
                  </ScatterChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          {/* Filters & Controls */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <SegmentedControl
                value={contentType}
                onChange={setContentType}
                options={[
                  { id: 'long_form', label: 'Long-Form' },
                  { id: 'short_form', label: 'Shorts (≤3m)' },
                  { id: 'all', label: 'All' },
                ]}
              />

              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#94A3B8]" />
                <input
                  type="text"
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  placeholder="Search niches or keywords..."
                  className="surface-control h-8 w-56 rounded-[7px] pl-8 pr-3 text-[12.5px] text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#4F46E5]/50 focus:outline-none"
                />
              </div>

              <select
                value={broadCategory}
                onChange={(e) => setBroadCategory(e.target.value)}
                aria-label="Filter by broad category"
                className="surface-control h-8 rounded-[7px] px-2.5 text-[12.5px] text-[#334155] focus:border-[#4F46E5]/50 focus:outline-none"
              >
                <option value="all">All Categories</option>
                {(overview?.broad_categories ?? []).map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>

              <select
                value={minConfidence}
                onChange={(e) => setMinConfidence(e.target.value)}
                aria-label="Filter by evidence confidence"
                className="surface-control h-8 rounded-[7px] px-2.5 text-[12.5px] text-[#334155] focus:border-[#4F46E5]/50 focus:outline-none"
              >
                <option value="all">Any Confidence</option>
                <option value="high">High Confidence</option>
                <option value="moderate">Moderate+</option>
                <option value="low">Low+</option>
              </select>

              <select
                value={days}
                onChange={(e) => setDays(e.target.value)}
                aria-label="Filter by recency"
                className="surface-control h-8 rounded-[7px] px-2.5 text-[12.5px] text-[#334155] focus:border-[#4F46E5]/50 focus:outline-none"
              >
                <option value="all">All Time</option>
                <option value="7">Active last 7d</option>
                <option value="30">Active last 30d</option>
              </select>
            </div>

            <span className="font-mono text-[11.5px] text-[#64748B]">
              {listData?.total ?? 0} niches
            </span>
          </div>

          {/* Primary Sortable Niche Table */}
          {rows.length === 0 ? (
            <EmptyState
              title="No matching niches"
              description={
                contentType === 'short_form'
                  ? 'No short-form niches met minimum clustering support for the current filters. Try switching to Long-Form or All.'
                  : 'Try clearing search/category filters or collecting more videos before re-running analysis.'
              }
            />
          ) : (
            <div className="surface-glass overflow-hidden rounded-[12px]">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[980px] border-collapse text-left text-[13px]">
                  <thead>
                    <tr className="border-b border-slate-900/[0.065] bg-[#F8FAFC]/80 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                      <th className="py-3 pl-4 pr-3">
                        <button
                          type="button"
                          onClick={() => toggleSort('name')}
                          className="hover:text-[#0F172A]"
                        >
                          Niche {renderSortIcon('name')}
                        </button>
                      </th>
                      <th className="px-3 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => toggleSort('opportunity_score')}
                          className="hover:text-[#0F172A]"
                        >
                          Opportunity {renderSortIcon('opportunity_score')}
                        </button>
                      </th>
                      <th className="px-3 py-3 text-center">
                        <button
                          type="button"
                          onClick={() => toggleSort('confidence_score')}
                          className="hover:text-[#0F172A]"
                        >
                          Confidence {renderSortIcon('confidence_score')}
                        </button>
                      </th>
                      <th className="px-3 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => toggleSort('sampled_videos')}
                          className="hover:text-[#0F172A]"
                        >
                          Videos {renderSortIcon('sampled_videos')}
                        </button>
                      </th>
                      <th className="px-3 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => toggleSort('unique_creators')}
                          className="hover:text-[#0F172A]"
                        >
                          Creators {renderSortIcon('unique_creators')}
                        </button>
                      </th>
                      <th className="px-3 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => toggleSort('median_interval_vph')}
                          className="hover:text-[#0F172A]"
                        >
                          Momentum {renderSortIcon('median_interval_vph')}
                        </button>
                      </th>
                      <th className="px-3 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => toggleSort('breakout_frequency')}
                          className="hover:text-[#0F172A]"
                        >
                          Breakouts {renderSortIcon('breakout_frequency')}
                        </button>
                      </th>
                      <th className="py-3 pl-3 pr-4 text-right">
                        <button
                          type="button"
                          onClick={() => toggleSort('small_creator_success_rate')}
                          className="hover:text-[#0F172A]"
                        >
                          Small Creators {renderSortIcon('small_creator_success_rate')}
                        </button>
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-900/[0.055]">
                    {rows.map((r) => (
                      <tr
                        key={r.id}
                        onClick={() => navigate(`/niche-radar/${encodeURIComponent(r.id)}`)}
                        className="group cursor-pointer transition-colors hover:bg-[#4F46E5]/[0.03]"
                      >
                        <td className="py-3.5 pl-4 pr-3">
                          <div className="flex items-center gap-2">
                            <span className="font-medium text-[#0F172A] group-hover:text-[#4F46E5]">
                              {r.name}
                            </span>
                            <ChevronRight className="h-3.5 w-3.5 text-[#CBD5E1] transition group-hover:translate-x-0.5 group-hover:text-[#4F46E5]" />
                          </div>
                          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-[#64748B]">
                            <span className="rounded bg-slate-900/[0.045] px-1.5 py-[1px] font-medium text-[#475569]">
                              {r.broad_category}
                            </span>
                            <span className="rounded border border-slate-900/[0.08] px-1.5 py-[1px] font-mono text-[10px]">
                              {r.content_type === 'short_form' ? 'Shorts' : 'Long'}
                            </span>
                            {r.keywords.slice(0, 3).map((kw) => (
                              <span key={kw} className="text-[#94A3B8]">
                                #{kw}
                              </span>
                            ))}
                          </div>
                        </td>
                        <td className="px-3 py-3.5 text-right">
                          <OpportunityScoreCell
                            score={r.opportunity_score}
                            isProvisional={r.is_provisional}
                            explanation={r.score_explanation}
                          />
                        </td>
                        <td className="px-3 py-3.5 text-center">
                          <ConfidenceBadge
                            label={r.confidence_label}
                            score={r.confidence_score}
                          />
                        </td>
                        <td className="px-3 py-3.5 text-right font-mono text-[12.5px] text-[#334155] tabular-nums">
                          {r.sampled_videos}
                        </td>
                        <td className="px-3 py-3.5 text-right font-mono text-[12.5px] text-[#334155] tabular-nums">
                          <div className="inline-flex items-center gap-1">
                            {r.unique_creators}
                            {r.top_creator_share !== null && r.top_creator_share >= 0.55 && (
                              <span
                                title={`Top creator accounts for ${Math.round(r.top_creator_share * 100)}% of sampled videos`}
                              >
                                <AlertTriangle className="h-3 w-3 text-[#D97706]" />
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-3 py-3.5 text-right font-mono text-[12px] tabular-nums">
                          {r.median_interval_vph !== null ? (
                            <div>
                              <span className="font-medium text-[#059669]">
                                {formatVph(r.median_interval_vph)}
                              </span>
                              {r.median_growth_pct_24h !== null && (
                                <div className="text-[10.5px] text-[#64748B]">
                                  +{r.median_growth_pct_24h.toFixed(1)}% / 24h
                                </div>
                              )}
                            </div>
                          ) : (
                            <span className="text-[#94A3B8]" title="No observed interval history yet">
                              —
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-3.5 text-right font-mono text-[12.5px] tabular-nums">
                          <span className="font-semibold text-[#4F46E5]">{r.breakout_count}</span>
                          {r.breakout_frequency !== null && (
                            <span className="ml-1 text-[11px] text-[#94A3B8]">
                              ({Math.round(r.breakout_frequency * 100)}%)
                            </span>
                          )}
                        </td>
                        <td className="py-3.5 pl-3 pr-4 text-right font-mono text-[12px] tabular-nums">
                          {r.small_creator_video_count > 0 ? (
                            <div>
                              <span className="font-medium text-[#0F172A]">
                                {r.small_creator_unique_count} ch
                              </span>
                              {r.small_creator_breakout_rate !== null && (
                                <div className="text-[10.5px] text-[#059669]">
                                  {Math.round(r.small_creator_breakout_rate * 100)}% brk
                                </div>
                              )}
                            </div>
                          ) : (
                            <span className="text-[#94A3B8]">—</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
