"""Ingestion pipeline: separate new video discovery from prioritized snapshot refresh."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from .api import APIError, QuotaExceededError
from .db import save


def discover(
    client,
    conn: sqlite3.Connection,
    *,
    query: str | None = None,
    category: str | None = None,
    region: str = "US",
    pages: int = 1,
    order: str = "relevance",
    days: int = 30,
    baseline_size: int = 10,
) -> tuple[int, int, list[str]]:
    """Discover new videos via keyword/category search or regional mostPopular chart."""
    if query or category:
        params = dict(
            part="snippet",
            type="video",
            maxResults=50,
            regionCode=region,
            order=order,
            publishedAfter=(datetime.now(timezone.utc) - timedelta(days=days))
            .isoformat()
            .replace("+00:00", "Z"),
        )
        if query:
            params["q"] = query
        if category:
            params["videoCategoryId"] = category
        hits = list(client.pages("search", pages=pages, **params))
        ids = [x["id"]["videoId"] for x in hits]
    else:
        hits = list(
            client.pages(
                "videos",
                pages=pages,
                part="snippet,statistics,contentDetails",
                chart="mostPopular",
                regionCode=region,
                maxResults=50,
            )
        )
        ids = [x["id"] for x in hits]
    videos = client.videos(ids) if query or category else hits
    channels = client.channels([x["snippet"]["channelId"] for x in videos])
    baseline: dict[str, list[str]] = {}
    warnings: list[str] = []
    quota_exhausted = False
    for channel in channels:
        playlist = channel.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
        if not baseline_size or not playlist:
            continue
        try:
            baseline[channel["id"]] = client.recent_uploads(playlist, baseline_size)
        except QuotaExceededError as exc:
            warnings.append(f"Stopped baseline sampling due to quota limit: {exc}")
            quota_exhausted = True
            break
        except APIError as exc:
            warnings.append(f"Baseline unavailable for {channel['id']}: {exc}")
    extra_ids = {vid for ids_ in baseline.values() for vid in ids_} - set(ids)
    if extra_ids and not quota_exhausted:
        try:
            videos.extend(client.videos(sorted(extra_ids)))
        except QuotaExceededError as exc:
            warnings.append(f"Skipped baseline video details due to quota limit: {exc}")
    source = f"search:{query or '*'}:category={category or '*'}:region={region}"
    if not (query or category):
        source = f"mostPopular:region={region}"
    save(conn, videos, channels, discovery_ids=ids, source=source, baseline=baseline)
    return len(set(ids)), len({x["id"] for x in videos}), warnings


def prioritized_video_ids(
    conn: sqlite3.Connection,
    *,
    limit: int | None = None,
    now: datetime | None = None,
) -> list[str]:
    """Order tracked videos by refresh priority:
    1. Watchlisted videos or videos belonging to watchlisted channels.
    2. Recently published videos (<= 72h, then <= 7 days).
    3. Actively performing videos (higher latest view count).
    4. Stalest observations first.
    """
    ref_now = now or datetime.now(timezone.utc)
    recent_72h = (ref_now - timedelta(hours=72)).isoformat()
    recent_7d = (ref_now - timedelta(days=7)).isoformat()
    rows = conn.execute(
        """
        SELECT
            v.id,
            CASE
                WHEN wv.video_id IS NOT NULL OR wc.channel_id IS NOT NULL THEN 0
                WHEN v.published_at >= ? THEN 1
                WHEN v.published_at >= ? THEN 2
                ELSE 3
            END AS priority_tier,
            COALESCE(latest.view_count, 0) AS latest_views,
            COALESCE(latest.observed_at, '') AS last_observed_at
        FROM videos v
        LEFT JOIN watchlist_videos wv ON wv.video_id = v.id
        LEFT JOIN watchlist_channels wc ON wc.channel_id = v.channel_id
        LEFT JOIN (
            SELECT s.video_id, s.view_count, s.observed_at
            FROM video_snapshots s
            WHERE s.observed_at = (
                SELECT MAX(t.observed_at) FROM video_snapshots t WHERE t.video_id = s.video_id
            )
        ) latest ON latest.video_id = v.id
        ORDER BY priority_tier ASC, latest_views DESC, last_observed_at ASC
        """,
        (recent_72h, recent_7d),
    ).fetchall()
    ids = [r["id"] for r in rows]
    if limit is not None and limit > 0:
        return ids[:limit]
    return ids


def refresh_detailed(
    client,
    conn: sqlite3.Connection,
    *,
    max_videos: int | None = None,
    prioritize: bool = True,
) -> dict[str, Any]:
    """Refresh tracked videos and channels in 50-ID batches with prioritization and quota grace."""
    all_ids = (
        prioritized_video_ids(conn)
        if prioritize
        else [r[0] for r in conn.execute("SELECT id FROM videos")]
    )
    target_ids = all_ids[:max_videos] if (max_videos is not None and max_videos > 0) else all_ids
    full_video_scope = len(target_ids) == len(all_ids)

    videos: list[dict[str, Any]] = []
    warnings: list[str] = []
    truncated_by_quota = False

    # Fetch videos in 50-ID batches; stop gracefully if quota budget is exhausted mid-run.
    for start in range(0, len(target_ids), 50):
        batch = target_ids[start : start + 50]
        try:
            videos.extend(client.videos(batch))
        except QuotaExceededError as exc:
            truncated_by_quota = True
            warnings.append(
                f"Stopped video refresh after {len(videos)}/{len(target_ids)} videos: {exc}"
            )
            break

    # Prioritize channels of refreshed videos + watchlisted channels.
    if full_video_scope and not truncated_by_quota:
        channel_ids = [r[0] for r in conn.execute("SELECT id FROM channels")]
    else:
        wl_ch = [r[0] for r in conn.execute("SELECT channel_id FROM watchlist_channels")]
        refreshed_ch = [v["snippet"]["channelId"] for v in videos]
        channel_ids = list(dict.fromkeys(wl_ch + refreshed_ch))

    channels: list[dict[str, Any]] = []
    channel_truncated = False
    for start in range(0, len(channel_ids), 50):
        batch = channel_ids[start : start + 50]
        try:
            channels.extend(client.channels(batch))
        except QuotaExceededError as exc:
            channel_truncated = True
            truncated_by_quota = True
            warnings.append(
                f"Stopped channel refresh after {len(channels)}/{len(channel_ids)} channels: {exc}"
            )
            break

    save_stats = save(conn, videos, channels) if (videos or channels) else {
        "videos_saved": 0,
        "channels_saved": 0,
        "video_snapshots_added": 0,
        "channel_snapshots_added": 0,
    }

    # Missing/private/deleted videos are removed ONLY after a complete, un-truncated full fetch.
    if full_video_scope and not truncated_by_quota:
        available = {v["id"] for v in videos}
        available_channels = {c["id"] for c in channels}
        with conn:
            conn.executemany(
                "DELETE FROM videos WHERE id=?", [(x,) for x in set(all_ids) - available]
            )
            if not channel_truncated:
                old = {r[0] for r in conn.execute("SELECT id FROM channels")}
                conn.executemany(
                    "DELETE FROM channels WHERE id=?", [(x,) for x in old - available_channels]
                )

    return {
        "videos_updated": len(videos),
        "channels_updated": len(channels),
        "snapshots_added": (
            save_stats["video_snapshots_added"] + save_stats["channel_snapshots_added"]
        ),
        "video_snapshots_added": save_stats["video_snapshots_added"],
        "channel_snapshots_added": save_stats["channel_snapshots_added"],
        "total_candidates": len(all_ids),
        "truncated_by_quota": truncated_by_quota,
        "warnings": warnings,
    }


def refresh(client, conn: sqlite3.Connection) -> int:
    """Backward-compatible V1/V2 refresh entry point returning number of refreshed videos."""
    result = refresh_detailed(client, conn, prioritize=True)
    return int(result["videos_updated"])
