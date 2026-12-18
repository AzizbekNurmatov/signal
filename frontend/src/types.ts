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
  operating_mode?: 'live' | 'demo' | string;
  collection_health?: CollectionHealth;
  readiness?: DataReadiness;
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
  status: 'running' | 'completed' | 'partial' | 'failed' | 'paused' | string;
  started_at: string;
  finished_at: string | null;
  duration_seconds: number | null;
  videos_updated: number | null;
  channels_updated: number | null;
  records_processed: number | null;
  snapshots_added: number | null;
  new_videos_discovered?: number;
  videos_refreshed?: number;
  language_accepted_count?: number;
  language_rejected_count?: number;
  language_unverified_count?: number;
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
  operating_mode?: 'live' | 'demo' | string;
  overall_status?: OperationalHealthStatus;
  latest_run: CollectionRun | null;
  history: CollectionRun[];
}

export type OperationalHealthStatus =
  | 'healthy'
  | 'collecting'
  | 'stale'
  | 'paused'
  | 'quota_exhausted'
  | 'failed'
  | 'not_started'
  | string;

export interface ReadinessMilestone {
  id: string;
  label: string;
  title: string;
  reached: boolean;
  current: boolean;
}

export interface WindowAvailability {
  available: boolean;
  reason: string;
}

export interface DataReadiness {
  stage_id: string;
  stage_label: string;
  stage_description: string;
  tracking_started_at: string | null;
  tracking_duration_hours: number;
  tracking_days: number;
  first_observed_at: string | null;
  last_observed_at: string | null;
  dataset_span_hours: number;
  coverage_days: number;
  total_observations: number;
  observed_videos: number;
  videos_with_multiple_observations: number;
  max_observation_span_hours: number;
  median_observation_span_hours: number;
  milestones: ReadinessMilestone[];
  windows: {
    interval_growth: WindowAvailability;
    window_24h: WindowAvailability;
    window_7d: WindowAvailability;
  };
  disclaimer: string;
}

export interface CollectionHealth {
  operating_mode: 'live' | 'demo' | string;
  overall_status: OperationalHealthStatus;
  scheduler_status: string;
  api_key_configured: boolean;
  api_key_error: string | null;
  last_successful_collection_at: string | null;
  last_successful_run_type: string | null;
  next_scheduled_collection_at: string | null;
  hours_since_last_refresh: number | null;
  stale_threshold_hours: number;
  is_stale: boolean;
  counts: {
    tracked_videos: number;
    tracked_channels: number;
    video_snapshots: number;
    channel_snapshots: number;
  };
  latest_run_metrics: {
    newly_discovered_videos: number;
    videos_refreshed: number;
    latest_run_id: number | null;
    latest_run_type: string | null;
    latest_run_status: string | null;
    latest_run_finished_at: string | null;
  };
  language_filter: {
    english_only_enabled: boolean;
    latest_accepted: number;
    latest_rejected: number;
    latest_unverified: number;
    total_accepted: number;
    total_rejected: number;
    total_unverified: number;
  };
  quota: QuotaToday;
  readiness: DataReadiness;
  latest_errors: string[];
  data_source: string;
  compliance: ComplianceInfo;
}

export interface QuotaToday {
  is_estimated?: boolean;
  estimation_note?: string;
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
  estimated_youtube_total_units?: number;
  total_requests: number;
  failed_requests: number;
  paused?: boolean;
  paused_until_utc?: string | null;
  paused_reason?: string | null;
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
  operating_mode?: 'live' | 'demo' | string;
  health?: CollectionHealth;
  readiness?: DataReadiness;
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

// --- V4 Niche Radar Types ---

export type ConfidenceLabel = 'high' | 'moderate' | 'low' | 'insufficient' | string;

export interface NicheAnalysisRun {
  id: number;
  status: 'running' | 'completed' | 'failed' | 'insufficient_data' | string;
  started_at: string;
  finished_at: string | null;
  duration_seconds: number | null;
  trigger_source: string | null;
  embedding_model: string | null;
  embedding_backend: string | null;
  clustering_algorithm: string | null;
  scoring_version: string | null;
  videos_analyzed: number;
  embeddings_computed: number;
  embeddings_cached: number;
  niches_discovered: number;
  unclassified_videos: number;
  message: string | null;
  warnings: string[];
}

export interface NicheRadarItem {
  id: string;
  slug: string;
  name: string;
  auto_label: string;
  custom_label: string | null;
  description: string;
  broad_category: string;
  content_type: 'long_form' | 'short_form' | string;
  keywords: string[];
  representative_titles: string[];
  first_discovered_at: string;
  last_seen_at: string;
  observed_at: string;
  sampled_videos: number;
  unique_creators: number;
  median_views: number | null;
  total_views: number | null;
  median_avg_vph: number | null;
  median_interval_vph: number | null;
  median_growth_pct_24h: number | null;
  median_crp: number | null;
  median_views_to_subs: number | null;
  breakout_count: number;
  breakout_frequency: number | null;
  recent_uploads_7d: number;
  recent_uploads_30d: number;
  median_subscribers: number | null;
  creator_concentration_hhi: number | null;
  top_creator_share: number | null;
  short_form_count: number;
  long_form_count: number;
  small_creator_video_count: number;
  small_creator_unique_count: number;
  small_creator_breakout_count: number;
  small_creator_breakout_rate: number | null;
  small_creator_success_rate: number | null;
  opportunity_score: number | null;
  opportunity_rank_eligible: boolean;
  is_provisional: boolean;
  confidence_score: number | null;
  confidence_label: ConfidenceLabel;
  scoring_version: string | null;
  data_freshness_hours: number | null;
  metadata_completeness: number | null;
  component_scores: {
    demand: number | null;
    momentum: number | null;
    small_creator_success: number | null;
    breakout_frequency: number | null;
    competitive_accessibility: number | null;
  };
  missing_components: string[];
  score_explanation: string;
  limitations: string[];
}

export interface NicheLandscapePoint {
  id: string;
  name: string;
  broad_category: string;
  content_type: string;
  opportunity_score: number | null;
  demand_score: number | null;
  competitive_accessibility_score: number | null;
  small_creator_success_score: number | null;
  breakout_frequency: number | null;
  sampled_videos: number;
  unique_creators: number;
  confidence_label: ConfidenceLabel;
  is_provisional: boolean;
}

export interface NicheRadarOverviewResponse {
  database: string;
  is_demo: boolean;
  kpis: {
    discovered_niches: number;
    total_discovered_niches: number;
    high_opportunity_niches: number;
    strong_small_creator_niches: number;
    positive_momentum_niches: number;
    tracked_videos: number;
    assigned_videos: number;
    unclassified_videos: number;
    sample_coverage_pct: number;
  };
  last_analysis: NicheAnalysisRun | null;
  latest_run: NicheAnalysisRun | null;
  broad_categories: string[];
  landscape: NicheLandscapePoint[];
  scoring_config: Record<string, unknown>;
  compliance: ComplianceInfo;
  dataset_note: string;
}

export interface NicheRadarListResponse {
  items: NicheRadarItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  effective_sort: string;
  sort_dir: 'asc' | 'desc';
  last_analysis_at: string | null;
  compliance: ComplianceInfo;
}

export interface NicheScoreBreakdown {
  scoring_version: string;
  opportunity_score: number | null;
  rank_eligible: boolean;
  is_provisional: boolean;
  base_weights: Record<string, number>;
  effective_weights: Record<string, number>;
  components: Record<
    string,
    {
      score: number | null;
      base_weight: number;
      effective_weight: number;
      available: boolean;
    }
  >;
  missing_components: string[];
  explanation: string;
}

export interface NicheConfidenceBreakdown {
  score: number;
  label: ConfidenceLabel;
  components: Record<string, number>;
  limitations: string[];
}

export interface CreatorSegmentItem {
  segment: string;
  label: string;
  is_small_creator: boolean;
  video_count: number;
  unique_creators: number;
  median_views: number | null;
  median_avg_vph: number | null;
  median_crp: number | null;
  median_views_to_subs: number | null;
  breakout_count: number;
  breakout_rate: number | null;
  successful_video_count: number;
}

export interface TitlePatternItem {
  pattern: string;
  label: string;
  sample_count: number;
  share_pct: number;
  successful_count: number;
  successful_share_pct: number | null;
  median_views_with: number | null;
  median_views_without: number | null;
  views_lift_ratio: number | null;
  median_vph_with: number | null;
  median_vph_without: number | null;
  low_sample_warning: boolean;
}

export interface DurationRangeItem {
  range: string;
  sample_count: number;
  share_pct: number;
  median_views: number | null;
  median_vph: number | null;
  median_crp: number | null;
  successful_count: number;
}

export interface FormatDistItem {
  format: string;
  sample_count: number;
  share_pct: number;
  median_views: number | null;
  median_vph: number | null;
  successful_count: number;
}

export interface NicheVideoItem {
  id: string;
  title: string;
  channel_id: string;
  channel_title: string;
  subscriber_count: number | null;
  creator_segment: string;
  is_small_creator: boolean;
  published_at: string;
  observed_at: string;
  duration_seconds: number | null;
  duration_bucket: string;
  thumbnail_url: string | null;
  url: string;
  view_count: number | null;
  like_count: number | null;
  comment_count: number | null;
  avg_views_per_hour: number | null;
  recent_velocity_vph: number | null;
  channel_relative_performance: number | null;
  views_to_subscriber_ratio: number | null;
  baseline_peer_count: number;
  is_small_channel_breakout: boolean;
  trend_classification: TrendClassification;
  trend_reason: string;
  broad_category: string;
  content_format: string;
  similarity_score: number | null;
}

export interface SmallCreatorSummary {
  channel_id: string;
  channel_title: string;
  subscriber_count: number | null;
  creator_segment: string;
  video_count: number;
  breakout_count: number;
  median_views: number | null;
  max_crp: number | null;
  top_video: {
    id: string;
    title: string;
    view_count: number | null;
    channel_relative_performance: number | null;
  };
}

export interface RelatedNicheItem {
  id: string;
  name: string;
  broad_category: string;
  content_type: string;
  similarity: number;
  opportunity_score: number | null;
  sampled_videos: number;
  confidence_label: ConfidenceLabel;
}

export interface NicheRadarDetailResponse {
  niche: NicheRadarItem;
  score_breakdown: NicheScoreBreakdown;
  confidence_breakdown: NicheConfidenceBreakdown;
  creator_segments: {
    segments: CreatorSegmentItem[];
    small_creator_video_count: number;
    small_creator_unique_count: number;
    small_creator_breakout_count: number;
    small_creator_breakout_rate: number | null;
    small_creator_success_rate: number | null;
    small_creator_median_crp: number | null;
    small_creator_median_views_to_subs: number | null;
    non_large_creator_share: number | null;
    dominant_channel_warning: boolean;
  };
  pattern_analysis: {
    title_patterns: TitlePatternItem[];
    title_lengths: {
      bucket: string;
      sample_count: number;
      share_pct: number;
      median_views: number | null;
      median_vph: number | null;
      successful_count: number;
    }[];
    duration_ranges: DurationRangeItem[];
    format_distribution: FormatDistItem[];
    publishing_activity: {
      uploads_7d: number;
      uploads_30d: number;
      median_videos_per_creator: number | null;
    };
    caveat: string;
  };
  format_distribution: FormatDistItem[];
  successful_videos: NicheVideoItem[];
  successful_small_creators: SmallCreatorSummary[];
  related_niches: RelatedNicheItem[];
  history_count: number;
  compliance: ComplianceInfo;
}

export interface NicheRadarHistoryPoint {
  observed_at: string;
  run_id: number | null;
  sampled_videos: number;
  unique_creators: number;
  median_views: number | null;
  total_views: number | null;
  median_avg_vph: number | null;
  median_interval_vph: number | null;
  median_growth_pct_24h: number | null;
  breakout_count: number;
  breakout_frequency: number | null;
  opportunity_score: number | null;
  confidence_score: number | null;
  confidence_label: ConfidenceLabel;
}

export interface NicheRadarHistoryResponse {
  niche_id: string;
  name: string;
  content_type: string;
  points: NicheRadarHistoryPoint[];
}

export interface NicheRadarStatusResponse {
  is_running: boolean;
  stage: string;
  progress: number;
  last_error: string | null;
  active_lock: {
    lock_name: string;
    owner: string;
    acquired_at: string;
    expires_at: string;
  } | null;
  latest_run: NicheAnalysisRun | null;
  last_successful_run: NicheAnalysisRun | null;
  recent_runs: NicheAnalysisRun[];
}
