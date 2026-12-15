import { Flame, Info } from 'lucide-react';
import { VideoExplorer } from '../components/VideoExplorer';

export function BreakoutPage() {
  return (
    <div className="space-y-5">
      <div>
        <div className="flex items-center gap-2">
          <Flame className="h-5 w-5 text-emerald-400" />
          <h1 className="text-2xl font-bold tracking-tight text-white">Breakout Outliers</h1>
        </div>
        <p className="mt-1 text-sm text-slate-400">
          Videos outperforming their own channel&apos;s recent upload baseline in the same duration
          bucket.
        </p>
      </div>

      <div className="flex items-start gap-2.5 rounded-lg border border-emerald-500/20 bg-emerald-950/20 px-4 py-2.5 text-xs text-emerald-100/90">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
        <span>
          <strong>Channel Relative Performance</strong> divides a video&apos;s lifetime average VPH
          by the median lifetime average VPH of at least <strong>3 valid peers</strong> from the
          same channel and duration bucket (excluding the focal video and live/upcoming streams).
        </span>
      </div>

      <VideoExplorer
        view="breakout"
        defaultSort="channel_relative_performance"
        showMinCrpFilter
      />
    </div>
  );
}
