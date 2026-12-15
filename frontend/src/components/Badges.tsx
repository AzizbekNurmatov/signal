import type { ReactNode } from 'react';
import { AlertCircle, Inbox, Loader2 } from 'lucide-react';
import { formatMultiplier } from '../utils/format';

export function FormatBadge({ bucket }: { bucket: string }) {
  if (bucket === '<=180s') {
    return (
      <span
        title="Duration <= 180s (short-form/Shorts proxy; YouTube API does not expose an explicit Shorts flag)"
        className="inline-flex items-center rounded-md border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 text-[11px] font-medium text-amber-300"
      >
        Short &le;3m
      </span>
    );
  }
  if (bucket === '>180s') {
    return (
      <span
        title="Duration > 180s (long-form)"
        className="inline-flex items-center rounded-md border border-indigo-500/30 bg-indigo-500/10 px-1.5 py-0.5 text-[11px] font-medium text-indigo-300"
      >
        Long-form
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-md border border-slate-700 bg-slate-800/70 px-1.5 py-0.5 text-[11px] font-medium text-slate-400">
      Unknown
    </span>
  );
}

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
        className="text-xs text-slate-500"
      >
        —
      </span>
    );
  }
  const strong = value >= 3;
  const elevated = value >= 1.5;
  const cls = strong
    ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
    : elevated
      ? 'border-cyan-500/30 bg-cyan-500/10 text-cyan-300'
      : 'border-slate-700 bg-slate-800/80 text-slate-300';
  return (
    <span
      title={
        peerCount !== undefined
          ? `${formatMultiplier(value)} vs median of ${peerCount} same-format channel peers`
          : undefined
      }
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-semibold tabular-nums ${cls}`}
    >
      {formatMultiplier(value)}
    </span>
  );
}

export function LoadingState({ label = 'Loading data...' }: { label?: string }) {
  return (
    <div className="flex min-h-[240px] flex-col items-center justify-center gap-3 rounded-xl border border-slate-800/80 bg-[#101726]/70 p-8 text-slate-400">
      <Loader2 className="h-6 w-6 animate-spin text-cyan-400" />
      <p className="text-sm">{label}</p>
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
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-500/30 bg-rose-950/30 px-4 py-3 text-sm text-rose-200">
      <div className="flex items-center gap-2.5">
        <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <button
          onClick={onRetry}
          className="rounded-lg border border-rose-400/30 bg-rose-500/10 px-3 py-1 text-xs font-medium text-rose-200 transition hover:bg-rose-500/20"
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
    <div className="flex min-h-[220px] flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-slate-800 bg-[#0d1320]/60 p-8 text-center">
      <Inbox className="h-8 w-8 text-slate-600" />
      <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
      <p className="max-w-md text-xs text-slate-400">{description}</p>
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}
