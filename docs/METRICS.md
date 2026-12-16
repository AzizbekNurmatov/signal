# Signal V3 Metric Definitions, Trend Formulas & Compliance

All calculated values are **local exploratory metrics**, not official YouTube analytics. Raw API
counts remain in separate columns. API Data-derived analytics and extended historical retention
(>30 calendar days) are subject to Google's
[YouTube API Services Developer Policies](https://developers.google.com/youtube/terms/developer-policies)
and [Derived Metrics Policy](https://developers.google.com/youtube/terms/derived-metrics-policy).

By default (`YT_ALLOW_DERIVED_METRICS=false` and `YT_ALLOW_EXTENDED_RETENTION=false`):
- Derived analytics are gated off (returning `NULL`/`NaN` and classification `disabled_by_compliance`).
- Stored YouTube API data is capped at **30 calendar days** (`YT_RETENTION_DAYS <= 30`).

---

## Core & Historical Metrics

| Column | Formula / Definition | Caveat |
| --- | --- | --- |
| `age_hours` | `(observed_at - published_at)` in hours | Uses latest observation timestamp, not wall clock |
| `avg_views_per_hour` | `view_count / age_hours` | **Lifetime average**, not current velocity; null if `age_hours < 1` or live/upcoming |
| `interval_views_per_hour` / `recent_velocity_vph` | `(v_latest - v_prev) / elapsed_hours` | **Observed interval velocity**; requires >=2 snapshots, positive elapsed time, and non-negative delta |
| `previous_velocity_vph` | `(v_prev - v_prev2) / prev_elapsed_hours` | Observed velocity over the preceding interval; requires >=3 snapshots |
| `velocity_ratio` | `recent_velocity_vph / previous_velocity_vph` | Null if `previous_velocity_vph <= 0` or <3 snapshots |
| `view_acceleration` | `(recent_velocity_vph - previous_velocity_vph) / ((dt_latest + dt_prev) / 2)` | Units: views / hour²; requires >=3 valid snapshots |
| `views_gained_latest` | `v_latest - v_prev` | Null for negative count corrections or <2 snapshots |
| `views_gained_24h` | `v_latest - v_anchor_24h` | Anchor must be an actual observed snapshot 12h–30h prior (closest to 24h); never fabricated |
| `views_gained_7d` | `v_latest - v_anchor_7d` | Anchor must be an actual observed snapshot 5.5d–8.5d prior (closest to 7d); never fabricated |
| `growth_pct_latest` / `_24h` / `_7d` | `100 × views_gained / base_views` | Null when `base_views <= 0` or anchor unavailable |
| `views_to_subscriber_ratio` | `view_count / subscriber_count` | Rounded subscriber count; null if hidden/zero/missing |
| `engagement_pct` | `100 × (like_count + comment_count) / view_count` | Null if likes/comments unavailable or zero views |
| `baseline_median_avg_vph` | Median `avg_views_per_hour` of same-channel, same-bucket peers | Requires >=3 valid non-live peers; excludes focal video |
| `channel_relative_performance` | `avg_views_per_hour / baseline_median_avg_vph` | Rough channel-relative signal, not a predictive model |
| `age_adjusted_crp` | `avg_views_per_hour / median(age-comparable peers)` | Restricts peers to a 3x age band (or +7d for <72h videos); requires >=3 peers |
| `is_small_channel_breakout` | `subscriber_count <= 100,000` AND `crp >= 3.0` AND `peers >= 3` AND `views >= 500` | Highlights breakout outliers from smaller channels |
| `duration_bucket` | `<=180s`, `>180s`, or `unknown` | Short-form proxy; **YouTube API does not expose an explicit Shorts flag** |

---

## Deterministic Trend Classifications (`src/yt_analytics/trends.py`)

All thresholds are centralized in `TrendThresholds` (`src/yt_analytics/config.py`) and configurable via `YT_TREND_*` environment variables. Classifications are evaluated in priority order:

1. **`breakout`**: `channel_relative_performance >= 3.0`, `baseline_peer_count >= 3`, and `view_count >= 500`.
2. **`insufficient_data`**: `< 2` snapshots, `interval_hours < 1.0`, or missing/negative-corrected velocity.
3. **`accelerating`**: `>= 3` snapshots, `views_gained_latest >= 50`, `recent_velocity_vph >= 10.0`, `velocity_ratio >= 1.50`, and `view_acceleration >= 5.0` VPH/hr.
4. **`emerging`**: `>= 2` snapshots, `views_gained_latest >= 50`, `recent_velocity_vph >= 10.0`, and (`velocity_ratio >= 1.25` OR, with 2 snapshots, `recent_velocity_vph >= 1.25 × avg_views_per_hour`).
5. **`declining`**: `previous_velocity_vph >= 10.0` and `velocity_ratio <= 0.70` (or with 2 snapshots and `age_hours >= 24`, `recent_velocity_vph <= 0.70 × avg_views_per_hour`).
6. **`sustained`**: `observation_span_hours >= 12.0`, `recent_velocity_vph >= 50.0`, and `views_gained_latest >= 50`.
7. **`stable`**: Sufficient observations, but below volume or directional thresholds.

---

## Niche & Topic Trends Limitations

- Category and discovery-topic rollups reflect **only the locally tracked SQLite sample**, never the entirety of YouTube.
- Newly discovered video counts (`newly_discovered_24h`, `newly_discovered_7d`) are reported separately from observed velocity (`median_recent_vph`, `median_velocity_ratio`) so changes in the tracked sample are not mistaken for niche growth.
- Niches with fewer than `YT_TREND_MIN_NICHE_SAMPLE` (default 3) videos having 2+ snapshots are flagged with `sample_size_warning = true`.
