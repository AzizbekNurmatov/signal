import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import {
  AlertTriangle,
  Bookmark,
  CheckCircle2,
  Flame,
  LayoutGrid,
  RefreshCw,
  TrendingUp,
  Users,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { OverviewResponse, RefreshStatusResponse } from '../types';
import { formatDateTime } from '../utils/format';

interface AppContextValue {
  refreshVersion: number;
  bumpRefresh: () => void;
  overviewMeta: OverviewResponse | null;
}

const AppContext = createContext<AppContextValue>({
  refreshVersion: 0,
  bumpRefresh: () => {},
  overviewMeta: null,
});

export function useAppContext() {
  return useContext(AppContext);
}

const NAV_ITEMS = [
  { to: '/', label: 'Overview', icon: LayoutGrid, end: true },
  { to: '/trending', label: 'Trending', icon: TrendingUp },
  { to: '/breakout', label: 'Breakout', icon: Flame },
  { to: '/channels', label: 'Channels', icon: Users },
  { to: '/watchlist', label: 'Watchlist', icon: Bookmark },
];

function routeBreadcrumb(pathname: string): string {
  if (pathname === '/') return 'Overview';
  if (pathname.startsWith('/trending')) return 'Trending';
  if (pathname.startsWith('/breakout')) return 'Breakout';
  if (pathname.startsWith('/channels/')) return 'Channels / Detail';
  if (pathname.startsWith('/channels')) return 'Channels';
  if (pathname.startsWith('/videos/')) return 'Video / Detail';
  if (pathname.startsWith('/watchlist')) return 'Watchlist';
  return 'Signal';
}

function SignalMark() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 16 16"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      <rect x="1.5" y="9.5" width="2.5" height="5" rx="0.75" fill="#71717A" />
      <rect x="6.75" y="5.5" width="2.5" height="9" rx="0.75" fill="#A1A1AA" />
      <rect x="12" y="1.5" width="2.5" height="13" rx="0.75" fill="#818CF8" />
    </svg>
  );
}

export function Layout({ children }: { children?: ReactNode }) {
  const location = useLocation();
  const [refreshVersion, setRefreshVersion] = useState(0);
  const [overviewMeta, setOverviewMeta] = useState<OverviewResponse | null>(null);
  const [refreshStatus, setRefreshStatus] = useState<RefreshStatusResponse | null>(null);
  const [refreshNotice, setRefreshNotice] = useState<string | null>(null);
  const [refreshError, setRefreshError] = useState<string | null>(null);

  const bumpRefresh = useCallback(() => {
    setRefreshVersion((v) => v + 1);
  }, []);

  const loadMeta = useCallback(async () => {
    try {
      const [ov, st] = await Promise.all([api.getOverview(), api.getRefreshStatus()]);
      setOverviewMeta(ov);
      setRefreshStatus(st);
    } catch {
      // handled per-page
    }
  }, []);

  useEffect(() => {
    loadMeta();
  }, [loadMeta, refreshVersion]);

  useEffect(() => {
    if (!refreshStatus?.is_running) return;
    const timer = window.setInterval(async () => {
      try {
        const st = await api.getRefreshStatus();
        setRefreshStatus(st);
        if (!st.is_running) {
          if (st.latest_run?.status === 'completed') {
            setRefreshNotice(st.latest_run.message || 'Refresh completed.');
            setRefreshError(null);
            bumpRefresh();
          } else if (st.latest_run?.status === 'failed') {
            setRefreshError(st.latest_run.message || 'Refresh failed.');
            setRefreshNotice(null);
          }
        }
      } catch {
        // ignore transient poll error
      }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [refreshStatus?.is_running, bumpRefresh]);

  const handleRefresh = async () => {
    setRefreshError(null);
    setRefreshNotice(null);
    try {
      const res = await api.triggerRefresh();
      if (!res.accepted) {
        setRefreshNotice(res.message || 'Refresh already running.');
      }
      const st = await api.getRefreshStatus();
      setRefreshStatus(st);
    } catch (err) {
      setRefreshError(err instanceof Error ? err.message : 'Failed to start refresh.');
    }
  };

  const watchlistCount =
    (overviewMeta?.kpis.watchlist_videos ?? 0) + (overviewMeta?.kpis.watchlist_channels ?? 0);

  return (
    <AppContext.Provider value={{ refreshVersion, bumpRefresh, overviewMeta }}>
      <div className="flex min-h-screen bg-[#0A0A0B] text-[#F3F3F5]">
        {/* Slim Sidebar */}
        <aside className="sticky top-0 hidden h-screen w-[212px] shrink-0 flex-col border-r border-white/[0.06] bg-[#0C0C0E] lg:flex">
          <div className="flex h-12 items-center justify-between px-4">
            <div className="flex items-center gap-2">
              <SignalMark />
              <span className="text-[14px] font-medium tracking-[-0.02em] text-[#F3F3F5]">
                Signal
              </span>
            </div>
            <span className="font-mono text-[10px] text-[#52525B]">v2</span>
          </div>

          <nav className="flex-1 space-y-0.5 px-2.5 py-2">
            <div className="px-2 pb-1.5 pt-1 text-[10px] font-medium uppercase tracking-[0.08em] text-[#52525B]">
              Research
            </div>
            {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                className={({ isActive }) =>
                  `group relative flex h-8 items-center justify-between rounded-[6px] px-2.5 text-[13px] font-medium transition-colors ${
                    isActive
                      ? 'bg-white/[0.065] text-[#F3F3F5]'
                      : 'text-[#8A8A93] hover:bg-white/[0.03] hover:text-[#E4E4E7]'
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    {isActive && (
                      <span className="absolute left-0 top-1.5 bottom-1.5 w-[2px] rounded-r bg-[#818CF8]" />
                    )}
                    <span className="flex items-center gap-2.5">
                      <Icon
                        className={`h-[14px] w-[14px] transition-colors ${
                          isActive
                            ? 'text-[#A5B4FC]'
                            : 'text-[#6E6E77] group-hover:text-[#A1A1AA]'
                        }`}
                      />
                      {label}
                    </span>
                    {label === 'Watchlist' && watchlistCount > 0 && (
                      <span className="font-mono text-[11px] text-[#A1A1AA] tabular-nums">
                        {watchlistCount}
                      </span>
                    )}
                  </>
                )}
              </NavLink>
            ))}
          </nav>

          {/* Understated local DB status footer */}
          <div className="border-t border-white/[0.06] px-4 py-3 text-[11px] text-[#71717A]">
            <div className="flex items-center gap-2">
              <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-[#34D399]/80" />
              <span className="truncate font-mono text-[11px] text-[#A1A1AA]">
                {overviewMeta?.database ?? 'youtube.sqlite'}
              </span>
            </div>
            <div className="mt-1.5 flex items-center gap-1.5 font-mono text-[10.5px] text-[#52525B] tabular-nums">
              <span>{overviewMeta?.kpis.total_videos ?? '—'} vids</span>
              <span>·</span>
              <span>{overviewMeta?.kpis.total_channels ?? '—'} ch</span>
              <span>·</span>
              <span>{overviewMeta?.kpis.total_snapshots ?? '—'} snap</span>
            </div>
          </div>
        </aside>

        {/* Main Column */}
        <div className="flex min-w-0 flex-1 flex-col">
          {/* Translucent Hairline Header */}
          <header className="sticky top-0 z-20 flex h-12 items-center justify-between gap-3 border-b border-white/[0.06] bg-[#0A0A0B]/80 px-5 backdrop-blur-md lg:px-8">
            <div className="flex items-center gap-3">
              {/* Mobile Nav */}
              <div className="flex items-center gap-1 lg:hidden">
                <SignalMark />
                <div className="ml-1 flex items-center gap-0.5">
                  {NAV_ITEMS.map(({ to, label, end }) => (
                    <NavLink
                      key={to}
                      to={to}
                      end={end}
                      className={({ isActive }) =>
                        `rounded-[5px] px-2 py-1 text-[12px] font-medium ${
                          isActive ? 'bg-white/[0.08] text-[#F3F3F5]' : 'text-[#8A8A93]'
                        }`
                      }
                    >
                      {label}
                    </NavLink>
                  ))}
                </div>
              </div>
              <span className="hidden text-[12.5px] font-medium text-[#A1A1AA] lg:inline">
                {routeBreadcrumb(location.pathname)}
              </span>
            </div>

            <div className="flex items-center gap-3">
              <span className="hidden font-mono text-[11px] text-[#71717A] sm:inline">
                Observed {formatDateTime(overviewMeta?.observation_window.last_observed_at)}
              </span>
              <span className="hidden h-3 w-[1px] bg-white/[0.08] sm:inline-block" />
              <button
                onClick={handleRefresh}
                disabled={refreshStatus?.is_running}
                title={
                  refreshStatus?.api_key_configured === false
                    ? 'YOUTUBE_API_KEY not configured in .env'
                    : 'Run V1 refresh pipeline to collect new snapshots for tracked videos and channels'
                }
                className="inline-flex h-7 items-center gap-1.5 rounded-[5px] border border-white/[0.10] bg-white/[0.03] px-2.5 text-[12px] font-medium text-[#E4E4E7] transition hover:border-white/[0.18] hover:bg-white/[0.06] disabled:cursor-not-allowed disabled:opacity-50"
              >
                <RefreshCw
                  className={`h-3 w-3 text-[#A5B4FC] ${
                    refreshStatus?.is_running ? 'animate-spin' : ''
                  }`}
                />
                {refreshStatus?.is_running ? 'Refreshing...' : 'Refresh'}
              </button>
            </div>
          </header>

          {/* Refresh feedback banner */}
          {(refreshNotice || refreshError) && (
            <div className="border-b border-white/[0.06] bg-[#111113] px-5 py-2 lg:px-8">
              {refreshNotice && (
                <div className="mx-auto flex max-w-[1360px] items-center justify-between text-[12px] text-[#D4D4D8]">
                  <span className="flex items-center gap-2">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#34D399]" />
                    {refreshNotice}
                  </span>
                  <button
                    onClick={() => setRefreshNotice(null)}
                    className="text-[#71717A] hover:text-[#E4E4E7]"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}
              {refreshError && (
                <div className="mx-auto flex max-w-[1360px] items-center justify-between text-[12px] text-[#FCA5A5]">
                  <span className="flex items-center gap-2">
                    <AlertTriangle className="h-3.5 w-3.5 text-[#F87171]" />
                    {refreshError}
                  </span>
                  <button
                    onClick={() => setRefreshError(null)}
                    className="text-[#FCA5A5]/70 hover:text-white"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}
            </div>
          )}

          {/* Main Content */}
          <main className="mx-auto w-full max-w-[1360px] flex-1 px-5 py-7 lg:px-8">
            {children ?? <Outlet />}
          </main>
        </div>
      </div>
    </AppContext.Provider>
  );
}
