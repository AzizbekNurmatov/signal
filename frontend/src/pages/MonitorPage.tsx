import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  RefreshCw,
  ShieldCheck,
  Trash2,
} from 'lucide-react';
import { api } from '../api';
import type { CollectionMonitoringResponse } from '../types';
import { formatDateTime } from '../utils/format';
import {
  ComplianceBanner,
  ErrorBanner,
  LoadingState,
  MetricStrip,
  PageHeader,
} from '../components/Badges';
import { useAppContext } from '../components/Layout';

function StatusPill({ status }: { status: string | null }) {
  const s = (status || 'unknown').toLowerCase();
  const cls =
    s === 'completed'
      ? 'border-[#059669]/25 bg-[#059669]/[0.09] text-[#047857]'
      : s === 'partial'
        ? 'border-[#D97706]/25 bg-[#FFFBEB] text-[#B45309]'
        : s === 'failed'
          ? 'border-[#DC2626]/25 bg-[#FEF2F2] text-[#B91C1C]'
          : s === 'running'
            ? 'border-[#4F46E5]/25 bg-[#4F46E5]/[0.09] text-[#4338CA]'
            : 'border-slate-900/[0.08] bg-white/70 text-[#64748B]';
  return (
    <span
      className={`inline-flex items-center rounded-[5px] border px-2 py-[1px] font-mono text-[11px] font-medium ${cls}`}
    >
      {status || '—'}
    </span>
  );
}

export function MonitorPage() {
  const { refreshVersion, bumpRefresh } = useAppContext();
  const [data, setData] = useState<CollectionMonitoringResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.getCollectionStatus());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load monitoring status.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load, refreshVersion]);

  const handleManualRefresh = async () => {
    setBusyAction('refresh');
    setNotice(null);
    setError(null);
    try {
      const res = await api.triggerRefresh();
      setNotice(res.message || 'Refresh triggered.');
      bumpRefresh();
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start refresh.');
    } finally {
      setBusyAction(null);
    }
  };

  const handleCleanup = async () => {
    setBusyAction('cleanup');
    setNotice(null);
    setError(null);
    try {
      const res = await api.triggerCleanup();
      setNotice(res.message || 'Retention cleanup completed.');
      bumpRefresh();
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Retention cleanup failed.');
    } finally {
      setBusyAction(null);
    }
  };

  if (loading) return <LoadingState label="Loading collection & quota status..." />;
  if (error && !data) return <ErrorBanner message={error} onRetry={load} />;
  if (!data) return null;

  const { quota, counts, freshness, compliance, jobs, recent_runs: runs } = data;
  const generalPct = Math.min(100, quota.general_utilization_pct);
  const searchPct = Math.min(100, quota.search_utilization_pct);

  return (
    <div className="space-y-8">
      <PageHeader
        title="Collection Monitor"
        description="Automated scheduler state, historical snapshot inventory, YouTube API quota budgets, and retention compliance."
        actions={
          <>
            <button
              type="button"
              onClick={handleCleanup}
              disabled={busyAction !== null}
              className="surface-control inline-flex h-8 items-center gap-1.5 rounded-[7px] px-3 text-[12.5px] font-medium text-[#334155] transition hover:border-slate-900/[0.18] hover:bg-white hover:text-[#0F172A] disabled:opacity-50"
            >
              <Trash2 className="h-3.5 w-3.5 text-[#64748B]" />
              {busyAction === 'cleanup' ? 'Cleaning...' : 'Run Cleanup'}
            </button>
            <button
              type="button"
              onClick={handleManualRefresh}
              disabled={busyAction !== null || data.is_running}
              className="inline-flex h-8 items-center gap-1.5 rounded-[7px] bg-[#0F172A] px-3 text-[12.5px] font-medium text-white shadow-xs transition hover:bg-[#1E293B] disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${data.is_running || busyAction === 'refresh' ? 'animate-spin' : ''}`}
              />
              {data.is_running ? 'Running...' : 'Refresh Now'}
            </button>
          </>
        }
      />

      <ComplianceBanner compliance={compliance} />
      {error && <ErrorBanner message={error} onRetry={load} />}
      {notice && (
        <div className="flex items-center gap-2 rounded-[9px] border border-[#059669]/25 bg-[#ECFDF5]/90 px-4 py-2.5 text-[12.5px] text-[#065F46]">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-[#059669]" />
          <span>{notice}</span>
        </div>
      )}

      {freshness.is_stale && (
        <div className="flex items-center gap-2 rounded-[9px] border border-[#D97706]/25 bg-[#FFFBEB]/90 px-4 py-2.5 text-[12.5px] text-[#92400E]">
          <AlertTriangle className="h-4 w-4 shrink-0 text-[#D97706]" />
          <span>
            Tracked dataset is stale ({freshness.hours_since_last_observation?.toFixed(1)}h since
            last observation; threshold {freshness.stale_threshold_hours}h). Start{' '}
            <code className="rounded bg-[#FDE68A]/50 px-1 py-0.5 font-mono text-[11.5px]">
              yt schedule
            </code>{' '}
            or click Refresh Now.
          </span>
        </div>
      )}

      <MetricStrip
        items={[
          {
            label: 'Last Successful Run',
            value: data.last_successful_collection_at
              ? formatDateTime(data.last_successful_collection_at)
              : 'None',
            sub: data.last_successful_run_type
              ? `Mode: ${data.last_successful_run_type}`
              : 'Run yt collect or Refresh Now',
          },
          {
            label: 'Next Scheduled',
            value: data.next_scheduled_collection_at
              ? formatDateTime(data.next_scheduled_collection_at)
              : 'Unscheduled',
            sub: `Refresh ${data.scheduler_config.refresh_interval_hours}h · Discover ${data.scheduler_config.discover_interval_hours}h`,
          },
          {
            label: 'Tracked Inventory',
            value: counts.tracked_videos.toLocaleString(),
            sub: `${counts.video_snapshots.toLocaleString()} video snaps · ${counts.tracked_channels} ch`,
            emphasis: 'accent',
          },
          {
            label: 'Daily Quota Used',
            value: `${quota.general_units_used.toLocaleString()}`,
            sub: `of ${quota.general_budget_units.toLocaleString()} units · ${quota.search_calls_used}/${quota.search_daily_budget} search`,
            emphasis: generalPct < 80 ? 'positive' : 'default',
          },
        ]}
      />

      {/* Quota Budgets & Compliance Split */}
      <div className="surface-glass grid divide-y divide-slate-900/[0.06] overflow-hidden rounded-[12px] lg:grid-cols-12 lg:divide-x lg:divide-y-0">
        <div className="space-y-5 p-6 lg:col-span-7">
          <div className="flex items-baseline justify-between">
            <div>
              <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
                Estimated Daily API Quota ({quota.quota_date} PT)
              </h2>
              <p className="mt-0.5 text-[12.5px] text-[#64748B]">
                Resets midnight Pacific Time ({formatDateTime(quota.next_reset_utc)} local) ·{' '}
                {quota.total_requests} requests ({quota.failed_requests} failed)
              </p>
            </div>
          </div>

          <div className="space-y-4">
            <div>
              <div className="flex justify-between text-[12.5px]">
                <span className="font-medium text-[#0F172A]">General Pool (videos, channels, playlistItems)</span>
                <span className="font-mono text-[#475569] tabular-nums">
                  {quota.general_units_used.toLocaleString()} /{' '}
                  {quota.general_budget_units.toLocaleString()} ({quota.general_utilization_pct}%)
                </span>
              </div>
              <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-slate-900/[0.07]">
                <div
                  className={`h-full rounded-full ${generalPct >= 85 ? 'bg-[#DC2626]' : 'bg-[#4F46E5]'}`}
                  style={{ width: `${generalPct}%` }}
                />
              </div>
            </div>

            <div>
              <div className="flex justify-between text-[12.5px]">
                <span className="font-medium text-[#0F172A]">
                  Dedicated <code className="font-mono text-[12px]">search.list</code> Bucket
                </span>
                <span className="font-mono text-[#475569] tabular-nums">
                  {quota.search_calls_used} / {quota.search_daily_budget} calls (
                  {quota.search_utilization_pct}%)
                </span>
              </div>
              <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-slate-900/[0.07]">
                <div
                  className={`h-full rounded-full ${searchPct >= 85 ? 'bg-[#DC2626]' : 'bg-[#059669]'}`}
                  style={{ width: `${searchPct}%` }}
                />
              </div>
            </div>
          </div>

          {quota.by_endpoint.length > 0 && (
            <div className="border-t border-slate-900/[0.06] pt-3">
              <div className="flex flex-wrap gap-2">
                {quota.by_endpoint.map((ep) => (
                  <span
                    key={ep.endpoint}
                    className="rounded-[6px] border border-slate-900/[0.08] bg-white/80 px-2.5 py-1 font-mono text-[11.5px] text-[#334155] tabular-nums"
                  >
                    {ep.endpoint}: {ep.requests} req
                    {ep.failed_requests > 0 ? ` (${ep.failed_requests} err)` : ''}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="flex flex-col justify-between bg-[#F8FAFC]/55 p-6 lg:col-span-5">
          <div>
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-[#4F46E5]" />
              <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
                Compliance &amp; Retention
              </h2>
            </div>
            <dl className="mt-4 space-y-2.5 text-[12.5px]">
              <div className="flex justify-between">
                <dt className="text-[#64748B]">Effective retention</dt>
                <dd className="font-mono font-medium text-[#0F172A]">
                  {compliance.effective_retention_days} days
                  {compliance.retention_capped ? ' (capped)' : ''}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-[#64748B]">Derived analytics gate</dt>
                <dd className="font-mono font-medium text-[#0F172A]">
                  {compliance.allow_derived_metrics ? 'Enabled' : 'Disabled (default)'}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-[#64748B]">Extended retention (&gt;30d)</dt>
                <dd className="font-mono font-medium text-[#0F172A]">
                  {compliance.allow_extended_retention ? 'Enabled' : 'Disabled (default)'}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-[#64748B]">API key configured</dt>
                <dd className="font-mono font-medium text-[#0F172A]">
                  {data.api_key_configured ? 'Yes' : 'No'}
                </dd>
              </div>
            </dl>
          </div>
          <p className="mt-4 border-t border-slate-900/[0.06] pt-3 text-[11.5px] leading-relaxed text-[#64748B]">
            Run{' '}
            <code className="rounded bg-slate-900/[0.05] px-1 py-0.5 font-mono text-[11px] text-[#334155]">
              yt schedule
            </code>{' '}
            in a separate terminal to automate refreshes independently of this web server.
          </p>
        </div>
      </div>

      {/* Scheduler Jobs */}
      {jobs.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
            Scheduled Jobs
          </h2>
          <div className="surface-glass overflow-hidden rounded-[12px]">
            <table className="w-full text-left text-[12.5px]">
              <thead>
                <tr className="border-b border-slate-900/[0.065] bg-[#F8FAFC]/80 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                  <th className="py-2.5 pl-4 pr-3">Job</th>
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-3 py-2.5">Interval</th>
                  <th className="px-3 py-2.5">Last Success</th>
                  <th className="py-2.5 pl-3 pr-4">Next Run</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-900/[0.05]">
                {jobs.map((j) => (
                  <tr key={j.job_name}>
                    <td className="py-2.5 pl-4 pr-3 font-mono font-medium text-[#0F172A]">
                      {j.job_name}
                    </td>
                    <td className="px-3 py-2.5">
                      <StatusPill status={j.last_status} />
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[#64748B]">
                      {j.interval_hours ? `${j.interval_hours}h` : '—'}
                    </td>
                    <td className="px-3 py-2.5 text-[#475569]">
                      {formatDateTime(j.last_success_at)}
                    </td>
                    <td className="py-2.5 pl-3 pr-4 text-[#475569]">
                      {formatDateTime(j.next_run_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Recent Runs & Failures */}
      <section className="space-y-3">
        <div className="flex items-baseline justify-between">
          <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#0F172A]">
            Recent Collection Runs
          </h2>
          <span className="font-mono text-[12px] text-[#64748B]">{runs.length} recorded</span>
        </div>

        {runs.length === 0 ? (
          <div className="surface-glass flex items-center gap-2.5 rounded-[10px] p-4 text-[13px] text-[#64748B]">
            <Clock className="h-4 w-4 text-[#94A3B8]" />
            <span>No collection runs logged yet.</span>
          </div>
        ) : (
          <div className="surface-glass overflow-hidden rounded-[12px]">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[880px] text-left text-[12.5px]">
                <thead>
                  <tr className="border-b border-slate-900/[0.065] bg-[#F8FAFC]/80 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
                    <th className="py-2.5 pl-4 pr-3">Run</th>
                    <th className="px-3 py-2.5">Status</th>
                    <th className="px-3 py-2.5">Started</th>
                    <th className="px-3 py-2.5 text-right">Duration</th>
                    <th className="px-3 py-2.5 text-right">Videos / Snaps</th>
                    <th className="px-3 py-2.5 text-right">Quota</th>
                    <th className="py-2.5 pl-3 pr-4">Message</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-900/[0.05]">
                  {runs.map((r) => (
                    <tr key={r.id}>
                      <td className="py-2.5 pl-4 pr-3 font-mono text-[#0F172A]">
                        #{r.id} {r.run_type}{' '}
                        <span className="text-[11px] text-[#94A3B8]">
                          ({r.trigger_source || 'manual'})
                        </span>
                      </td>
                      <td className="px-3 py-2.5">
                        <StatusPill status={r.status} />
                      </td>
                      <td className="px-3 py-2.5 text-[#475569]">{formatDateTime(r.started_at)}</td>
                      <td className="px-3 py-2.5 text-right font-mono text-[#64748B] tabular-nums">
                        {r.duration_seconds !== null ? `${r.duration_seconds.toFixed(1)}s` : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-[#334155] tabular-nums">
                        {r.videos_updated ?? '—'} / {r.snapshots_added ?? '—'}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-[#475569] tabular-nums">
                        {r.estimated_quota_units ?? 0}u
                        {r.search_calls_used ? ` · ${r.search_calls_used}s` : ''}
                      </td>
                      <td className="max-w-[320px] truncate py-2.5 pl-3 pr-4 text-[#475569]">
                        {r.message || '—'}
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
