import { PageHeader } from '../components/Badges';
import { VideoExplorer } from '../components/VideoExplorer';

export function TrendingPage() {
  return (
    <div className="space-y-5">
      <PageHeader
        title="Trending"
        description={
          <>
            Prioritizes <span className="text-[#D4D4D8]">Observed Interval VPH</span> when 2+
            snapshots exist; otherwise displays{' '}
            <span className="text-[#D4D4D8]">Lifetime Avg VPH</span> (total views divided by age).
          </>
        }
      />
      <VideoExplorer view="trending" />
    </div>
  );
}
