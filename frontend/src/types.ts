export interface ComplianceInfo {
  allow_derived_metrics: boolean;
  allow_extended_retention: boolean;
  requested_retention_days: number;
  effective_retention_days: number;
  retention_capped: boolean;
  max_standard_retention_days: number;
  disclosure: string;
}

export interface FreshnessInfo {
  first_observed_at?: string | null;
  last_observed_at?: string | null;
  hours_since_last_observation: number | null;
  stale_threshold_hours: number;
  is_stale: boolean;
}

export type TrendClassification =
  | 'breakout'
  | 'accelerating'
  | 'emerging'
  | 'sustained'
  | 'declining'
  | 'stable'
  | 'insufficient_data'
  | 'disabled_by_compliance'
  | string;

export interface VideoItem {
  id: string;
  channel_id: string;
  channel_title: string;
  title: string;
  description: string;
  published_at: string;
  observed_at: string;
  first_observed_at: string | null;
  observation_span_hours: number | null;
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
  recent_velocity_vph: number | null;
  previous_velocity_vph: number | null;
  velocity_ratio: number | null;
  view_acceleration: number | null;
  views_gained_latest: number | null;
  views_gained_24h: number | null;
  views_gained_7d: number | null;
  growth_pct_latest: number | null;
  growth_pct_24h: number | null;
  growth_pct_7d: number | null;
  views_to_subscriber_ratio: number | null;
  engagement_pct: number | null;
  baseline_peer_count: number;
  baseline_median_avg_vph: number | null;
  channel_relative_performance: number | null;
  age_adjusted_peer_count: number;
  age_adjusted_crp: number | null;
  is_small_channel_breakout: boolean;
  trend_classification: TrendClassification;
  trend_reason: string;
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
  acceleration: number | null;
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

export interface TrendsResponse {
  items: VideoItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  effective_sort: string;
  sort_dir: 'asc' | 'desc';
  classification: string;
  classification_counts: Record<string, number>;
  thresholds: Record<string, number>;
  compliance: ComplianceInfo;
}

export interface NicheItem {
  id: string;
  name: string;
  niche_type: 'category' | 'topic';
  tracked_videos: number;
  discovered_videos: number;
  videos_with_history: number;
  newly_discovered_24h: number;
  newly_discovered_7d: number;
  breakout_count: number;
  emerging_count: number;
  accelerating_count: number;
  sustained_count: number;
  declining_count: number;
  breakout_rate_pct: number | null;
  median_recent_vph: number | null;
  median_lifetime_vph: number | null;
  median_velocity_ratio: number | null;
  total_views_gained_24h: number | null;
  sample_size_warning: boolean;
}

export interface NicheTrendsResponse {
  categories: NicheItem[];
  topics: NicheItem[];
  dataset_context: {
    tracked_videos: number;
    videos_with_history: number;
    newly_discovered_24h: number;
    newly_discovered_7d: number;
    min_niche_sample_size?: number;
    note: string;
  };
  compliance: ComplianceInfo;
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
  freshness: FreshnessInfo;
  compliance: ComplianceInfo;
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
  trend_counts?: Record<string, number>;
  validation: Record<string, unknown>;
  compliance?: ComplianceInfo;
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
  status: 'running' | 'completed' | 'partial' | 'failed' | string;
  started_at: string;
  finished_at: string | null;
  duration_seconds: number | null;
  videos_updated: number | null;
  channels_updated: number | null;
  records_processed: number | null;
  snapshots_added: number | null;
  message: string | null;
  api_calls: Record<string, number>;
  errors?: string[];
  estimated_quota_units?: number;
  search_calls_used?: number;
  trigger_source?: string;
}

export interface RefreshStatusResponse {
  is_running: boolean;
  api_key_configured: boolean;
  latest_run: CollectionRun | null;
  history: CollectionRun[];
}

export interface QuotaToday {
  quota_date: string;
  next_reset_utc: string;
  general_units_used: number;
  general_budget_units: number;
  general_remaining_units: number;
  general_utilization_pct: number;
  search_calls_used: number;
  search_daily_budget: number;
  search_remaining_calls: number;
  search_utilization_pct: number;
  total_requests: number;
  failed_requests: number;
  by_endpoint: {
    endpoint: string;
    requests: number;
    estimated_units: number;
    search_calls: number;
    failed_requests: number;
  }[];
}

export interface SchedulerJobState {
  job_name: string;
  last_run_at: string | null;
  last_success_at: string | null;
  next_run_at: string | null;
  last_status: string | null;
  last_error: string | null;
  interval_hours: number | null;
  updated_at: string;
}

export interface CollectionMonitoringResponse {
  is_running: boolean;
  api_key_configured: boolean;
  active_lock: {
    lock_name: string;
    owner: string;
    acquired_at: string;
    expires_at: string;
  } | null;
  last_successful_collection_at: string | null;
  last_successful_run_type: string | null;
  next_scheduled_collection_at: string | null;
  jobs: SchedulerJobState[];
  recent_runs: CollectionRun[];
  counts: {
    tracked_videos: number;
    tracked_channels: number;
    video_snapshots: number;
    channel_snapshots: number;
  };
  freshness: FreshnessInfo;
  quota: QuotaToday;
  compliance: ComplianceInfo;
  scheduler_config: {
    refresh_interval_hours: number;
    discover_interval_hours: number;
    cleanup_interval_hours: number;
    stale_data_hours: number;
  };
}
