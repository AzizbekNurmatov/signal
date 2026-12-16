import type {
  ChannelDetailResponse,
  CollectionMonitoringResponse,
  FiltersResponse,
  NicheTrendsResponse,
  OverviewResponse,
  PaginatedChannels,
  PaginatedVideos,
  RefreshStatusResponse,
  TrendsResponse,
  VideoDetailResponse,
  WatchlistResponse,
} from './types';

const API_BASE = '/api';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    const text = await res.text().catch(() => '');
    try {
      const body = text ? JSON.parse(text) : null;
      if (body?.detail) detail = String(body.detail);
    } catch {
      if (res.status >= 500) {
        detail = 'Backend API unreachable (500). Make sure `signal-api` is running on port 8000.';
      }
    }
    if (res.status >= 500 && !text) {
      detail = 'Backend API unreachable (500). Make sure `signal-api` is running on port 8000.';
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export interface VideoQueryParams {
  scope?: 'discovered' | 'all';
  view?: 'all' | 'trending' | 'breakout';
  q?: string;
  category_id?: string;
  duration_bucket?: string;
  date_from?: string;
  date_to?: string;
  days?: number;
  channel_id?: string;
  watchlisted?: boolean;
  min_crp?: number;
  trend_classification?: string;
  small_channels_only?: boolean;
  sort_by?: string;
  sort_dir?: 'asc' | 'desc';
  page?: number;
  page_size?: number;
}

export interface TrendQueryParams {
  classification?: string;
  scope?: 'discovered' | 'all';
  q?: string;
  category_id?: string;
  duration_bucket?: string;
  days?: number;
  sort_by?: string;
  sort_dir?: 'asc' | 'desc';
  page?: number;
  page_size?: number;
}

export interface ChannelQueryParams {
  q?: string;
  watchlisted?: boolean;
  sort_by?: string;
  sort_dir?: 'asc' | 'desc';
  page?: number;
  page_size?: number;
}

function buildQuery(params: Record<string, unknown>): string {
  const qs = new URLSearchParams();
  for (const [key, val] of Object.entries(params)) {
    if (val === undefined || val === null || val === '' || val === 'all') continue;
    qs.set(key, String(val));
  }
  const str = qs.toString();
  return str ? `?${str}` : '';
}

export const api = {
  getOverview: () => request<OverviewResponse>('/overview'),
  getFilters: () => request<FiltersResponse>('/filters'),
  getVideos: (params: VideoQueryParams) =>
    request<PaginatedVideos>(`/videos${buildQuery(params as Record<string, unknown>)}`),
  getTrends: (params: TrendQueryParams) =>
    request<TrendsResponse>(`/trends${buildQuery(params as Record<string, unknown>)}`),
  getNicheTrends: () => request<NicheTrendsResponse>('/trends/niches'),
  getVideoDetail: (id: string) => request<VideoDetailResponse>(`/videos/${encodeURIComponent(id)}`),
  getChannels: (params: ChannelQueryParams) =>
    request<PaginatedChannels>(`/channels${buildQuery(params as Record<string, unknown>)}`),
  getChannelDetail: (id: string) =>
    request<ChannelDetailResponse>(`/channels/${encodeURIComponent(id)}`),
  getWatchlist: () => request<WatchlistResponse>('/watchlist'),
  addVideoWatchlist: (id: string, notes = '') =>
    request(`/watchlist/videos/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify({ notes }),
    }),
  removeVideoWatchlist: (id: string) =>
    request(`/watchlist/videos/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  addChannelWatchlist: (id: string, notes = '') =>
    request(`/watchlist/channels/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify({ notes }),
    }),
  removeChannelWatchlist: (id: string) =>
    request(`/watchlist/channels/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  getRefreshStatus: () => request<RefreshStatusResponse>('/refresh/status'),
  triggerRefresh: () =>
    request<{ accepted: boolean; run_id?: number; message?: string }>('/refresh', {
      method: 'POST',
    }),
  getCollectionStatus: () => request<CollectionMonitoringResponse>('/collection/status'),
  triggerCleanup: () =>
    request<{ status: string; message?: string; deleted?: Record<string, number> }>(
      '/collection/cleanup',
      { method: 'POST' },
    ),
  videosExportUrl: (params: VideoQueryParams) =>
    `${API_BASE}/export/videos.csv${buildQuery(params as Record<string, unknown>)}`,
  channelsExportUrl: (params: ChannelQueryParams) =>
    `${API_BASE}/export/channels.csv${buildQuery(params as Record<string, unknown>)}`,
};
