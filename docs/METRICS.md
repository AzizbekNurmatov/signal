# Metric definitions

All calculated values are **local exploratory metrics**, not official YouTube analytics.
Raw API counts remain in separate columns. API Data-derived analytics are subject to Google's
[derived-metrics amendment](https://developers.google.com/youtube/terms/derived-metrics-policy).

| Column | Definition | Caveat |
| --- | --- | --- |
| `age_hours` | Snapshot time minus publication time in hours | Uses observation time, not today's clock |
| `avg_views_per_hour` | Observed total views / age_hours | Lifetime average, not current velocity; null for age under one hour or ongoing/upcoming live streams |
| `interval_views_per_hour` | Difference in views / hours between latest two observations | Requires two observations; negative corrections and nonpositive intervals give null |
| `views_to_subscriber_ratio` | Views / currently collected channel subscribers | Subscriber count is rounded by YouTube; not count at publication time; zero/hidden/missing denominator gives null |
| `engagement_pct` | 100 × (likes + comments) / views | Activity per view, not unique people; missing likes/comments or zero views gives null |
| `baseline_median_avg_vph` | Median lifetime average VPH of recent-upload peers | Minimum three valid peers; excludes focal video, live/upcoming streams, and different duration buckets |
| `channel_relative_performance` | Focal lifetime average VPH / baseline median | A rough channel-relative signal, not a prediction or age-matched statistical model |
| `duration_bucket` | `<=180s`, `>180s`, or unknown | Convenience for comparisons; **does not classify Shorts** |

For example, 3.0 channel-relative performance means three times the median lifetime average
VPH of the available channel peers. Older videos naturally have different viewing trajectories,
so even dividing by age does not eliminate age bias. Genre, thumbnail, audience, upload cadence
and distribution all affect the result. Use it to investigate, not as a quality score.

Discovery fetches up to `--baseline-size` recent uploads per channel (default 10, maximum 50).
The latest successfully sampled membership replaces that channel's previous sample. Private/deleted
uploads may be omitted. At least three valid same-bucket peers are needed; the target itself never
counts as a peer. This baseline is not computed solely from keyword-search winners.

The table contains supplemental baseline uploads as well as discovery hits. CLI rankings show only
discovery hits by default; `--include-baseline` includes all stored videos. Search origins are in
`discoveries`; multiple queries can point to one video without duplication.

Schema: latest metadata in `videos` / `channels`; repeated observations in `video_snapshots` /
`channel_snapshots`; origins in `discoveries`; current channel sample in `baseline_members`.
SQLite uses ID primary keys and UTC ISO timestamps. Counts unavailable from the API stay SQL NULL.

Current Shorts views and long-form views have different counting/distribution contexts. V1 cannot
retrieve impressions, CTR, retention, watch time, private dislikes, or earnings for other creators.
Counts are point-in-time observations, and API pagination does not provide exhaustive YouTube coverage.

Before connecting a public UI, add service-level scheduling, authentication if needed, privacy/terms
pages, monitoring, and an explicit review of the current YouTube API requirements. This repo does
not implement a public service, frontend, or an API policy approval process.

