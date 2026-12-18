"""Latest metadata plus immutable timestamped observations and V3 operational tables.

Public API data expires after at most 30 days by default unless extended retention is explicitly
authorized via ComplianceConfig.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import isodate

from .config import ComplianceConfig, load_compliance_config

logger = logging.getLogger(__name__)


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def duration_seconds(value: str | None) -> int | None:
    return int(isodate.parse_duration(value).total_seconds()) if value else None


def number(stats: dict[str, Any], key: str) -> int | None:
    raw = stats.get(key)
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


class DatabaseIsolationError(RuntimeError):
    """Raised when attempting to mix live YouTube data and synthetic demo data in one database."""


SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS channels (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, uploads_playlist TEXT,
 subscriber_count INTEGER, hidden_subscribers INTEGER NOT NULL,
 view_count INTEGER, video_count INTEGER, fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS videos (
 id TEXT PRIMARY KEY, channel_id TEXT NOT NULL, title TEXT NOT NULL,
 description TEXT, published_at TEXT NOT NULL, category_id TEXT,
 duration_seconds INTEGER, thumbnail_url TEXT, live_status TEXT,
 fetched_at TEXT NOT NULL, tags_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_videos_channel ON videos(channel_id);
CREATE INDEX IF NOT EXISTS idx_videos_published ON videos(published_at);
CREATE INDEX IF NOT EXISTS idx_videos_category ON videos(category_id);
CREATE TABLE IF NOT EXISTS video_snapshots (
 video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
 observed_at TEXT NOT NULL, view_count INTEGER, like_count INTEGER, comment_count INTEGER,
 PRIMARY KEY(video_id, observed_at)
);
CREATE INDEX IF NOT EXISTS idx_video_snapshots_video_time
 ON video_snapshots(video_id, observed_at);
CREATE INDEX IF NOT EXISTS idx_video_snapshots_time
 ON video_snapshots(observed_at);
CREATE TABLE IF NOT EXISTS channel_snapshots (
 channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
 observed_at TEXT NOT NULL, subscriber_count INTEGER, view_count INTEGER, video_count INTEGER,
 PRIMARY KEY(channel_id, observed_at)
);
CREATE INDEX IF NOT EXISTS idx_channel_snapshots_channel_time
 ON channel_snapshots(channel_id, observed_at);
CREATE TABLE IF NOT EXISTS discoveries (
 video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
 source TEXT NOT NULL, first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL,
 PRIMARY KEY(video_id, source)
);
CREATE INDEX IF NOT EXISTS idx_discoveries_source ON discoveries(source);
CREATE TABLE IF NOT EXISTS baseline_members (
 channel_id TEXT NOT NULL, video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
 sampled_at TEXT NOT NULL, PRIMARY KEY(channel_id, video_id)
);
CREATE TABLE IF NOT EXISTS watchlist_videos (
 video_id TEXT PRIMARY KEY REFERENCES videos(id) ON DELETE CASCADE,
 added_at TEXT NOT NULL,
 notes TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS watchlist_channels (
 channel_id TEXT PRIMARY KEY REFERENCES channels(id) ON DELETE CASCADE,
 added_at TEXT NOT NULL,
 notes TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS collection_runs (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 run_type TEXT NOT NULL,
 status TEXT NOT NULL,
 started_at TEXT NOT NULL,
 finished_at TEXT,
 videos_updated INTEGER,
 channels_updated INTEGER,
 message TEXT,
 api_calls_json TEXT,
 duration_seconds REAL,
 records_processed INTEGER,
 snapshots_added INTEGER,
 errors_json TEXT,
 estimated_quota_units INTEGER DEFAULT 0,
 search_calls_used INTEGER DEFAULT 0,
 trigger_source TEXT DEFAULT 'manual'
);
CREATE INDEX IF NOT EXISTS idx_collection_runs_started ON collection_runs(started_at);
CREATE TABLE IF NOT EXISTS api_quota_usage (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 occurred_at TEXT NOT NULL,
 quota_date TEXT NOT NULL,
 run_id INTEGER REFERENCES collection_runs(id) ON DELETE SET NULL,
 endpoint TEXT NOT NULL,
 request_count INTEGER NOT NULL DEFAULT 1,
 estimated_units INTEGER NOT NULL DEFAULT 0,
 search_calls INTEGER NOT NULL DEFAULT 0,
 status_code INTEGER,
 success INTEGER NOT NULL DEFAULT 1,
 error_reason TEXT
);
CREATE INDEX IF NOT EXISTS idx_api_quota_date_endpoint
 ON api_quota_usage(quota_date, endpoint);
CREATE INDEX IF NOT EXISTS idx_api_quota_occurred
 ON api_quota_usage(occurred_at);
CREATE TABLE IF NOT EXISTS scheduler_state (
 job_name TEXT PRIMARY KEY,
 last_run_at TEXT,
 last_success_at TEXT,
 next_run_at TEXT,
 last_status TEXT,
 last_error TEXT,
 interval_hours REAL,
 pid INTEGER,
 updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS collection_locks (
 lock_name TEXT PRIMARY KEY,
 owner TEXT NOT NULL,
 acquired_at TEXT NOT NULL,
 expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS video_embeddings (
 video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
 model_name TEXT NOT NULL,
 model_version TEXT NOT NULL,
 content_hash TEXT NOT NULL,
 dimensions INTEGER NOT NULL,
 embedding_blob BLOB NOT NULL,
 created_at TEXT NOT NULL,
 PRIMARY KEY(video_id, model_name)
);
CREATE INDEX IF NOT EXISTS idx_video_embeddings_model ON video_embeddings(model_name);
CREATE TABLE IF NOT EXISTS video_classifications (
 video_id TEXT PRIMARY KEY REFERENCES videos(id) ON DELETE CASCADE,
 broad_category TEXT NOT NULL,
 broad_category_confidence REAL,
 content_format TEXT NOT NULL,
 content_format_confidence REAL,
 format_signals_json TEXT,
 classifier_version TEXT NOT NULL,
 content_hash TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_video_classifications_cat ON video_classifications(broad_category);
CREATE INDEX IF NOT EXISTS idx_video_classifications_fmt ON video_classifications(content_format);
CREATE TABLE IF NOT EXISTS niches (
 id TEXT PRIMARY KEY,
 slug TEXT NOT NULL,
 auto_label TEXT NOT NULL,
 custom_label TEXT,
 description TEXT,
 broad_category TEXT,
 content_type TEXT NOT NULL,
 keywords_json TEXT,
 representative_titles_json TEXT,
 centroid_blob BLOB,
 centroid_model TEXT,
 is_active INTEGER NOT NULL DEFAULT 1,
 first_discovered_at TEXT NOT NULL,
 last_seen_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_niches_active_type ON niches(is_active, content_type);
CREATE INDEX IF NOT EXISTS idx_niches_broad_cat ON niches(broad_category);
CREATE TABLE IF NOT EXISTS niche_analysis_runs (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 status TEXT NOT NULL,
 started_at TEXT NOT NULL,
 finished_at TEXT,
 duration_seconds REAL,
 trigger_source TEXT DEFAULT 'manual',
 embedding_model TEXT,
 embedding_backend TEXT,
 clustering_algorithm TEXT,
 scoring_version TEXT,
 videos_analyzed INTEGER DEFAULT 0,
 embeddings_computed INTEGER DEFAULT 0,
 embeddings_cached INTEGER DEFAULT 0,
 niches_discovered INTEGER DEFAULT 0,
 unclassified_videos INTEGER DEFAULT 0,
 message TEXT,
 warnings_json TEXT,
 config_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_niche_runs_started ON niche_analysis_runs(started_at);
CREATE TABLE IF NOT EXISTS video_niche_assignments (
 video_id TEXT PRIMARY KEY REFERENCES videos(id) ON DELETE CASCADE,
 niche_id TEXT REFERENCES niches(id) ON DELETE SET NULL,
 content_type TEXT NOT NULL,
 assignment_status TEXT NOT NULL,
 similarity_score REAL,
 cluster_probability REAL,
 run_id INTEGER REFERENCES niche_analysis_runs(id) ON DELETE SET NULL,
 assigned_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vna_niche ON video_niche_assignments(niche_id);
CREATE INDEX IF NOT EXISTS idx_vna_status ON video_niche_assignments(assignment_status);
CREATE TABLE IF NOT EXISTS niche_metric_snapshots (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 niche_id TEXT NOT NULL REFERENCES niches(id) ON DELETE CASCADE,
 run_id INTEGER REFERENCES niche_analysis_runs(id) ON DELETE SET NULL,
 observed_at TEXT NOT NULL,
 content_type TEXT NOT NULL,
 sampled_videos INTEGER NOT NULL,
 unique_creators INTEGER NOT NULL,
 median_views REAL,
 total_views INTEGER,
 median_avg_vph REAL,
 median_interval_vph REAL,
 median_growth_pct_24h REAL,
 median_crp REAL,
 median_views_to_subs REAL,
 breakout_count INTEGER NOT NULL DEFAULT 0,
 breakout_frequency REAL,
 recent_uploads_7d INTEGER DEFAULT 0,
 recent_uploads_30d INTEGER DEFAULT 0,
 median_subscribers REAL,
 creator_concentration_hhi REAL,
 top_creator_share REAL,
 short_form_count INTEGER DEFAULT 0,
 long_form_count INTEGER DEFAULT 0,
 small_creator_video_count INTEGER DEFAULT 0,
 small_creator_unique_count INTEGER DEFAULT 0,
 small_creator_breakout_count INTEGER DEFAULT 0,
 small_creator_breakout_rate REAL,
 small_creator_success_rate REAL,
 opportunity_score REAL,
 opportunity_rank_eligible INTEGER NOT NULL DEFAULT 0,
 is_provisional INTEGER NOT NULL DEFAULT 0,
 confidence_score REAL,
 confidence_label TEXT,
 scoring_version TEXT,
 score_breakdown_json TEXT,
 confidence_breakdown_json TEXT,
 creator_segments_json TEXT,
 pattern_analysis_json TEXT,
 format_distribution_json TEXT,
 data_freshness_hours REAL,
 metadata_completeness REAL,
 UNIQUE(niche_id, run_id, content_type)
);
CREATE INDEX IF NOT EXISTS idx_nms_niche_time ON niche_metric_snapshots(niche_id, observed_at);
CREATE INDEX IF NOT EXISTS idx_nms_run ON niche_metric_snapshots(run_id);
CREATE TABLE IF NOT EXISTS db_metadata (
 key TEXT PRIMARY KEY,
 value TEXT,
 updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS discovery_rotation_state (
 group_id TEXT PRIMARY KEY,
 next_keyword_index INTEGER NOT NULL DEFAULT 0,
 next_method_index INTEGER NOT NULL DEFAULT 0,
 last_keyword TEXT,
 last_method TEXT,
 last_run_at TEXT,
 runs_count INTEGER NOT NULL DEFAULT 0
);
"""

_COLLECTION_RUN_ADDITIVE_COLUMNS: dict[str, str] = {
    "duration_seconds": "REAL",
    "records_processed": "INTEGER",
    "snapshots_added": "INTEGER",
    "errors_json": "TEXT",
    "estimated_quota_units": "INTEGER DEFAULT 0",
    "search_calls_used": "INTEGER DEFAULT 0",
    "trigger_source": "TEXT DEFAULT 'manual'",
    "new_videos_discovered": "INTEGER DEFAULT 0",
    "videos_refreshed": "INTEGER DEFAULT 0",
    "language_accepted_count": "INTEGER DEFAULT 0",
    "language_rejected_count": "INTEGER DEFAULT 0",
    "language_unverified_count": "INTEGER DEFAULT 0",
}

_VIDEOS_ADDITIVE_COLUMNS: dict[str, str] = {
    "tags_json": "TEXT",
    "default_audio_language": "TEXT",
    "default_language": "TEXT",
    "language_status": "TEXT",
}

_DISCOVERIES_ADDITIVE_COLUMNS: dict[str, str] = {
    "group_id": "TEXT",
    "query": "TEXT",
    "category_id": "TEXT",
    "method": "TEXT",
    "region_code": "TEXT",
}


def migrate(conn: sqlite3.Connection) -> None:
    """Apply additive, non-destructive V3/V4/V4.1 migrations to an existing SQLite database."""
    conn.executescript(SCHEMA)
    existing_cols = {
        row["name"] for row in conn.execute("PRAGMA table_info(collection_runs)").fetchall()
    }
    existing_video_cols = {
        row["name"] for row in conn.execute("PRAGMA table_info(videos)").fetchall()
    }
    existing_disc_cols = {
        row["name"] for row in conn.execute("PRAGMA table_info(discoveries)").fetchall()
    }
    with conn:
        for col_name, col_def in _COLLECTION_RUN_ADDITIVE_COLUMNS.items():
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE collection_runs ADD COLUMN {col_name} {col_def}")
        for col_name, col_def in _VIDEOS_ADDITIVE_COLUMNS.items():
            if col_name not in existing_video_cols:
                conn.execute(f"ALTER TABLE videos ADD COLUMN {col_name} {col_def}")
        for col_name, col_def in _DISCOVERIES_ADDITIVE_COLUMNS.items():
            if col_name not in existing_disc_cols:
                conn.execute(f"ALTER TABLE discoveries ADD COLUMN {col_name} {col_def}")


def get_db_meta(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM db_metadata WHERE key = ?", (key,)).fetchone()
    return row["value"] if row is not None else default


def set_db_meta(conn: sqlite3.Connection, key: str, value: str | None) -> None:
    with conn:
        conn.execute(
            """
            INSERT INTO db_metadata (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, utcnow()),
        )


def get_db_mode(conn: sqlite3.Connection, db_path: str | Path | None = None) -> str:
    """Return 'demo' or 'live' for this database based on stored metadata and filename."""
    stored = get_db_meta(conn, "operating_mode")
    if stored in ("live", "demo"):
        return stored
    # Infer from synthetic discovery markers if pre-V4.1 database
    syn = conn.execute(
        "SELECT 1 FROM discoveries WHERE source LIKE 'SYNTHETIC%' LIMIT 1"
    ).fetchone()
    if syn is not None:
        return "demo"
    if db_path is not None and "demo" in Path(db_path).stem.lower():
        return "demo"
    return "live"


def assert_db_mode(
    conn: sqlite3.Connection,
    expected_mode: str,
    *,
    db_path: str | Path | None = None,
) -> None:
    """Enforce strict isolation between live and synthetic demo databases."""
    if expected_mode not in ("live", "demo"):
        raise ValueError(f"Unsupported database mode: {expected_mode}")
    stored = get_db_meta(conn, "operating_mode")
    if expected_mode == "live":
        if db_path is not None and "demo" in Path(db_path).stem.lower():
            raise DatabaseIsolationError(
                f"Refusing to run live YouTube collection against a demo database ({db_path})."
            )
        if stored == "demo":
            raise DatabaseIsolationError(
                "Refusing to write live YouTube data into a database marked as synthetic demo."
            )
        syn = conn.execute(
            "SELECT 1 FROM discoveries WHERE source LIKE 'SYNTHETIC%' LIMIT 1"
        ).fetchone()
        if syn is not None:
            raise DatabaseIsolationError(
                "Refusing to write live YouTube data into a database containing synthetic demo records."
            )
        if stored != "live":
            set_db_meta(conn, "operating_mode", "live")
    else:
        if stored == "live":
            raise DatabaseIsolationError(
                "Refusing to write synthetic demo data into a live YouTube database."
            )
        real_run = conn.execute(
            "SELECT 1 FROM collection_runs WHERE run_type IN ('discover', 'refresh') AND status IN ('completed', 'partial') LIMIT 1"
        ).fetchone()
        if real_run is not None:
            raise DatabaseIsolationError(
                "Refusing to write synthetic demo data into a database with live collection history."
            )
        if stored != "demo":
            set_db_meta(conn, "operating_mode", "demo")


def connect(
    path: str | Path,
    *,
    prune_expired: bool = True,
    compliance: ComplianceConfig | None = None,
) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON;")
    migrate(conn)
    if prune_expired:
        prune(conn, compliance=compliance)
    return conn


def prune(
    conn: sqlite3.Connection,
    now: datetime | None = None,
    *,
    retention_days: int | None = None,
    compliance: ComplianceConfig | None = None,
) -> dict[str, int]:
    """Delete stored API data older than the effective compliance retention window."""
    cfg = compliance or load_compliance_config()
    if retention_days is not None:
        effective_days = max(1, int(retention_days))
        if not cfg.allow_extended_retention and effective_days > 30:
            logger.warning(
                "Requested retention_days=%s exceeds standard 30-day limit without "
                "YT_ALLOW_EXTENDED_RETENTION=true; clamping to 30 days.",
                effective_days,
            )
            effective_days = 30
    else:
        effective_days = cfg.effective_retention_days
        if cfg.retention_capped:
            logger.warning(
                "YT_RETENTION_DAYS=%s capped to %s days because YT_ALLOW_EXTENDED_RETENTION is false.",
                cfg.requested_retention_days,
                effective_days,
            )

    ref_now = now or datetime.now(timezone.utc)
    cutoff = (ref_now - timedelta(days=effective_days)).isoformat()
    deleted: dict[str, int] = {}
    with conn:
        for table in ("video_snapshots", "channel_snapshots"):
            cur = conn.execute(f"DELETE FROM {table} WHERE observed_at < ?", (cutoff,))
            deleted[table] = cur.rowcount
        cur = conn.execute("DELETE FROM discoveries WHERE last_seen_at < ?", (cutoff,))
        deleted["discoveries"] = cur.rowcount
        cur = conn.execute("DELETE FROM baseline_members WHERE sampled_at < ?", (cutoff,))
        deleted["baseline_members"] = cur.rowcount
        cur = conn.execute("DELETE FROM videos WHERE fetched_at < ?", (cutoff,))
        deleted["videos"] = cur.rowcount
        cur = conn.execute("DELETE FROM channels WHERE fetched_at < ?", (cutoff,))
        deleted["channels"] = cur.rowcount
        cur = conn.execute("DELETE FROM api_quota_usage WHERE occurred_at < ?", (cutoff,))
        deleted["api_quota_usage"] = cur.rowcount
        cur = conn.execute("DELETE FROM niche_metric_snapshots WHERE observed_at < ?", (cutoff,))
        deleted["niche_metric_snapshots"] = cur.rowcount
    return deleted


def acquire_lock(
    conn: sqlite3.Connection,
    lock_name: str,
    owner: str,
    *,
    ttl_seconds: int = 1800,
    now: datetime | None = None,
) -> bool:
    """Acquire a named SQLite lock if free or expired. Returns True if acquired."""
    ref_now = now or datetime.now(timezone.utc)
    now_iso = ref_now.isoformat()
    expires_iso = (ref_now + timedelta(seconds=ttl_seconds)).isoformat()
    with conn:
        conn.execute(
            "DELETE FROM collection_locks WHERE lock_name = ? AND expires_at <= ?",
            (lock_name, now_iso),
        )
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO collection_locks (lock_name, owner, acquired_at, expires_at)
            VALUES (?, ?, ?, ?)
            """,
            (lock_name, owner, now_iso, expires_iso),
        )
        return cur.rowcount == 1


def release_lock(conn: sqlite3.Connection, lock_name: str, owner: str | None = None) -> None:
    """Release a named SQLite lock (optionally scoped to owner)."""
    with conn:
        if owner is not None:
            conn.execute(
                "DELETE FROM collection_locks WHERE lock_name = ? AND owner = ?",
                (lock_name, owner),
            )
        else:
            conn.execute("DELETE FROM collection_locks WHERE lock_name = ?", (lock_name,))


def get_active_lock(
    conn: sqlite3.Connection, lock_name: str, *, now: datetime | None = None
) -> dict[str, Any] | None:
    now_iso = (now or datetime.now(timezone.utc)).isoformat()
    row = conn.execute(
        """
        SELECT lock_name, owner, acquired_at, expires_at
        FROM collection_locks
        WHERE lock_name = ? AND expires_at > ?
        """,
        (lock_name, now_iso),
    ).fetchone()
    return dict(row) if row else None


def save(
    conn: sqlite3.Connection,
    videos: list[dict[str, Any]],
    channels: list[dict[str, Any]],
    observed_at: str | None = None,
    discovery_ids: Any = (),
    source: str = "manual",
    baseline: dict[str, list[str]] | None = None,
    provenance: dict[str, str | None] | None = None,
) -> dict[str, int]:
    """Persist latest video/channel metadata and immutable historical snapshots transactionally."""
    stamp = observed_at or utcnow()
    video_snaps_added = 0
    channel_snaps_added = 0
    existing_video_ids = {
        str(r[0]) for r in conn.execute("SELECT id FROM videos").fetchall()
    }
    new_videos_inserted = 0
    with conn:
        for item in channels:
            s, stats = item["snippet"], item.get("statistics", {})
            hidden = bool(stats.get("hiddenSubscriberCount", False))
            subs = None if hidden else number(stats, "subscriberCount")
            playlist = item.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
            conn.execute(
                """INSERT INTO channels VALUES(?,?,?,?,?,?,?,?)
              ON CONFLICT(id) DO UPDATE SET title=excluded.title,
              uploads_playlist=excluded.uploads_playlist, subscriber_count=excluded.subscriber_count,
              hidden_subscribers=excluded.hidden_subscribers, view_count=excluded.view_count,
              video_count=excluded.video_count, fetched_at=excluded.fetched_at""",
                (
                    item["id"],
                    s["title"],
                    playlist,
                    subs,
                    int(hidden),
                    number(stats, "viewCount"),
                    number(stats, "videoCount"),
                    stamp,
                ),
            )
            # Historical snapshots are append-only: INSERT OR IGNORE preserves prior observations.
            cur = conn.execute(
                "INSERT OR IGNORE INTO channel_snapshots VALUES(?,?,?,?,?)",
                (item["id"], stamp, subs, number(stats, "viewCount"), number(stats, "videoCount")),
            )
            channel_snaps_added += cur.rowcount
        for item in videos:
            s, stats = item["snippet"], item.get("statistics", {})
            thumbs = s.get("thumbnails", {})
            thumb = next(
                (thumbs[k]["url"] for k in ("maxres", "high", "medium", "default") if k in thumbs),
                None,
            )
            tags = s.get("tags")
            tags_json = json.dumps(tags) if isinstance(tags, list) else None
            default_audio_lang = s.get("defaultAudioLanguage")
            default_lang = s.get("defaultLanguage")
            lang_status = item.get("_language_status")
            if str(item["id"]) not in existing_video_ids:
                new_videos_inserted += 1
                existing_video_ids.add(str(item["id"]))
            conn.execute(
                """INSERT INTO videos (
                  id, channel_id, title, description, published_at, category_id,
                  duration_seconds, thumbnail_url, live_status, fetched_at, tags_json,
                  default_audio_language, default_language, language_status
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(id) DO UPDATE SET channel_id=excluded.channel_id, title=excluded.title,
              description=excluded.description, published_at=excluded.published_at,
              category_id=excluded.category_id, duration_seconds=excluded.duration_seconds,
              thumbnail_url=excluded.thumbnail_url, live_status=excluded.live_status,
              fetched_at=excluded.fetched_at,
              tags_json=COALESCE(excluded.tags_json, videos.tags_json),
              default_audio_language=COALESCE(excluded.default_audio_language, videos.default_audio_language),
              default_language=COALESCE(excluded.default_language, videos.default_language),
              language_status=COALESCE(excluded.language_status, videos.language_status)""",
                (
                    item["id"],
                    s["channelId"],
                    s["title"],
                    s.get("description", ""),
                    s["publishedAt"],
                    s.get("categoryId"),
                    duration_seconds(item.get("contentDetails", {}).get("duration")),
                    thumb,
                    s.get("liveBroadcastContent", "none"),
                    stamp,
                    tags_json,
                    default_audio_lang,
                    default_lang,
                    lang_status,
                ),
            )
            # Historical snapshots are append-only: INSERT OR IGNORE preserves prior observations.
            cur = conn.execute(
                "INSERT OR IGNORE INTO video_snapshots VALUES(?,?,?,?,?)",
                (
                    item["id"],
                    stamp,
                    number(stats, "viewCount"),
                    number(stats, "likeCount"),
                    number(stats, "commentCount"),
                ),
            )
            video_snaps_added += cur.rowcount
        saved = {item["id"] for item in videos}
        prov = provenance or {}
        for vid in set(discovery_ids) & saved:
            conn.execute(
                """INSERT INTO discoveries (
                    video_id, source, first_seen_at, last_seen_at,
                    group_id, query, category_id, method, region_code
                ) VALUES(?,?,?,?,?,?,?,?,?)
              ON CONFLICT(video_id,source) DO UPDATE SET
                last_seen_at=excluded.last_seen_at,
                group_id=COALESCE(excluded.group_id, discoveries.group_id),
                query=COALESCE(excluded.query, discoveries.query),
                category_id=COALESCE(excluded.category_id, discoveries.category_id),
                method=COALESCE(excluded.method, discoveries.method),
                region_code=COALESCE(excluded.region_code, discoveries.region_code)""",
                (
                    vid,
                    source,
                    stamp,
                    stamp,
                    prov.get("group_id"),
                    prov.get("query"),
                    prov.get("category_id"),
                    prov.get("method"),
                    prov.get("region_code"),
                ),
            )
        for channel_id, ids in (baseline or {}).items():
            conn.execute("DELETE FROM baseline_members WHERE channel_id=?", (channel_id,))
            for vid in set(ids) & saved:
                conn.execute("INSERT INTO baseline_members VALUES(?,?,?)", (channel_id, vid, stamp))
    return {
        "videos_saved": len(videos),
        "new_videos_inserted": new_videos_inserted,
        "channels_saved": len(channels),
        "video_snapshots_added": video_snaps_added,
        "channel_snapshots_added": channel_snaps_added,
    }
