export interface VideoItem {
  id: string;
  channel_id: string;
  channel_title: string;
  title: string;
  description: string;
  published_at: string;
  observed_at: string;
  category_id: string | null;
  category_name: string;
  duration_seconds: number | null;
  duration_bucket: '<=180s' | '>180s' | 'unknown' | string;
  thumbnail_url: string | null;
  live_status: string;
  url: string;
  discovered: boolean;
  discovery_sources: string[];
  view_count: number | null;
  like_count: number | null;
  comment_count: number | null;
  subscriber_count: number | null;
  age_hours: number | null;
  avg_views_per_hour: number | null;
  interval_hours: number | null;
  interval_views_per_hour: number | null;
  views_to_subscriber_ratio: number | null;
  engagement_pct: number | null;
  baseline_peer_count: number;
  baseline_median_avg_vph: number | null;
  channel_relative_performance: number | null;
  snapshot_count: number;
  watchlisted: boolean;
  watchlist_notes: string | null;
  watchlist_added_at: string | null;
}

export interface VideoSnapshot {
  observed_at: string;
  view_count: number | null;
  like_count: number | null;
  comment_count: number | null;
  delta_views: number | null;
  interval_hours: number | null;
  interval_views_per_hour: number | null;
}

export interface ChannelSummary {
  id: string;
  title: string;
  subscriber_count: number | null;
  hidden_subscribers: boolean;
  view_count: number | null;
  video_count: number | null;
  fetched_at: string;
  url: string;
  watchlisted: boolean;
}

export interface ChannelItem extends ChannelSummary {
  tracked_videos: number;
  discovered_videos: number;
  short_form_videos: number;
  long_form_videos: number;
  median_avg_vph: number | null;
  max_channel_relative_performance: number | null;
  top_video: {
    id: string;
    title: string;
    view_count: number | null;
    channel_relative_performance: number | null;
  } | null;
  snapshot_count: number;
  watchlist_notes: string | null;
  watchlist_added_at: string | null;
}

export interface ChannelSnapshot {
  observed_at: string;
  subscriber_count: number | null;
  view_count: number | null;
  video_count: number | null;
}

export interface PaginatedVideos {
  items: VideoItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  effective_sort: string;
  sort_dir: 'asc' | 'desc';
  interval_available_count: number;
}

export interface PaginatedChannels {
  items: ChannelItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  effective_sort: string;
  sort_dir: 'asc' | 'desc';
}

export interface VideoDetailResponse {
  video: VideoItem;
  channel: ChannelSummary | null;
  snapshots: VideoSnapshot[];
  baseline_peers: VideoItem[];
}

export interface ChannelDetailResponse {
  channel: ChannelItem;
  snapshots: ChannelSnapshot[];
  videos: VideoItem[];
}

export interface OverviewResponse {
  database: string;
  kpis: {
    total_videos: number;
    discovered_videos: number;
    total_channels: number;
    total_snapshots: number;
    videos_with_interval_growth: number;
    videos_with_breakout_baseline: number;
    median_discovered_vph: number | null;
    total_discovered_views: number;
    watchlist_videos: number;
    watchlist_channels: number;
  };
  observation_window: {
    first_observed_at: string | null;
    last_observed_at: string | null;
  };
  trending_metric_used?: string;
  format_breakdown: {
    bucket: string;
    label: string;
    all_count: number;
    discovered_count: number;
  }[];
  category_breakdown: {
    category_id: string | null;
    category_name: string;
    video_count: number;
    discovered_count: number;
    median_avg_vph: number | null;
  }[];
  top_trending: VideoItem[];
  top_breakout: VideoItem[];
  validation: Record<string, unknown>;
}

export interface FiltersResponse {
  database: string;
  categories: { id: string; name: string; count: number }[];
  duration_buckets: { id: string; label: string }[];
  sources: { source: string; count: number; last_seen_at: string }[];
  published_range: { min: string | null; max: string | null };
}

export interface WatchlistResponse {
  videos: VideoItem[];
  channels: ChannelItem[];
}

export interface CollectionRun {
  id: number;
  run_type: string;
  status: 'running' | 'completed' | 'failed' | string;
  started_at: string;
  finished_at: string | null;
  videos_updated: number | null;
  channels_updated: number | null;
  message: string | null;
  api_calls: Record<string, number>;
}

export interface RefreshStatusResponse {
  is_running: boolean;
  api_key_configured: boolean;
  latest_run: CollectionRun | null;
  history: CollectionRun[];
}
