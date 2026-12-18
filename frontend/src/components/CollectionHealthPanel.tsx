import { Link } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Compass,
  Database,
  Globe,
  PauseCircle,
  RefreshCw,
  XCircle,
} from 'lucide-react';
import type { CollectionHealth, OperationalHealthStatus } from '../types';
import { formatDateTime } from '../utils/format';

const STATUS_META: Record<
  string,
  { label: string; pillClass: string; dotClass: string }
> = {
  healthy: {
    label: 'Healthy',
    pillClass: 'border-[#059669]/25 bg-[#059669]/[0.09] text-[#047857]',
    dotClass: 'bg-[#059669]',
  },
  collecting: {
    label: 'Collecting',
    pillClass: 'border-[#4F46E5]/25 bg-[#4F46E5]/[0.09] text-[#4338CA]',
    dotClass: 'bg-[#4F46E5] animate-pulse',
  },
  stale: {
    label: 'Stale',
    pillClass: 'border-[#D97706]/25 bg-[#FFFBEB] text-[#B45309]',
    dotClass: 'bg-[#D97706]',
  },
  paused: {
    label: 'Paused',
    pillClass: 'border-slate-900/[0.12] bg-slate-100 text-[#475569]',
    dotClass: 'bg-[#64748B]',
  },
  quota_exhausted: {
    label: 'Quota Exhausted',
    pillClass: 'border-[#DC2626]/25 bg-[#FEF2F2] text-[#B91C1C]',
    dotClass: 'bg-[#DC2626]',
  },
  failed: {
    label: 'Failed',
    pillClass: 'border-[#DC2626]/25 bg-[#FEF2F2] text-[#B91C1C]',
    dotClass: 'bg-[#DC2626]',
  },
  not_started: {
    label: 'Not Started',
    pillClass: 'border-slate-900/[0.10] bg-white/80 text-[#64748B]',
    dotClass: 'bg-[#94A3B8]',
  },
};

export function HealthStatusPill({ status }: { status: OperationalHealthStatus }) {
  const meta = STATUS_META[status] ?? STATUS_META.not_started;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-[6px] border px-2 py-[2px] font-mono text-[11px] font-medium ${meta.pillClass}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${meta.dotClass}`} />
      {meta.label}
    </span>
  );
}

export function ModeBadge({ mode }: { mode: string }) {
  const isDemo = mode === 'demo';
  return (
    <span
      className={`inline-flex items-center rounded-[5px] border px-1.5 py-[1px] font-mono text-[10.5px] font-semibold uppercase tracking-[0.04em] ${
        isDemo
          ? 'border-[#D97706]/30 bg-[#FFFBEB] text-[#B45309]'
          : 'border-[#059669]/30 bg-[#059669]/[0.08] text-[#047857]'
      }`}
    >
      {isDemo ? 'Demo' : 'Live'}
    </span>
  );
}

function formatAgeHours(hours: number | null): string {
  if (hours === null || hours === undefined) return 'No observations';
  if (hours < 1) return `${Math.round(hours * 60)}m ago`;
  if (hours < 48) return `${hours.toFixed(1)}h ago`;
  return `${(hours / 24).toFixed(1)}d ago`;
}

interface CollectionHealthPanelProps {
  health: CollectionHealth;
  compact?: boolean;
  isRunning?: boolean;
  busyAction?: string | null;
  onTriggerCollection?: (mode: 'refresh' | 'discover') => void;
}

export function CollectionHealthPanel({
  health,
  compact = false,
  isRunning = false,
  busyAction = null,
  onTriggerCollection,
}: CollectionHealthPanelProps) {
  const {
    operating_mode,
    overall_status,
    scheduler_status,
    counts,
    latest_run_metrics,
    quota,
    language_filter,
    readiness,
    latest_errors,
  } = health;

  const isDemo = operating_mode === 'demo';
  const quotaBlocked = Boolean(quota.paused) || overall_status === 'quota_exhausted';
  const triggerDisabled =
    isDemo || isRunning || busyAction !== null || quotaBlocked || !health.api_key_configured;

  return (
    <section className="surface-glass overflow-hidden rounded-[12px]">
      {/* Top Status Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-900/[0.06] bg-[#F8FAFC]/65 px-5 py-3.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <Activity className="h-4 w-4 text-[#4F46E5]" />
          <h2 className="text-[14px] font-semibold tracking-[-0.015em] text-[#0F172A]">
            Collection Health &amp; Data Readiness
          </h2>
          <ModeBadge mode={operating_mode} />
          <HealthStatusPill status={overall_status} />
          <span className="font-mono text-[11px] text-[#64748B]">
            Scheduler: <strong className="font-medium text-[#334155]">{scheduler_status}</strong>
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {onTriggerCollection && !isDemo && (
            <>
              <button
                type="button"
                onClick={() => onTriggerCollection('refresh')}
                disabled={triggerDisabled}
                title={
                  quotaBlocked
                    ? 'Paused until daily quota resets'
                    : !health.api_key_configured
                      ? 'Configure YOUTUBE_API_KEY in .env'
                      : 'Refresh tracked videos and channels'
                }
                className="surface-control inline-flex h-7 items-center gap-1.5 rounded-[6px] px-2.5 text-[11.5px] font-medium text-[#0F172A] transition hover:bg-white disabled:cursor-not-allowed disabled:opacity-50"
              >
                <RefreshCw
                  className={`h-3 w-3 text-[#4F46E5] ${
                    isRunning || busyAction === 'refresh' ? 'animate-spin' : ''
                  }`}
                />
                {busyAction === 'refresh' ? 'Refreshing...' : 'Refresh'}
              </button>
              <button
                type="button"
                onClick={() => onTriggerCollection('discover')}
                disabled={triggerDisabled}
                title={
                  quotaBlocked
                    ? 'Paused until daily quota resets'
                    : !health.api_key_configured
                      ? 'Configure YOUTUBE_API_KEY in .env'
                      : 'Run one rotated English-only discovery cycle'
                }
                className="surface-control inline-flex h-7 items-center gap-1.5 rounded-[6px] px-2.5 text-[11.5px] font-medium text-[#0F172A] transition hover:bg-white disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Compass className="h-3 w-3 text-[#4F46E5]" />
                {busyAction === 'discover' ? 'Discovering...' : 'Discover'}
              </button>
            </>
          )}
          {compact && (
            <Link
              to="/monitor"
              className="font-mono text-[11.5px] font-medium text-[#4F46E5] hover:text-[#4338CA]"
            >
              Monitor →
            </Link>
          )}
        </div>
      </div>

      {/* Operational Health Metrics Grid */}
      <div className="grid divide-y divide-slate-900/[0.06] sm:grid-cols-2 sm:divide-y-0 lg:grid-cols-4 lg:divide-x">
        <div className="p-4">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
            <Clock className="h-3.5 w-3.5 text-[#94A3B8]" />
            Freshness &amp; Schedule
          </div>
          <div className="mt-1.5 font-mono text-[14px] font-semibold text-[#0F172A] tabular-nums">
            {formatAgeHours(health.hours_since_last_refresh)}
          </div>
          <div className="mt-1 space-y-0.5 text-[11.5px] text-[#64748B]">
            <div>
              Last success:{' '}
              <span className="font-mono text-[#334155]">
                {health.last_successful_collection_at
                  ? formatDateTime(health.last_successful_collection_at)
                  : 'None'}
              </span>
            </div>
            <div>
              Next run:{' '}
              <span className="font-mono text-[#334155]">
                {health.next_scheduled_collection_at
                  ? formatDateTime(health.next_scheduled_collection_at)
                  : 'Unscheduled'}
              </span>
            </div>
          </div>
        </div>

        <div className="p-4">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
            <Database className="h-3.5 w-3.5 text-[#94A3B8]" />
            Inventory &amp; Latest Run
          </div>
          <div className="mt-1.5 font-mono text-[14px] font-semibold text-[#0F172A] tabular-nums">
            {counts.tracked_videos.toLocaleString()} videos ·{' '}
            {counts.tracked_channels.toLocaleString()} ch
          </div>
          <div className="mt-1 space-y-0.5 text-[11.5px] text-[#64748B]">
            <div>
              Retained snapshots:{' '}
              <span className="font-mono text-[#334155]">
                {counts.video_snapshots.toLocaleString()}
              </span>
            </div>
            <div>
              Latest: +{latest_run_metrics.newly_discovered_videos} new ·{' '}
              {latest_run_metrics.videos_refreshed} refreshed
            </div>
          </div>
        </div>

        <div className="p-4">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
            <PauseCircle className="h-3.5 w-3.5 text-[#94A3B8]" />
            Est. API Quota (Local)
          </div>
          <div className="mt-1.5 font-mono text-[14px] font-semibold text-[#0F172A] tabular-nums">
            {quota.general_units_used.toLocaleString()} / {quota.general_budget_units.toLocaleString()}u
          </div>
          <div className="mt-1 space-y-0.5 text-[11.5px] text-[#64748B]">
            <div>
              Remaining:{' '}
              <span className="font-mono text-[#334155]">
                {quota.general_remaining_units.toLocaleString()}u
              </span>{' '}
              · Search:{' '}
              <span className="font-mono text-[#334155]">
                {quota.search_calls_used}/{quota.search_daily_budget}
              </span>
            </div>
            <div className="text-[11px] text-[#94A3B8]">
              Est. total YT units: {(quota.estimated_youtube_total_units ?? 0).toLocaleString()}
            </div>
          </div>
        </div>

        <div className="p-4">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">
            <Globe className="h-3.5 w-3.5 text-[#94A3B8]" />
            English Language Filter
          </div>
          <div className="mt-1.5 font-mono text-[14px] font-semibold text-[#0F172A] tabular-nums">
            {language_filter.total_accepted} accepted · {language_filter.total_rejected} rejected
          </div>
          <div className="mt-1 space-y-0.5 text-[11.5px] text-[#64748B]">
            <div>
              Unverified excluded:{' '}
              <span className="font-mono text-[#334155]">{language_filter.total_unverified}</span>
            </div>
            <div>
              Latest run: +{language_filter.latest_accepted} / -{language_filter.latest_rejected}
            </div>
          </div>
        </div>
      </div>

      {/* Live Data Readiness Section (Distinct from Operational Health) */}
      <div className="border-t border-slate-900/[0.06] bg-[#F8FAFC]/40 px-5 py-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <span className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[#64748B]">
              Historical Data Readiness
            </span>
            <span className="ml-2 font-mono text-[12px] font-semibold text-[#0F172A]">
              {readiness.stage_label}
            </span>
            <span className="ml-1.5 text-[12px] text-[#475569]">
              — {readiness.stage_description}
            </span>
          </div>
          <div className="font-mono text-[11.5px] text-[#475569] tabular-nums">
            Coverage: {readiness.coverage_days.toFixed(1)}d · {readiness.total_observations} obs ·{' '}
            {readiness.videos_with_multiple_observations} multi-snap videos
          </div>
        </div>

        {/* 4 Milestone Pills */}
        <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {readiness.milestones.map((m) => (
            <div
              key={m.id}
              className={`rounded-[7px] border px-3 py-2 text-[11.5px] ${
                m.current
                  ? 'border-[#4F46E5]/35 bg-[#4F46E5]/[0.06] text-[#0F172A]'
                  : m.reached
                    ? 'border-[#059669]/25 bg-[#059669]/[0.05] text-[#0F172A]'
                    : 'border-slate-900/[0.06] bg-white/60 text-[#64748B]'
              }`}
            >
              <div className="flex items-center justify-between font-mono text-[11px] font-semibold">
                <span>{m.label}</span>
                {m.reached ? (
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#059669]" />
                ) : (
                  <Clock className="h-3.5 w-3.5 text-[#94A3B8]" />
                )}
              </div>
              <div className="mt-0.5 text-[11px] leading-snug text-[#475569]">{m.title}</div>
            </div>
          ))}
        </div>

        {/* Analytical Window Availability */}
        <div className="mt-3 flex flex-wrap items-center gap-2 text-[11.5px]">
          <span className="font-medium text-[#64748B]">Windows:</span>
          {[
            { key: 'Interval Growth', win: readiness.windows.interval_growth },
            { key: '24h Window', win: readiness.windows.window_24h },
            { key: '7d Window', win: readiness.windows.window_7d },
          ].map(({ key, win }) => (
            <span
              key={key}
              title={win.reason}
              className={`inline-flex items-center gap-1 rounded-[5px] border px-2 py-[2px] font-mono text-[11px] ${
                win.available
                  ? 'border-[#059669]/25 bg-[#ECFDF5] text-[#047857]'
                  : 'border-slate-900/[0.08] bg-white/80 text-[#64748B]'
              }`}
            >
              {win.available ? (
                <CheckCircle2 className="h-3 w-3 text-[#059669]" />
              ) : (
                <XCircle className="h-3 w-3 text-[#94A3B8]" />
              )}
              {key}: {win.available ? 'Available' : 'Unavailable'}
            </span>
          ))}
        </div>

        <p className="mt-2 text-[11px] text-[#94A3B8]">{readiness.disclaimer}</p>
      </div>

      {/* Latest Errors / Warnings */}
      {latest_errors.length > 0 && (
        <div className="border-t border-[#D97706]/20 bg-[#FFFBEB]/80 px-5 py-2.5 text-[12px] text-[#92400E]">
          <div className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#D97706]" />
            <div className="space-y-0.5">
              {latest_errors.slice(0, 3).map((err, idx) => (
                <div key={idx}>{err}</div>
              ))}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
