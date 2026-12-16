import type { ReactNode } from 'react';
import { AlertCircle, Inbox, Loader2, ShieldAlert } from 'lucide-react';
import type { ComplianceInfo, TrendClassification } from '../types';
import { formatMultiplier } from '../utils/format';

const TREND_STYLES: Record<string, { label: string; cls: string }> = {
  breakout: {
    label: 'Breakout',
    cls: 'border-[#4F46E5]/25 bg-[#4F46E5]/[0.09] text-[#4338CA]',
  },
  accelerating: {
    label: 'Accelerating',
    cls: 'border-[#059669]/25 bg-[#059669]/[0.09] text-[#047857]',
  },
  emerging: {
    label: 'Emerging',
    cls: 'border-[#0284C7]/25 bg-[#0284C7]/[0.08] text-[#0369A1]',
  },
  sustained: {
    label: 'Sustained',
    cls: 'border-slate-900/[0.12] bg-slate-900/[0.045] text-[#0F172A]',
  },
  declining: {
    label: 'Declining',
    cls: 'border-[#DC2626]/20 bg-[#FEF2F2] text-[#B91C1C]',
  },
  stable: {
    label: 'Stable',
    cls: 'border-slate-900/[0.08] bg-white/70 text-[#475569]',
  },
  insufficient_data: {
    label: 'Insufficient',
    cls: 'border-slate-900/[0.07] bg-slate-900/[0.025] text-[#94A3B8]',
  },
  disabled_by_compliance: {
    label: 'Gated',
    cls: 'border-[#D97706]/25 bg-[#FFFBEB] text-[#B45309]',
  },
};

/** Deterministic V3 trend classification pill with transparent reason tooltip */
export function TrendBadge({
  classification,
  reason,
}: {
  classification: TrendClassification;
  reason?: string;
}) {
  const meta = TREND_STYLES[classification] ?? TREND_STYLES.insufficient_data;
  return (
    <span
      title={reason || meta.label}
      className={`inline-flex items-center rounded-[5px] border px-2 py-[2px] text-[11px] font-medium ${meta.cls}`}
    >
      {meta.label}
    </span>
  );
}

/** Shown when derived analytics are disabled by default YouTube API compliance gate */
export function ComplianceBanner({ compliance }: { compliance?: ComplianceInfo | null }) {
  if (!compliance || compliance.allow_derived_metrics) return null;
  return (
    <div className="flex items-start gap-2.5 rounded-[10px] border border-[#D97706]/25 bg-[#FFFBEB]/90 px-4 py-3 text-[12.5px] text-[#92400E]">
      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-[#D97706]" />
      <div>
        <span className="font-semibold text-[#78350F]">
          Derived analytics are disabled by default (compliance gate).
        </span>{' '}
        Raw YouTube counts and snapshots remain visible. To enable local velocity, acceleration,
        breakout, and trend classifications for synthetic fixtures or an approved YouTube API
        project, set{' '}
        <code className="rounded bg-[#FDE68A]/50 px-1 py-0.5 font-mono text-[11.5px] text-[#78350F]">
          YT_ALLOW_DERIVED_METRICS=true
        </code>{' '}
        (or start <code className="rounded bg-[#FDE68A]/50 px-1 py-0.5 font-mono text-[11.5px]">signal-api --allow-derived-metrics</code>).
      </div>
    </div>
  );
}

/** Subtle monochrome format tag */
export function FormatBadge({ bucket }: { bucket: string }) {
  if (bucket === '<=180s') {
    return (
      <span
        title="Duration <= 180s (short-form/Shorts proxy; YouTube API does not expose an explicit Shorts flag)"
        className="inline-flex items-center rounded-[4px] border border-slate-900/[0.08] bg-slate-900/[0.04] px-1.5 py-[1px] font-mono text-[10.5px] font-medium text-[#475569]"
      >
        &le;3m
      </span>
    );
  }
  if (bucket === '>180s') {
    return (
      <span
        title="Duration > 180s (long-form)"
        className="inline-flex items-center rounded-[4px] border border-slate-900/[0.07] bg-white/60 px-1.5 py-[1px] font-mono text-[10.5px] text-[#64748B]"
      >
        Long
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-[4px] border border-slate-900/[0.06] px-1.5 py-[1px] font-mono text-[10.5px] text-[#94A3B8]">
      —
    </span>
  );
}

/** Restrained breakout multiplier — uses indigo accent only for genuine outliers */
export function BreakoutBadge({
  value,
  peerCount,
}: {
  value: number | null;
  peerCount?: number;
}) {
  if (value === null || value === undefined) {
    return (
      <span
        title={
          peerCount !== undefined && peerCount < 3
            ? `Needs >= 3 same-format channel peers (currently ${peerCount})`
            : 'Baseline unavailable'
        }
        className="font-mono text-[12.5px] text-[#94A3B8]"
      >
        —
      </span>
    );
  }
  const strong = value >= 3;
  const elevated = value >= 1.5;
  const cls = strong
    ? 'border-[#4F46E5]/25 bg-[#4F46E5]/[0.08] text-[#4338CA]'
    : elevated
      ? 'border-slate-900/[0.10] bg-slate-900/[0.04] text-[#0F172A]'
      : 'border-transparent text-[#64748B]';

  return (
    <span
      title={
        peerCount !== undefined
          ? `${formatMultiplier(value)} vs median of ${peerCount} same-format channel peers`
          : undefined
      }
      className={`inline-flex items-center rounded-[5px] border px-2 py-[2px] font-mono text-[12.5px] font-semibold tabular-nums ${cls}`}
    >
      {formatMultiplier(value)}
    </span>
  );
}

/** Single unified glass metric strip with prominent Swiss typographic hierarchy */
export interface MetricStripItem {
  label: string;
  value: string;
  sub?: string;
  emphasis?: 'default' | 'accent' | 'positive';
}

export function MetricStrip({
  items,
  columns = 4,
}: {
  items: MetricStripItem[];
  columns?: 3 | 4;
}) {
  const gridCols =
    columns === 3 ? 'grid-cols-1 sm:grid-cols-3' : 'grid-cols-2 lg:grid-cols-4';
  return (
    <div
      className={`surface-glass grid ${gridCols} divide-y divide-slate-900/[0.06] overflow-hidden rounded-[12px] sm:divide-x sm:divide-y-0`}
    >
      {items.map((item) => {
        const valColor =
          item.emphasis === 'accent'
            ? 'text-[#4F46E5]'
            : item.emphasis === 'positive'
              ? 'text-[#059669]'
              : 'text-[#0F172A]';
        return (
          <div key={item.label} className="px-6 py-5">
            <div className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[#64748B]">
              {item.label}
            </div>
            <div
              className={`mt-2.5 font-mono text-[32px] font-semibold leading-none tracking-[-0.035em] tabular-nums ${valColor}`}
            >
              {item.value}
            </div>
            {item.sub && (
              <div className="mt-2 truncate text-[12.5px] text-[#64748B]">{item.sub}</div>
            )}
          </div>
        );
      })}
    </div>
  );
}

/** Unified segmented toggle control */
export function SegmentedControl<T extends string>({
  value,
  onChange,
  options,
}: {
  value: T;
  onChange: (next: T) => void;
  options: { id: T; label: string }[];
}) {
  return (
    <div className="inline-flex h-8 items-center rounded-[7px] border border-slate-900/[0.09] bg-[#ECEEF5]/80 p-[2px]">
      {options.map((opt) => {
        const active = value === opt.id;
        return (
          <button
            key={opt.id}
            type="button"
            onClick={() => onChange(opt.id)}
            className={`h-full rounded-[5px] px-2.5 text-[12px] font-medium transition-all ${
              active
                ? 'bg-white text-[#0F172A] shadow-[0_1px_2px_rgba(15,23,42,0.08)]'
                : 'text-[#64748B] hover:text-[#0F172A]'
            }`}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

/** Prominent page header with clear typographic contrast */
export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-[28px] font-semibold leading-tight tracking-[-0.03em] text-[#0F172A]">
          {title}
        </h1>
        {description && (
          <p className="mt-1.5 max-w-2xl text-[14px] leading-relaxed text-[#475569]">
            {description}
          </p>
        )}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

export function LoadingState({ label = 'Loading...' }: { label?: string }) {
  return (
    <div className="surface-glass flex min-h-[220px] flex-col items-center justify-center gap-2.5 rounded-[12px] py-12 text-[#64748B]">
      <Loader2 className="h-4 w-4 animate-spin text-[#4F46E5]" />
      <p className="text-[13px]">{label}</p>
    </div>
  );
}

export function ErrorBanner({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-[8px] border border-[#DC2626]/20 bg-[#FEF2F2]/90 px-4 py-3 text-[13px] text-[#991B1B]">
      <div className="flex items-center gap-2">
        <AlertCircle className="h-4 w-4 shrink-0 text-[#DC2626]" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <button
          onClick={onRetry}
          className="rounded-[5px] border border-[#DC2626]/25 bg-white px-2.5 py-1 text-[12px] font-medium text-[#991B1B] transition hover:bg-[#FEE2E2]"
        >
          Retry
        </button>
      )}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="surface-glass flex min-h-[220px] flex-col items-center justify-center gap-2 rounded-[12px] px-6 py-12 text-center">
      <Inbox className="h-5 w-5 text-[#94A3B8]" />
      <h3 className="text-[14px] font-semibold text-[#0F172A]">{title}</h3>
      <p className="max-w-md text-[13px] text-[#64748B]">{description}</p>
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}
