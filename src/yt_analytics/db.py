"""Latest metadata plus timestamped observations; public API data expires after 30 days."""

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import isodate


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def duration_seconds(value):
    return int(isodate.parse_duration(value).total_seconds()) if value else None


def number(stats, key):
    return int(stats[key]) if key in stats else None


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
 fetched_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_videos_channel ON videos(channel_id);
CREATE TABLE IF NOT EXISTS video_snapshots (
 video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
 observed_at TEXT NOT NULL, view_count INTEGER, like_count INTEGER, comment_count INTEGER,
 PRIMARY KEY(video_id, observed_at)
);
CREATE TABLE IF NOT EXISTS channel_snapshots (
 channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
 observed_at TEXT NOT NULL, subscriber_count INTEGER, view_count INTEGER, video_count INTEGER,
 PRIMARY KEY(channel_id, observed_at)
);
CREATE TABLE IF NOT EXISTS discoveries (
 video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
 source TEXT NOT NULL, first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL,
 PRIMARY KEY(video_id, source)
);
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
 api_calls_json TEXT
);
"""


def connect(path, *, prune_expired=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    if prune_expired:
        prune(conn)
    return conn


def prune(conn, now=None):
    cutoff = ((now or datetime.now(timezone.utc)) - timedelta(days=30)).isoformat()
    with conn:
        for table in ("video_snapshots", "channel_snapshots"):
            conn.execute(f"DELETE FROM {table} WHERE observed_at < ?", (cutoff,))
        conn.execute("DELETE FROM discoveries WHERE last_seen_at < ?", (cutoff,))
        conn.execute("DELETE FROM baseline_members WHERE sampled_at < ?", (cutoff,))
        conn.execute("DELETE FROM videos WHERE fetched_at < ?", (cutoff,))
        conn.execute("DELETE FROM channels WHERE fetched_at < ?", (cutoff,))


def save(
    conn, videos, channels, observed_at=None, discovery_ids=(), source="manual", baseline=None
):
    stamp = observed_at or utcnow()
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
            conn.execute(
                "INSERT OR REPLACE INTO channel_snapshots VALUES(?,?,?,?,?)",
                (item["id"], stamp, subs, number(stats, "viewCount"), number(stats, "videoCount")),
            )
        for item in videos:
            s, stats = item["snippet"], item.get("statistics", {})
            thumbs = s.get("thumbnails", {})
            thumb = next(
                (thumbs[k]["url"] for k in ("maxres", "high", "medium", "default") if k in thumbs),
                None,
            )
            conn.execute(
                """INSERT INTO videos VALUES(?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(id) DO UPDATE SET channel_id=excluded.channel_id, title=excluded.title,
              description=excluded.description, published_at=excluded.published_at,
              category_id=excluded.category_id, duration_seconds=excluded.duration_seconds,
              thumbnail_url=excluded.thumbnail_url, live_status=excluded.live_status,
              fetched_at=excluded.fetched_at""",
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
                ),
            )
            conn.execute(
                "INSERT OR REPLACE INTO video_snapshots VALUES(?,?,?,?,?)",
                (
                    item["id"],
                    stamp,
                    number(stats, "viewCount"),
                    number(stats, "likeCount"),
                    number(stats, "commentCount"),
                ),
            )
        saved = {item["id"] for item in videos}
        for vid in set(discovery_ids) & saved:
            conn.execute(
                """INSERT INTO discoveries VALUES(?,?,?,?)
              ON CONFLICT(video_id,source) DO UPDATE SET last_seen_at=excluded.last_seen_at""",
                (vid, source, stamp, stamp),
            )
        for channel_id, ids in (baseline or {}).items():
            conn.execute("DELETE FROM baseline_members WHERE channel_id=?", (channel_id,))
            for vid in set(ids) & saved:
                conn.execute("INSERT INTO baseline_members VALUES(?,?,?)", (channel_id, vid, stamp))
