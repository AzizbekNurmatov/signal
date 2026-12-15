import { Info, TrendingUp } from 'lucide-react';
import { VideoExplorer } from '../components/VideoExplorer';

export function TrendingPage() {
  return (
    <div className="space-y-5">
      <div>
        <div className="flex items-center gap-2">
          <TrendingUp className="h-5 w-5 text-cyan-400" />
          <h1 className="text-2xl font-bold tracking-tight text-white">Trending Velocity</h1>
        </div>
        <p className="mt-1 text-sm text-slate-400">
          Explore high-velocity videos across your local dataset. Automatically prioritizes{' '}
          <strong className="text-slate-200">Observed Interval VPH</strong> when multiple snapshots
          exist, and falls back to{' '}
          <strong className="text-slate-200">Lifetime Avg VPH</strong> otherwise.
        </p>
      </div>

      <div className="flex items-start gap-2.5 rounded-lg border border-cyan-500/20 bg-cyan-950/20 px-4 py-2.5 text-xs text-cyan-100/90">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />
        <span>
          <strong>Lifetime Avg VPH</strong> is total views divided by video age (not current
          momentum). <strong>Interval VPH</strong> measures actual observed view growth between two
          snapshots — click <strong>Refresh Data</strong> hours after discovery to accumulate
          interval observations.
        </span>
      </div>

      <VideoExplorer view="trending" />
    </div>
  );
}
