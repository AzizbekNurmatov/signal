import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { OverviewPage } from './pages/OverviewPage';
import { TrendingPage } from './pages/TrendingPage';
import { BreakoutPage } from './pages/BreakoutPage';
import { ChannelsPage } from './pages/ChannelsPage';
import { ChannelDetailPage } from './pages/ChannelDetailPage';
import { VideoDetailPage } from './pages/VideoDetailPage';
import { WatchlistPage } from './pages/WatchlistPage';

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/trending" element={<TrendingPage />} />
          <Route path="/breakout" element={<BreakoutPage />} />
          <Route path="/channels" element={<ChannelsPage />} />
          <Route path="/channels/:id" element={<ChannelDetailPage />} />
          <Route path="/videos/:id" element={<VideoDetailPage />} />
          <Route path="/watchlist" element={<WatchlistPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}

export default App;
