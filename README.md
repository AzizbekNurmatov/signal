# Signal — YouTube Data Collection, Trend Tracking & Market Intelligence (V4.1)

Signal is a local-first YouTube data collection, historical snapshot tracking, and research platform built on **Python, SQLite, FastAPI, and React**. **V4.1** transitions Signal into a reliable live YouTube Data API v3 collection environment with curated English-language content discovery, strict live/demo database isolation, quota-aware scheduling, operational health monitoring, and live data readiness indicators.

Everything runs locally with SQLite — no vector databases, external embedding APIs, paid LLMs, Redis, Celery, or Docker required.

---

## Quick Start (Local)

Use Python **3.11+** and Node.js **20+**. Run commands from `yt-foundation/`.

### 1. Python & Frontend Setup

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

python -m pip install -e ".[dev,notebook]"
# Optional: install local sentence-transformers for `all-MiniLM-L6-v2` semantic embeddings
# (if omitted, Signal gracefully falls back to deterministic local TF-IDF hash embeddings)
python -m pip install -e ".[semantic]"
cd frontend && npm install && cd ..
```

### 2. Start Signal (Live Mode Default via `yt dev`)

**Option A — Live YouTube Data API v3 (Default):**

1. Copy `.env.example` to `.env` and set `YOUTUBE_API_KEY=your_key_here`.
2. Start backend, frontend, and automated live collection scheduler together:

```bash
yt dev
```

3. Inspect live collection health, freshness, quota estimates, and data readiness at any time:

```bash
yt status
yt status --verify-api   # optional 1-unit live credential check
```

**Option B — Isolated Synthetic Demo Mode (no API key required):**

```bash
yt dev --demo
```

This creates (or reuses without overwriting) an isolated synthetic database (`data/demo.sqlite`), disables live collection, enables synthetic derived analytics only for demo mode, and opens **http://localhost:5173** once ready. Live and demo databases are strictly isolated at both the filename and SQLite metadata levels — synthetic and real data can never enter the same database, and live collection never silently falls back to demo data.

Useful `yt dev` flags:
- `yt dev --no-scheduler` — Start only the FastAPI backend and React frontend.
- `yt dev --no-browser` — Start without automatically opening the browser.
- `yt dev --demo` — Start in isolated synthetic demo mode (scheduler disabled).
- `yt --db path/to/custom.sqlite dev` — Target a specific SQLite database across all processes.

### 3. Continuous Collection & Optional Windows Task Scheduler

You can run the standalone scheduler in its own terminal (only one active scheduler instance is allowed per live database):

```bash
yt schedule              # Continuous loop (refresh 6h, discover 12h, cleanup 24h)
yt schedule --once       # Execute due jobs once and exit
yt collect --mode both   # Manual locked refresh + discovery run
yt status                # Inspect health, readiness, quota, and language filter stats
```

For persistent background collection on Windows without keeping a terminal open:

```powershell
.\scripts\setup_windows_task.ps1            # Register hourly `yt schedule --once` task
.\scripts\setup_windows_task.ps1 -Uninstall # Remove scheduled task
```

### 4. Editing Discovery Groups & Keywords

Discovery entry points are configured in [`discovery_config.json`](discovery_config.json) (override path via `YT_DISCOVERY_CONFIG_PATH`). Nine curated groups are enabled by default (Science & space, Technology & AI, History & geography, Mystery, Educational entertainment, Gaming, Business & finance, Psychology & human behavior, General storytelling). Each group supports editable `keywords`, `enabled`, `category_ids`, `frequency_hours`, `max_results`, `max_pages`, `published_within_days`, `priority`, and `methods` (`recent_search`, `relevance_search`, `popular_chart`). Keywords and methods rotate automatically across cycles while reserving sufficient quota for refreshing already-tracked videos first.

---

## What's New in V4.1

- **Live Mode Default & Strict Isolation (`yt_analytics/db.py`, `yt_analytics/dev.py`)**: Live YouTube collection is the default mode; `db_metadata` + filename guards prevent mixing synthetic demo data and real YouTube data. Startup validates database connectivity and `YOUTUBE_API_KEY` format without ever falling back to demo data.
- **Curated Discovery Config & Keyword Rotation (`yt_analytics/discovery_config.py`, `discovery_config.json`)**: Nine editable discovery groups with priority ordering, recency + popularity methods, persisted rotation state (`discovery_rotation_state`), and structured provenance (`group_id`, `query`, `category_id`, `method`, `region_code`).
- **English-Only Discovery Policy (`yt_analytics/language_filter.py`)**: Uses `relevanceLanguage=en` on search requests, inspects `defaultAudioLanguage` (preferred) and `defaultLanguage`, accepts English variants (`en`, `en-US`, `en-GB`, etc.), rejects non-English videos, keeps missing/conflicting metadata out of the default English-only dataset as `unverified`, and records acceptance/rejection/unverified counts per run.
- **Quota-Aware Scheduling & Resilience (`yt_analytics/quota.py`, `yt_analytics/scheduler.py`, `yt_analytics/api.py`)**: Reserves general quota for tracked-video refresh before new discovery, classifies auth/quota/rate-limit/network errors with exponential backoff for retryable errors, pauses collection until midnight PT reset on quota exhaustion, recovers interrupted runs, and enforces a single active scheduler instance per live database.
- **Conservative Policy Compliance**: Derived metrics, V4 semantic embeddings, clustering, niche scoring, and cross-channel aggregation remain disabled by default on live data (`YT_ALLOW_DERIVED_METRICS=false`) until explicit YouTube API approval is documented, while remaining available in isolated demo mode.
- **Collection Health Panel, Data Readiness & `yt status` (`yt_analytics/health.py`, `CollectionHealthPanel.tsx`)**: Clear operational statuses (`Healthy`, `Collecting`, `Stale`, `Paused`, `Quota Exhausted`, `Failed`, `Not Started`), distinct historical readiness milestones (Day 1, Days 2–3, Days 4–7, Days 7–14), strict analytical window availability (a 7-day window is never marked available without genuine multi-day coverage), and manual Refresh/Discover triggers.

---

## What's New in V4

- **Automatic Content Categorization (`yt_analytics/categorization.py`)**: Independently classifies videos into **broad category** (Science, Technology, History, Gaming, Finance, Education, DIY & Maker, etc.) and **content format** (explainer, documentary, storytelling, tutorial, commentary, compilation, review, interview, news, challenge) without modifying original YouTube metadata. Ambiguous videos remain explicitly `unclassified`.
- **Local Semantic Embeddings & Caching (`yt_analytics/embeddings.py`)**: Uses `all-MiniLM-L6-v2` via `sentence-transformers` by default (with graceful deterministic local TF-IDF hash fallback when unavailable), L2-normalizes vectors, and caches them in SQLite (`video_embeddings`) keyed by `(video_id, model_name, model_version, content_hash)`.
- **Semantic HDBSCAN Clustering & Stable Niche Identity (`yt_analytics/clustering.py`)**: Clusters videos strictly by semantic similarity (never by views or engagement), separates Shorts (`<=180s`) and long-form (`>180s`) by default, leaves noise/weak clusters explicitly `unclassified`, generates descriptive labels/keywords, supports manual renaming, and preserves stable niche IDs across runs via centroid cosine matching.
- **Niche Analytics, Small Creator Opportunity & Content Patterns (`yt_analytics/niche_analytics.py`)**:
  - Robust median-based niche metrics, creator concentration (HHI & top-creator share), and observed interval growth distinct from lifetime VPH.
  - Configurable creator-size segments: Micro (`<1k`), Small (`1k–10k`), Emerging (`10k–100k`), Established (`100k–1M`), Large (`1M+`), and `unknown` (hidden/missing/zero subscribers).
  - Rule-based title pattern analysis (questions, numbered lists, curiosity gaps, comparisons, explanatory, mystery, superlatives, narrative hooks, title length) and duration/format breakdowns with sample sizes and observed lift (treated strictly as correlations, not causes).
- **Transparent Opportunity Scoring (0–100) & Evidence Confidence**:
  - Configurable, versioned (`v4.0`) scoring weights: Demand `25%`, Observed Growth & Momentum `20%`, Small Creator Success `25%`, Breakout Frequency `20%`, Sampled Competitive Accessibility `10%`.
  - Missing components are never zeroed; weights are redistributed proportionally, missing components are disclosed, and the score is marked `provisional`. Insufficiently supported niches remain `unranked`.
  - Separate Evidence Confidence (0–100) reflects sample size, unique creators, metadata completeness, observation history, data freshness, and channel baseline coverage.
- **Niche Radar API & Dashboard (`/niche-radar`, `/niche-radar/:id`)**: New primary **Niche Radar** navigation destination with Opportunity Landscape scatter visualization, sortable/filterable niche table, manual non-blocking analysis trigger, and dedicated Niche Detail view with score/confidence breakdowns, historical trend chart, creator-size distribution, title/duration/format patterns, successful videos & small creators, inline renaming, and related niches.

---

## What's New in V3

- **Scheduled Ingestion & Locking (`yt_analytics/scheduler.py`)**: Independently runnable `yt schedule` loop separating tracked-video refresh (default 6h) from new-video discovery (default 12h). Prioritizes watchlisted videos/channels, recently published uploads, and actively performing videos. Uses SQLite `collection_locks` to prevent overlapping runs across CLI, scheduler, and FastAPI.
- **Additive Historical Schema (`yt_analytics/db.py`)**: Non-destructive migrations extending `collection_runs` (duration, records processed, snapshots added, errors, quota used, trigger source) and adding `api_quota_usage`, `scheduler_state`, `collection_locks`, and time-series indexes. Historical snapshots use `INSERT OR IGNORE` so prior observations are never overwritten.
- **Historical Analytics Engine (`yt_analytics/analytics.py`)**: Computes observed interval velocity (`recent_velocity_vph`), previous interval velocity, velocity ratio, view acceleration (`view_acceleration`), 24h/7d observed view gains and growth %, age-comparable channel baselines, and small-channel breakout flags — strictly from real snapshots without fabricating missing history.
- **Deterministic Trend Detection & Niche Intelligence (`yt_analytics/trends.py`)**: Transparent, configurable classifications (`breakout`, `accelerating`, `emerging`, `sustained`, `declining`, `stable`, `insufficient_data`) plus category and discovery-topic trend rollups with sample-size warnings and sample-composition separation.
- **Quota Accounting & Compliance Gates (`yt_analytics/quota.py`, `yt_analytics/config.py`)**: Separate daily budgets for the general quota pool (default 8,000/day) and the dedicated `search.list` bucket (default 80/day), midnight Pacific Time reset tracking, failed-request accounting, graceful quota exhaustion handling, default 30-day retention cap, and default-off compliance gating (`YT_ALLOW_DERIVED_METRICS=false`, `YT_ALLOW_EXTENDED_RETENTION=false`).
- **New API Endpoints**: `/api/trends`, `/api/trends/breakouts`, `/api/trends/niches`, `/api/videos/{id}/history`, `/api/collection/status`, `/api/collection/cleanup`, `/api/quota`.
- **Frontend V3 Views**: Enhanced **Trends** view with classification tabs & velocity/acceleration columns, **Video Detail** dual historical charts (Cumulative Views + Interval Views Gained & Observed Velocity) with staleness & compliance banners, **Niches** intelligence page, and **Monitor** page for scheduler status, daily quota bars, runs/failures, and retention cleanup.

---

## CLI Reference (`yt`)

```bash
# V4.1 Live Operations
yt status                               # Inspect collection health, readiness, quota, and errors
yt status --json                        # Machine-readable health summary
yt status --verify-api                  # Live 1-unit credential check against YouTube API

# V4 Niche Radar Commands
yt niches analyze                       # Run categorization, embeddings, HDBSCAN clustering & scoring
yt niches analyze --allow-derived-metrics --force-recompute
yt niches list --content-type long_form # List ranked niches
yt niches rename <niche_id> "My Label"  # Manually rename a discovered niche
yt demo --v4                            # Seed isolated synthetic V4 multi-niche demo DB & analyze

# V3 / V3.1 Commands
yt dev                                  # Start backend, frontend, and scheduler together
yt dev --demo                           # Isolated synthetic V3 demo (reuses existing demo DB)
yt dev --no-scheduler --no-browser      # Backend + frontend only, without auto-opening browser
yt collect --mode refresh               # Single locked prioritized refresh
yt collect --mode discover --query ai   # Single locked discovery run
yt collect --mode both                  # Refresh then discover
yt schedule                             # Start continuous independent scheduler
yt schedule --once                      # Execute due jobs once and exit
yt trends --classification emerging     # Inspect trend classifications
yt trends --niches                      # Inspect category & discovery-topic rollups
yt quota                                # Daily quota usage, search bucket, recent runs
yt cleanup                              # Enforce retention policy and prune expired rows

# Preserved V1 Commands
yt init
yt demo [--v3]
yt categories
yt discover --query "space exploration" --days 14
yt refresh
yt analyze --sort recent_velocity_vph
yt prune
```

---

## Compliance, Quotas & Known Limitations

- **Default Compliance Gates**: `YT_ALLOW_DERIVED_METRICS` and `YT_ALLOW_EXTENDED_RETENTION` default to `false`. Standard YouTube Data API data is pruned after at most **30 calendar days** (`YT_RETENTION_DAYS <= 30`). Do not enable derived metrics or extended retention on live YouTube data without reviewing and obtaining approval under Google's [Developer Policies](https://developers.google.com/youtube/terms/developer-policies) and [Derived Metrics Policy](https://developers.google.com/youtube/terms/derived-metrics-policy).
- **Local Exploratory Metrics**: All calculated velocities, accelerations, breakout multiples, and trend labels are local estimates — not official YouTube Analytics.
- **No Shorts Flag**: YouTube Data API v3 does not expose a guaranteed Shorts flag; `<=180s` is used as a duration proxy.
- **Dataset Scope**: Niche Radar and trend metrics reflect only videos tracked in your local SQLite database, not the entirety of YouTube. Low sampled video counts are never equated with low market competition.
- **Correlations, Not Causation**: Rule-based title, duration, and format patterns report local metadata correlations with sample sizes — they do not infer thumbnail, editing, or visual characteristics.
- **Embedding Fallback**: If optional `sentence-transformers` is not installed or the `all-MiniLM-L6-v2` model cannot be loaded locally, Signal automatically falls back to deterministic local hashed TF-IDF embeddings (`local-tfidf-hash-v1`) and surfaces the active backend in run metadata.
- **Testing & Linting**:
  ```bash
  ruff check .
  pytest -q
  cd frontend && npm run build
  ```

See [docs/METRICS.md](docs/METRICS.md) for all formulas, thresholds, and caveats.
