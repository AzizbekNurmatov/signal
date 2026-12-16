import { PageHeader } from '../components/Badges';
import { VideoExplorer } from '../components/VideoExplorer';

export function TrendingPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Trending"
        description={
          <>
            Prioritizes <span className="font-medium text-[#0F172A]">Observed Interval VPH</span>{' '}
            when 2+ snapshots exist; otherwise displays{' '}
            <span className="font-medium text-[#0F172A]">Lifetime Avg VPH</span> (total views
            divided by age).
          </>
        }
      />
      <VideoExplorer view="trending" />
    </div>
  );
}
