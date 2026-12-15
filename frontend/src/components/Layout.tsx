import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import {
  Activity,
  Bookmark,
  CheckCircle2,
  Database,
  Flame,
  LayoutDashboard,
  Radio,
  RefreshCw,
  TrendingUp,
  Users,
  AlertTriangle,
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
  { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/trending', label: 'Trending', icon: TrendingUp },
  { to: '/breakout', label: 'Breakout', icon: Flame },
  { to: '/channels', label: 'Channels', icon: Users },
  { to: '/watchlist', label: 'Watchlist', icon: Bookmark },
];

export function Layout({ children }: { children?: ReactNode }) {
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

  // Poll refresh status while a refresh is running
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
      <div className="flex min-h-screen bg-[#090d16] text-slate-100">
        {/* Sidebar */}
        <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-slate-800/80 bg-[#0b1120] lg:flex">
          <div className="flex items-center gap-2.5 border-b border-slate-800/80 px-5 py-4">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-cyan-400 to-blue-600 text-slate-950 shadow-sm shadow-cyan-500/20">
              <Radio className="h-4 w-4 stroke-[2.5]" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight text-white">Signal</div>
              <div className="text-[11px] text-slate-400">YouTube Research v2</div>
            </div>
          </div>

          <nav className="flex-1 space-y-1 px-3 py-4">
            {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                className={({ isActive }) =>
                  `flex items-center justify-between rounded-lg px-3 py-2 text-sm font-medium transition ${
                    isActive
                      ? 'bg-cyan-500/12 text-cyan-300 ring-1 ring-inset ring-cyan-500/25'
                      : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-100'
                  }`
                }
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4" />
                  {label}
                </span>
                {label === 'Watchlist' && watchlistCount > 0 && (
                  <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[11px] font-semibold text-amber-300 tabular-nums">
                    {watchlistCount}
                  </span>
                )}
              </NavLink>
            ))}
          </nav>

          <div className="border-t border-slate-800/80 p-4 text-xs text-slate-400">
            <div className="flex items-center gap-2 text-slate-300">
              <Database className="h-3.5 w-3.5 text-cyan-400" />
              <span className="truncate font-mono text-[11px]">
                {overviewMeta?.database ?? 'youtube.sqlite'}
              </span>
            </div>
            <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-500">
              <span>Tracked videos</span>
              <span className="font-mono text-slate-300 tabular-nums">
                {overviewMeta?.kpis.total_videos ?? '—'}
              </span>
            </div>
            <div className="mt-1 flex items-center justify-between text-[11px] text-slate-500">
              <span>Snapshots</span>
              <span className="font-mono text-slate-300 tabular-nums">
                {overviewMeta?.kpis.total_snapshots ?? '—'}
              </span>
            </div>
            <p className="mt-3 border-t border-slate-800/80 pt-2.5 text-[10px] leading-relaxed text-slate-500">
              Local exploratory metrics derived from public YouTube Data API v3 snapshots.
            </p>
          </div>
        </aside>

        {/* Main Column */}
        <div className="flex min-w-0 flex-1 flex-col">
          {/* Top Bar */}
          <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 bg-[#090d16]/90 px-4 py-3 backdrop-blur-md lg:px-8">
            <div className="flex items-center gap-4">
              {/* Mobile nav */}
              <div className="flex items-center gap-1 lg:hidden">
                <Radio className="mr-1 h-4 w-4 text-cyan-400" />
                {NAV_ITEMS.map(({ to, label, end }) => (
                  <NavLink
                    key={to}
                    to={to}
                    end={end}
                    className={({ isActive }) =>
                      `rounded-md px-2 py-1 text-xs font-medium ${
                        isActive ? 'bg-cyan-500/15 text-cyan-300' : 'text-slate-400'
                      }`
                    }
                  >
                    {label}
                  </NavLink>
                ))}
              </div>
              <div className="hidden items-center gap-2 text-xs text-slate-400 sm:flex">
                <Activity className="h-3.5 w-3.5 text-emerald-400" />
                <span>
                  Last snapshot:{' '}
                  <strong className="font-medium text-slate-200">
                    {formatDateTime(overviewMeta?.observation_window.last_observed_at)}
                  </strong>
                </span>
              </div>
            </div>

            <div className="flex items-center gap-3">
              {refreshStatus?.latest_run && !refreshStatus.is_running && (
                <span
                  className="hidden text-[11px] text-slate-500 xl:inline"
                  title={refreshStatus.latest_run.message ?? undefined}
                >
                  Last refresh ({refreshStatus.latest_run.status}):{' '}
                  {formatDateTime(refreshStatus.latest_run.finished_at ?? refreshStatus.latest_run.started_at)}
                </span>
              )}
              <button
                onClick={handleRefresh}
                disabled={refreshStatus?.is_running}
                title={
                  refreshStatus?.api_key_configured === false
                    ? 'YOUTUBE_API_KEY not configured in .env'
                    : 'Run V1 refresh pipeline to collect new snapshots for tracked videos and channels'
                }
                className="inline-flex items-center gap-2 rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-3 py-1.5 text-xs font-semibold text-cyan-200 transition hover:bg-cyan-500/20 disabled:cursor-not-allowed disabled:opacity-60"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${refreshStatus?.is_running ? 'animate-spin' : ''}`}
                />
                {refreshStatus?.is_running ? 'Refreshing...' : 'Refresh Data'}
              </button>
            </div>
          </header>

          {/* Refresh status feedback banner */}
          {(refreshNotice || refreshError) && (
            <div className="px-4 pt-3 lg:px-8">
              {refreshNotice && (
                <div className="flex items-center justify-between rounded-lg border border-emerald-500/30 bg-emerald-950/40 px-3.5 py-2 text-xs text-emerald-200">
                  <span className="flex items-center gap-2">
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                    {refreshNotice}
                  </span>
                  <button
                    onClick={() => setRefreshNotice(null)}
                    className="text-emerald-300 hover:text-white"
                  >
                    Dismiss
                  </button>
                </div>
              )}
              {refreshError && (
                <div className="flex items-center justify-between rounded-lg border border-rose-500/30 bg-rose-950/40 px-3.5 py-2 text-xs text-rose-200">
                  <span className="flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4 text-rose-400" />
                    {refreshError}
                  </span>
                  <button
                    onClick={() => setRefreshError(null)}
                    className="text-rose-300 hover:text-white"
                  >
                    Dismiss
                  </button>
                </div>
              )}
            </div>
          )}

          {/* Page Content */}
          <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 lg:px-8">
            {children ?? <Outlet />}
          </main>
        </div>
      </div>
    </AppContext.Provider>
  );
}
