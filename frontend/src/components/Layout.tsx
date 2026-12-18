import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  Bookmark,
  CheckCircle2,
  Compass,
  Flame,
  Layers,
  LayoutGrid,
  RefreshCw,
  TrendingUp,
  Users,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { OverviewResponse, RefreshStatusResponse } from '../types';
import { formatDateTime } from '../utils/format';
import { ModeBadge } from './CollectionHealthPanel';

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
  { to: '/niche-radar', label: 'Niche Radar', icon: Compass },
  { to: '/trending', label: 'Trends', icon: TrendingUp },
  { to: '/breakout', label: 'Breakout', icon: Flame },
  { to: '/niches', label: 'Niches', icon: Layers },
  { to: '/channels', label: 'Channels', icon: Users },
  { to: '/watchlist', label: 'Watchlist', icon: Bookmark },
  { to: '/monitor', label: 'Monitor', icon: Activity },
];

function routeBreadcrumb(pathname: string): string {
  if (pathname === '/') return 'Overview';
  if (pathname.startsWith('/niche-radar/')) return 'Niche Radar / Detail';
  if (pathname.startsWith('/niche-radar')) return 'Niche Radar';
  if (pathname.startsWith('/trending') || pathname.startsWith('/trends')) return 'Trends';
  if (pathname.startsWith('/breakout')) return 'Breakout';
  if (pathname.startsWith('/niches')) return 'Niche Intelligence';
  if (pathname.startsWith('/monitor')) return 'Collection Monitor';
  if (pathname.startsWith('/channels/')) return 'Channels / Detail';
  if (pathname.startsWith('/channels')) return 'Channels';
  if (pathname.startsWith('/videos/')) return 'Video / Detail';
  if (pathname.startsWith('/watchlist')) return 'Watchlist';
  return 'Signal';
}

function SignalMark() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 16 16"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      <rect x="1.5" y="9.5" width="2.5" height="5" rx="0.75" fill="#94A3B8" />
      <rect x="6.75" y="5.5" width="2.5" height="9" rx="0.75" fill="#475569" />
      <rect x="12" y="1.5" width="2.5" height="13" rx="0.75" fill="#4F46E5" />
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
      <div className="flex min-h-screen text-[#0F172A]">
        {/* Slim Translucent Sidebar */}
        <aside className="sticky top-0 hidden h-screen w-[220px] shrink-0 flex-col border-r border-slate-900/[0.07] bg-[#EEF0F7]/70 backdrop-blur-md lg:flex">
          <div className="flex h-14 items-center justify-between px-4">
            <div className="flex items-center gap-2.5">
              <SignalMark />
              <span className="text-[15px] font-semibold tracking-[-0.025em] text-[#0F172A]">
                Signal
              </span>
            </div>
            <span className="rounded bg-slate-900/[0.05] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#64748B]">
              v4.1
            </span>
          </div>

          <nav className="flex-1 space-y-0.5 px-3 py-2">
            <div className="px-2.5 pb-1.5 pt-1 text-[10.5px] font-semibold uppercase tracking-[0.08em] text-[#94A3B8]">
              Workspace
            </div>
            {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                className={({ isActive }) =>
                  `group relative flex h-9 items-center justify-between rounded-[7px] px-2.5 text-[13.5px] font-medium transition-all ${
                    isActive
                      ? 'bg-white/90 text-[#0F172A] shadow-[0_1px_2px_rgba(15,23,42,0.06)] ring-1 ring-slate-900/[0.06]'
                      : 'text-[#475569] hover:bg-white/50 hover:text-[#0F172A]'
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <span className="flex items-center gap-2.5">
                      <Icon
                        className={`h-[15px] w-[15px] transition-colors ${
                          isActive
                            ? 'text-[#4F46E5]'
                            : 'text-[#64748B] group-hover:text-[#334155]'
                        }`}
                      />
                      {label}
                    </span>
                    {label === 'Watchlist' && watchlistCount > 0 && (
                      <span className="rounded-full bg-[#4F46E5]/[0.10] px-1.5 py-[1px] font-mono text-[11px] font-medium text-[#4338CA] tabular-nums">
                        {watchlistCount}
                      </span>
                    )}
                  </>
                )}
              </NavLink>
            ))}
          </nav>

          {/* Local DB status footer */}
          <div className="border-t border-slate-900/[0.06] px-4 py-3.5 text-[11.5px] text-[#64748B]">
            <div className="flex items-center justify-between gap-2">
              <div className="flex min-w-0 items-center gap-2">
                <span
                  className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                    overviewMeta?.operating_mode === 'demo' ? 'bg-[#D97706]' : 'bg-[#059669]'
                  }`}
                />
                <span className="truncate font-mono text-[11.5px] font-medium text-[#334155]">
                  {overviewMeta?.database ?? 'youtube.sqlite'}
                </span>
              </div>
              <ModeBadge mode={overviewMeta?.operating_mode ?? 'live'} />
            </div>
            <div className="mt-1.5 flex items-center gap-1.5 font-mono text-[11px] text-[#64748B] tabular-nums">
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
          {/* Translucent Glass Header */}
          <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-slate-900/[0.065] bg-[#F5F6FA]/80 px-5 backdrop-blur-xl lg:px-9">
            <div className="flex items-center gap-3">
              <div className="flex items-center gap-1 lg:hidden">
                <SignalMark />
                <div className="ml-1.5 flex items-center gap-0.5">
                  {NAV_ITEMS.map(({ to, label, end }) => (
                    <NavLink
                      key={to}
                      to={to}
                      end={end}
                      className={({ isActive }) =>
                        `rounded-[6px] px-2 py-1 text-[12px] font-medium ${
                          isActive
                            ? 'bg-white text-[#0F172A] shadow-xs'
                            : 'text-[#64748B]'
                        }`
                      }
                    >
                      {label}
                    </NavLink>
                  ))}
                </div>
              </div>
              <span className="hidden text-[13px] font-medium text-[#64748B] lg:inline">
                {routeBreadcrumb(location.pathname)}
              </span>
            </div>

            <div className="flex items-center gap-3.5">
              <span className="hidden font-mono text-[11.5px] text-[#64748B] sm:inline">
                Observed {formatDateTime(overviewMeta?.observation_window.last_observed_at)}
              </span>
              <span className="hidden h-3.5 w-[1px] bg-slate-900/[0.09] sm:inline-block" />
              <button
                onClick={handleRefresh}
                disabled={refreshStatus?.is_running}
                title={
                  refreshStatus?.api_key_configured === false
                    ? 'YOUTUBE_API_KEY not configured in .env'
                    : 'Run V1 refresh pipeline to collect new snapshots for tracked videos and channels'
                }
                className="surface-control inline-flex h-8 items-center gap-1.5 rounded-[7px] px-3 text-[12.5px] font-medium text-[#0F172A] transition hover:border-slate-900/[0.18] hover:bg-white disabled:cursor-not-allowed disabled:opacity-50"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 text-[#4F46E5] ${
                    refreshStatus?.is_running ? 'animate-spin' : ''
                  }`}
                />
                {refreshStatus?.is_running ? 'Refreshing...' : 'Refresh'}
              </button>
            </div>
          </header>

          {/* Refresh feedback banner */}
          {(refreshNotice || refreshError) && (
            <div className="border-b border-slate-900/[0.07] bg-white/80 px-5 py-2.5 backdrop-blur-md lg:px-9">
              {refreshNotice && (
                <div className="mx-auto flex max-w-[1360px] items-center justify-between text-[12.5px] text-[#0F172A]">
                  <span className="flex items-center gap-2">
                    <CheckCircle2 className="h-4 w-4 text-[#059669]" />
                    {refreshNotice}
                  </span>
                  <button
                    onClick={() => setRefreshNotice(null)}
                    className="text-[#64748B] hover:text-[#0F172A]"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}
              {refreshError && (
                <div className="mx-auto flex max-w-[1360px] items-center justify-between text-[12.5px] text-[#991B1B]">
                  <span className="flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4 text-[#DC2626]" />
                    {refreshError}
                  </span>
                  <button
                    onClick={() => setRefreshError(null)}
                    className="text-[#991B1B]/70 hover:text-[#991B1B]"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}
            </div>
          )}

          {/* Main Content */}
          <main className="mx-auto w-full max-w-[1360px] flex-1 px-5 py-8 lg:px-9">
            {children ?? <Outlet />}
            <footer className="mt-12 border-t border-slate-900/[0.06] pt-4 text-[11.5px] text-[#94A3B8]">
              Signal V4.1 · Data source: YouTube Data API v3 (or isolated synthetic demo fixtures in
              Demo mode). Local exploratory observations — not official YouTube Analytics.
            </footer>
          </main>
        </div>
      </div>
    </AppContext.Provider>
  );
}
