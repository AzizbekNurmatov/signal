import type { ReactNode } from 'react';
import { AlertCircle, Inbox, Loader2 } from 'lucide-react';
import { formatMultiplier } from '../utils/format';

/** Minimal monochrome format tag — avoids loud rainbow pills */
export function FormatBadge({ bucket }: { bucket: string }) {
  if (bucket === '<=180s') {
    return (
      <span
        title="Duration <= 180s (short-form/Shorts proxy; YouTube API does not expose an explicit Shorts flag)"
        className="inline-flex items-center rounded-[4px] border border-white/[0.08] bg-white/[0.03] px-1.5 py-[1px] font-mono text-[10px] font-medium text-[#A1A1AA]"
      >
        &le;3m
      </span>
    );
  }
  if (bucket === '>180s') {
    return (
      <span
        title="Duration > 180s (long-form)"
        className="inline-flex items-center rounded-[4px] border border-white/[0.06] px-1.5 py-[1px] font-mono text-[10px] text-[#71717A]"
      >
        Long
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-[4px] border border-white/[0.06] px-1.5 py-[1px] font-mono text-[10px] text-[#52525B]">
      —
    </span>
  );
}

/** Restrained breakout multiplier — uses accent only for genuine outliers */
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
        className="font-mono text-xs text-[#52525B]"
      >
        —
      </span>
    );
  }
  const strong = value >= 3;
  const elevated = value >= 1.5;
  const cls = strong
    ? 'border-[#818CF8]/30 bg-[#818CF8]/12 text-[#A5B4FC]'
    : elevated
      ? 'border-white/[0.10] bg-white/[0.04] text-[#E4E4E7]'
      : 'border-transparent text-[#71717A]';

  return (
    <span
      title={
        peerCount !== undefined
          ? `${formatMultiplier(value)} vs median of ${peerCount} same-format channel peers`
          : undefined
      }
      className={`inline-flex items-center rounded-[4px] border px-1.5 py-[2px] font-mono text-[12px] font-medium tabular-nums ${cls}`}
    >
      {formatMultiplier(value)}
    </span>
  );
}

/** Swiss-inspired typographic metric strip without card clutter or decorative icons */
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
    columns === 3
      ? 'grid-cols-1 sm:grid-cols-3'
      : 'grid-cols-2 lg:grid-cols-4';
  return (
    <div
      className={`grid ${gridCols} divide-y border-y border-white/[0.07] sm:divide-x sm:divide-y-0 sm:divide-white/[0.07]`}
    >
      {items.map((item) => {
        const valColor =
          item.emphasis === 'accent'
            ? 'text-[#A5B4FC]'
            : item.emphasis === 'positive'
              ? 'text-[#34D399]'
              : 'text-[#F3F3F5]';
        return (
          <div
            key={item.label}
            className="py-4 first:pl-0 sm:px-5 sm:first:pl-0 sm:last:pr-0"
          >
            <div className="text-[11px] font-medium uppercase tracking-[0.06em] text-[#71717A]">
              {item.label}
            </div>
            <div
              className={`mt-1.5 font-mono text-[24px] font-medium leading-none tracking-[-0.03em] tabular-nums ${valColor}`}
            >
              {item.value}
            </div>
            {item.sub && (
              <div className="mt-1.5 truncate text-[12px] text-[#71717A]">{item.sub}</div>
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
    <div className="inline-flex h-8 items-center rounded-[6px] border border-white/[0.08] bg-[#111113] p-[2px]">
      {options.map((opt) => {
        const active = value === opt.id;
        return (
          <button
            key={opt.id}
            type="button"
            onClick={() => onChange(opt.id)}
            className={`h-full rounded-[4px] px-2.5 text-[12px] font-medium transition-colors ${
              active
                ? 'bg-white/[0.09] text-[#F3F3F5] shadow-[0_1px_2px_rgba(0,0,0,0.4)]'
                : 'text-[#8A8A93] hover:text-[#D4D4D8]'
            }`}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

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
        <h1 className="text-[20px] font-medium tracking-[-0.025em] text-[#F3F3F5]">{title}</h1>
        {description && (
          <p className="mt-1 text-[13px] leading-relaxed text-[#8A8A93]">{description}</p>
        )}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

export function LoadingState({ label = 'Loading...' }: { label?: string }) {
  return (
    <div className="flex min-h-[220px] flex-col items-center justify-center gap-2.5 border-y border-white/[0.06] py-12 text-[#71717A]">
      <Loader2 className="h-4 w-4 animate-spin text-[#818CF8]" />
      <p className="text-[12.5px]">{label}</p>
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
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-[6px] border border-[#F87171]/25 bg-[#F87171]/[0.06] px-3.5 py-2.5 text-[12.5px] text-[#FCA5A5]">
      <div className="flex items-center gap-2">
        <AlertCircle className="h-3.5 w-3.5 shrink-0 text-[#F87171]" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <button
          onClick={onRetry}
          className="rounded-[4px] border border-[#F87171]/30 px-2.5 py-1 text-[11.5px] font-medium text-[#FECACA] transition hover:bg-[#F87171]/10"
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
    <div className="flex min-h-[220px] flex-col items-center justify-center gap-2 border-y border-white/[0.06] px-6 py-12 text-center">
      <Inbox className="h-5 w-5 text-[#52525B]" />
      <h3 className="text-[13.5px] font-medium text-[#E4E4E7]">{title}</h3>
      <p className="max-w-md text-[12.5px] text-[#71717A]">{description}</p>
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}
