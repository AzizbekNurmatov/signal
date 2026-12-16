# Signal — YouTube Historical Tracking & Trend Intelligence (V3.1)

Signal is a local-first YouTube analytics and trend detection platform built on **Python, SQLite, FastAPI, and React**. V3 evolves Signal from static video discovery into a continuous historical tracking system capable of scheduled snapshot collection, observed velocity/acceleration analytics, deterministic trend classification, niche intelligence, and API quota/compliance management.

Everything runs locally with SQLite — no Redis, Celery, Airflow, PostgreSQL, or Docker required.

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
cd frontend && npm install && cd ..
```

### 2. Start Signal (Recommended: Unified `yt dev`)

**Option A — Isolated Synthetic V3 Demo (no API key required):**

```bash
yt dev --demo
```

This creates (or reuses without overwriting) an isolated synthetic V3 database (`data/demo.sqlite`), starts the FastAPI backend and React frontend in one terminal with `[API]` / `[WEB]` log prefixes, enables synthetic derived analytics only for demo mode, and opens **http://localhost:5173** once ready. Press `Ctrl+C` to stop all processes cleanly.

**Option B — Live YouTube Data API v3:**

1. Copy `.env.example` to `.env` and set `YOUTUBE_API_KEY=your_key_here`.
2. Start backend, frontend, and ingestion scheduler together:

```bash
yt dev
```

Useful `yt dev` flags:
- `yt dev --no-scheduler` — Start only the FastAPI backend and React frontend.
- `yt dev --no-browser` — Start without automatically opening the browser.
- `yt dev --demo` — Start in isolated synthetic demo mode (scheduler disabled).
- `yt --db path/to/custom.sqlite dev` — Target a specific SQLite database across all processes.

### 3. Independent Process Startup (Optional / Preserved)

You can still run each component separately in its own terminal if preferred:

```bash
# Terminal 1: FastAPI backend
signal-api
# Or on the isolated synthetic demo database:
signal-api --db data/demo.sqlite --allow-derived-metrics

# Terminal 2: React frontend
cd frontend && npm run dev

# Terminal 3: Standalone ingestion scheduler (or one-shot for cron / Task Scheduler)
yt schedule
yt schedule --once
```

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
- **Dataset Scope**: Niche and trend metrics reflect only videos tracked in your local SQLite database, not the entirety of YouTube.
- **Testing & Linting**:
  ```bash
  ruff check .
  pytest -q
  cd frontend && npm run build
  ```

See [docs/METRICS.md](docs/METRICS.md) for all formulas, thresholds, and caveats.
