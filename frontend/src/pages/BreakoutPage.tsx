import { PageHeader } from '../components/Badges';
import { VideoExplorer } from '../components/VideoExplorer';

export function BreakoutPage() {
  return (
    <div className="space-y-5">
      <PageHeader
        title="Breakout"
        description={
          <>
            Videos ranked by <span className="text-[#D4D4D8]">Channel Relative Performance</span> —
            lifetime avg VPH divided by the median of &ge;3 same-channel, same-format recent peers.
          </>
        }
      />
      <VideoExplorer
        view="breakout"
        defaultSort="channel_relative_performance"
        showMinCrpFilter
      />
    </div>
  );
}
