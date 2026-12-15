# YT — V1 Data Foundation

A small Python project for collecting public YouTube metadata, keeping it in SQLite,
and exploring performance with Pandas. No frontend or paid AI service required.

## Start in your IDE

Unzip the download and open **this folder** in VS Code, PyCharm, or your preferred IDE.
Use Python **3.11 or newer**. Run commands from the folder containing `pyproject.toml`.

```bash
python -m venv .venv
```

Activate it on **Windows PowerShell**:

```powershell
.venv\Scripts\Activate.ps1
```

On **macOS / Linux**:

```bash
source .venv/bin/activate
```

If your machine uses `python3`, use that in place of `python`. Select `.venv` as your IDE's
Python interpreter. If PowerShell blocks activation, you can run `.venv\Scripts\python.exe`
directly instead of changing your execution policy.

```bash
python -m pip install -e ".[dev,notebook]"
yt demo
yt --db data/demo.sqlite analyze
yt --db data/demo.sqlite analyze --sort channel_relative_performance
yt --db data/demo.sqlite analyze --csv exports/demo.csv
```

The demo contains **24 entirely synthetic videos** with two observations each. It makes no
network calls. It uses a separate database from real data. If `yt` isn't recognized, use
`python -m yt_analytics` in its place.

## Connect real YouTube data

1. Open [Google Cloud Console](https://console.cloud.google.com/). Create/select a project
   (for example, `yt-analytics-dev`).
2. Open **APIs & Services → Library**. Find and enable **YouTube Data API v3**.
3. Open **APIs & Services → Credentials → Create credentials → API key**.
4. Edit the key's API restrictions: allow **YouTube Data API v3** only. For a local Python
   CLI, browser HTTP-referrer restrictions are unsuitable. IP restrictions work if your
   public outbound IP is stable; update them when it changes. Do not embed keys in a frontend.
5. Copy `.env.example` to `.env` in this folder and set `YOUTUBE_API_KEY=your_key_here`.
   Keep `.env` private; it is excluded from Git. No OAuth client, service account, or channel
   login is needed for this V1's public read-only requests.
6. Open **APIs & Services → YouTube Data API v3 → Quotas** to inspect your actual allocation.
7. Before using derived metrics with live API data, follow Google's
   [derived-metrics amendment process](https://developers.google.com/youtube/terms/derived-metrics-policy).
   The documentation currently directs you to Section 5 → Analytics & Reporting of its linked
   form. The demo can be explored without credentials. This code does not submit that form.

Then try:

```bash
yt init
yt categories
yt discover --query "space exploration" --days 30 --pages 1 --baseline-size 10
yt analyze
yt analyze --sort views_to_subscriber_ratio
yt analyze --sort channel_relative_performance
yt analyze --csv exports/videos.csv
```

More collection options:

```bash
# Broad category discovery (Science & Technology); no keyword required
yt discover --category 28 --order viewCount --days 14

# Combine a category with a keyword; discover recently published videos
yt discover --query "robotics" --category 28 --order date --days 7

# Region's API mostPopular chart; not an exhaustive list of trending topics
yt discover --region US

# Refresh counts later to measure change between observations
yt refresh
yt analyze --sort interval_views_per_hour

# Collect up to two pages; disable channel sampling to reduce requests
yt discover --query "engineering" --pages 2 --baseline-size 0

# Alternate database: global --db must come BEFORE the command
yt --db data/research.sqlite discover --query "history"
yt --db data/research.sqlite analyze
```

`--days` and `--order` apply to keyword/category searches, not `mostPopular`.
Search/category results are a sample of YouTube's indexed results, not a platform-wide census.
The current mostPopular implementation is particularly limited in topical coverage; use category
searches to explore beyond the chart. Up to 50 results are requested per page; fewer may be returned.
Region filtering does not guarantee a video's language or its creator's location.

## What is included

- Paginated keyword and category discovery, plus region mostPopular discovery.
- Batched video/channel lookups (up to 50 IDs per request).
- Public title, description, thumbnail URL, publication date, category, duration, live status,
  views, likes, **comment counts**, and channel subscriber/view/video counts.
- ID-based upserts; repeated collections update metadata without duplicate video rows.
- Timestamped video/channel observations for short-window comparisons.
- Supplemental recent-upload samples for channel-relative comparisons, separate from discovered hits.
- Missing/hidden counts remain null instead of being fabricated as zero.
- Connection timeouts, bounded retries for transient errors, and key-safe error messages.
- Pandas validation, terminal rankings, CSV export, a notebook, tests, and GitHub Actions CI.

Actual comment text, transcripts, downloads, CTR, audience retention, watch time, revenue, private
channel analytics, AI video generation, and a web UI are outside V1. Public view counts across
formats are not directly comparable. Duration alone does not identify a YouTube Short.

## Explore the notebook

```bash
jupyter lab
```

Open `notebooks/01_explore.ipynb`. It starts with the demo database. Change `DB_PATH` to
`ROOT / "data" / "youtube.sqlite"` when you're ready for real data. The notebook does not
make API calls. Clear notebook outputs before pushing real data to GitHub.

## Quotas and refreshes

The CLI prints endpoint request attempts for each successful ingestion run. These are diagnostic
counts, **not a quota balance**. Google's documented quotas can change; inspect Cloud Console.
As checked December 14, 2026, Google documents a separate default 100 search calls/day and
10,000 units/day for other endpoints. Pagination and retries consume additional requests.
A discovery run can query many channels: one recent-upload playlist request per returned channel,
plus batched detail requests. Start with one page. No scheduler is configured.

Run `yt refresh` on a schedule of your choice (e.g. once daily while researching). Run it again
hours later, rather than immediately, for meaningful interval rates. Refresh does not discover
new uploads or rebuild the sample: rerun discovery to update channel baseline membership.

This starter deletes API observations and metadata older than 30 days whenever a database is
opened through its connection helper. `yt prune` runs that cleanup explicitly. An unused database
is not cleaned while the app is closed: schedule `yt prune` at least daily if retaining a database.
Successful full refreshes remove unavailable videos/channels. CSV exports, notebook outputs,
copies and backups are not automatically pruned: delete or refresh them within 30 days.
The starter uses this conservative retention window even if your accepted amendment permits more.

## Publish the repository

First run the checks:

```bash
ruff check .
pytest -q
```

Create an **empty repository** on GitHub (skip its initial README / license / gitignore), then:

```bash
git init
git add .
git status
git commit -m "Add V1 YouTube ingestion and analytics foundation"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO.git
git push -u origin main
```

Inspect `git status` before committing: `.env`, databases, exports, and `.venv` should be absent.
If a key ever gets committed, revoke/rotate it in Google Cloud; deleting the file isn't enough.
This download is prepared for GitHub but has not been published to an account. No license is
selected for you; add one before accepting contributions or distributing under an open-source license.

## Project layout

```text
src/yt_analytics/
  api.py          API requests, pagination, batching, transient retries
  db.py           Schema, upserts, observations, retention
  ingest.py       Discovery, recent upload sampling, refresh
  analytics.py    Pandas metrics and validation
  demo.py         Synthetic dataset
  cli.py          Command-line entry point
notebooks/01_explore.ipynb
docs/METRICS.md
tests/
.github/workflows/ci.yml
```

Metric definitions and caveats are in [docs/METRICS.md](docs/METRICS.md).
The API path was tested using simulated responses; a real API smoke test needs your key.

## Troubleshooting

- **Missing key:** place `.env` in the project root and run commands there. Existing shell environment
  variables take precedence over `.env`; clear/update a stale exported key.
- **403 / accessNotConfigured:** enable the API in the same Cloud project that issued the key.
- **Blocked key:** check key API/IP restrictions. A web-referrer key won't work with this CLI.
- **Quota error:** check Cloud Console; do not rotate projects/keys to bypass quota.
- **NaN metrics:** see the definitions; hidden counts, insufficient peers or a single observation
  are expected reasons. `yt refresh` adds a later observation; it doesn't backfill history.
- **No rows:** try a broader query, a longer `--days` window, or no category restriction.

## Official references

Checked December 14, 2026:

- [Getting started / quota](https://developers.google.com/youtube/data/getting-started)
- [Search list](https://developers.google.com/youtube/data/reference/rest/v3/search/list)
- [Video list](https://developers.google.com/youtube/data/reference/rest/v3/videos/list)
- [Channel fields](https://developers.google.com/youtube/data/reference/rest/v3/channels)
- [Developer policies / retention](https://developers.google.com/youtube/terms/developer-policies)
- [Derived metrics amendment](https://developers.google.com/youtube/terms/derived-metrics-policy)

#   y t  
 