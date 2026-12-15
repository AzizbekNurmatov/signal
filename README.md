# Signal — YouTube Research & Trend Analytics (V2)

Signal is a local-first YouTube content research and trend analytics tool. It pairs the **V1 Python/SQLite ingestion and analytical foundation** (`yt_analytics`) with a **V2 FastAPI backend** (`signal_api`) and a **React + TypeScript + Vite research dashboard** (`frontend`).

Everything runs locally with SQLite. Normal dashboard browsing reads strictly from your local database without consuming YouTube Data API quota.

## Quick Start (Local)

Use Python **3.11+** and Node.js **20+**. Run commands from the `yt-foundation/` directory (the folder containing `pyproject.toml`).

### 1. Python environment & backend install

```bash
python -m venv .venv
```

Activate on **Windows PowerShell**:

```powershell
.venv\Scripts\Activate.ps1
```

Activate on **macOS / Linux**:

```bash
source .venv/bin/activate
```

Install the package with dev dependencies:

```bash
python -m pip install -e ".[dev,notebook]"
```

### 2. Frontend dependencies

```bash
cd frontend
npm install
cd ..
```

### 3. Populate data (Demo or Real YouTube API)

**Option A — Synthetic Demo (no API key required):**

```bash
yt demo
yt --db data/demo.sqlite analyze
```

**Option B — Real YouTube Data API v3:**

1. Enable **YouTube Data API v3** in [Google Cloud Console](https://console.cloud.google.com/) and create an API key restricted to YouTube Data API v3.
2. Copy `.env.example` to `.env` and set `YOUTUBE_API_KEY=your_key_here`. Keep `.env` private (excluded from Git).
3. Run discovery to collect videos, channels, and channel baselines:

```bash
yt init
yt discover --query "space exploration" --days 30 --pages 1 --baseline-size 10
yt analyze
```

### 4. Run the Signal V2 Dashboard

Start the FastAPI backend (Terminal 1):

```bash
signal-api
# Or target the synthetic demo database:
signal-api --db data/demo.sqlite
```

Start the Vite frontend (Terminal 2):

```bash
cd frontend
npm run dev
```

Open **http://localhost:5173** in your browser. Vite proxies `/api/*` requests to `http://127.0.0.1:8000`.

---

## What Is Included in V2

### V2.1 — Backend & Data Foundation (`src/signal_api/`)
- Lightweight **FastAPI** backend serving your existing SQLite database (`data/youtube.sqlite` by default, or `YT_DATABASE_PATH` / `--db`).
- Reuses `yt_analytics.analytics.load_metrics()` and `yt_analytics.ingest.refresh()` directly — no duplicated metric formulas.
- Additive SQLite tables (`watchlist_videos`, `watchlist_channels`, `collection_runs`) alongside all V1 tables (`videos`, `channels`, `video_snapshots`, `channel_snapshots`, `discoveries`, `baseline_members`).
- REST endpoints for overview KPIs, filter metadata, paginated/filterable videos (All / Trending / Breakout), video detail with historical snapshots & baseline peers, channels list & detail, persistent watchlist CRUD, filtered CSV exports, and asynchronous manual refresh.

### V2.2 — Signal Research Dashboard (`frontend/`)
- **Overview**: KPI summary cards, category distribution chart, format split (`<=180s` short-form proxy vs `>180s` long-form), and top breakout/velocity previews.
- **Trending**: Velocity explorer that automatically prioritizes **Observed Interval VPH** (`interval_views_per_hour`) when multiple snapshots exist and clearly labels **Lifetime Avg VPH** (`avg_views_per_hour`) otherwise.
- **Breakout**: Outlier explorer ranked by `channel_relative_performance` against >=3 same-channel, same-duration-bucket recent upload peers.
- **Channels & Channel Detail**: Creator comparison table, channel snapshot history chart, and tracked videos breakdown.
- **Video Detail**: Full metadata, direct YouTube link, all V1 metrics with explicit null/insufficient-data handling, observed snapshot history chart, and channel baseline peers table.
- Full search, scope toggle (Discovered vs All incl. Baselines), format filter, category filter, date ranges, sorting, and pagination.

### V2.3 — Research Tools & Enhancements
- **Persistent Watchlist**: Star videos and channels with optional research notes stored in SQLite.
- **CSV Export**: Export filtered video, channel, or watchlist datasets directly from the dashboard.
- **Manual Refresh**: Trigger the V1 `refresh` pipeline from the top bar, monitor live run status, and automatically update dashboard views upon completion.
- **Snapshot History Charts**: Plot actual observed view/channel trajectories when 2+ snapshots exist, without fabricating history when only 1 snapshot is present.

---

## V1 CLI Reference (Preserved)

All V1 CLI workflows remain intact:

```bash
# Broad category discovery (Science & Technology)
yt discover --category 28 --order viewCount --days 14

# Region mostPopular chart
yt discover --region US

# Refresh tracked videos/channels later to accumulate interval observations
yt refresh
yt analyze --sort interval_views_per_hour

# Export via CLI
yt analyze --sort channel_relative_performance --csv exports/videos.csv

# Prune observations/metadata older than 30 days
yt prune
```

Metric definitions and caveats are documented in [docs/METRICS.md](docs/METRICS.md).

## Project Layout

```text
src/
  yt_analytics/       V1 ingestion, SQLite schema, Pandas analytics, CLI
    api.py
    db.py
    ingest.py
    analytics.py
    demo.py
    cli.py
  signal_api/         V2 FastAPI backend
    config.py
    service.py
    app.py
frontend/             V2 React + TypeScript + Vite dashboard
  src/
    api.ts
    types.ts
    components/
    pages/
    utils/
notebooks/01_explore.ipynb
docs/METRICS.md
tests/
  test_pipeline.py    V1 ingestion & analytics tests
  test_api.py         V2 FastAPI & watchlist/export/refresh tests
```

## Testing & Linting

```bash
# Python linting & unit/API tests
ruff check .
pytest -q

# Frontend TypeScript check & production build
cd frontend
npm run build
```

## Privacy, Quotas & Retention

- `.env`, `data/`, `exports/`, `*.sqlite`, and `frontend/node_modules/` are excluded from Git. Never commit API keys or live API exports.
- Public API data older than 30 days is pruned on database startup/refresh in accordance with the V1 retention policy (`yt prune`).
- Before using derived metrics with live API data, review Google's [derived-metrics policy](https://developers.google.com/youtube/terms/derived-metrics-policy) and [YouTube Developer Policies](https://developers.google.com/youtube/terms/developer-policies).
