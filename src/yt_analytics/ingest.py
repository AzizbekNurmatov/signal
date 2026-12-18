"""Ingestion pipeline: separate new video discovery from prioritized snapshot refresh."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from .api import APIError, QuotaExceededError
from .db import assert_db_mode, save
from .language_filter import filter_english_videos


def discover_detailed(
    client,
    conn: sqlite3.Connection,
    *,
    query: str | None = None,
    category: str | None = None,
    region: str = "US",
    pages: int = 1,
    max_results: int = 50,
    order: str = "relevance",
    days: int = 30,
    baseline_size: int = 10,
    english_only: bool = False,
    allow_unverified_screening: bool = False,
    group_id: str | None = None,
    method: str | None = None,
    source_override: str | None = None,
) -> dict[str, Any]:
    """Discover new videos via keyword/category search or regional mostPopular chart.

    Supports English-only metadata filtering, deduplication before metadata fetches,
    structured discovery provenance, and graceful quota exhaustion handling.
    """
    assert_db_mode(conn, "live")
    eff_max = max(1, min(50, int(max_results)))
    use_popular_chart = (method == "popular_chart") or (not query and not category)

    if not use_popular_chart:
        params: dict[str, Any] = dict(
            part="snippet",
            type="video",
            maxResults=eff_max,
            regionCode=region,
            order=order,
            publishedAfter=(datetime.now(timezone.utc) - timedelta(days=days))
            .isoformat()
            .replace("+00:00", "Z"),
        )
        if english_only:
            params["relevanceLanguage"] = "en"
        if query:
            params["q"] = query
        if category:
            params["videoCategoryId"] = category
        hits = list(client.pages("search", pages=pages, **params))
        ids = list(dict.fromkeys(x["id"]["videoId"] for x in hits if x.get("id", {}).get("videoId")))
        raw_videos = client.videos(ids) if ids else []
        eff_method = method or f"search_{order}"
    else:
        chart_params: dict[str, Any] = dict(
            part="snippet,statistics,contentDetails",
            chart="mostPopular",
            regionCode=region,
            maxResults=eff_max,
        )
        if category:
            chart_params["videoCategoryId"] = category
        hits = list(client.pages("videos", pages=pages, **chart_params))
        ids = list(dict.fromkeys(x["id"] for x in hits if x.get("id")))
        raw_videos = hits
        eff_method = "popular_chart"

    lang_stats: dict[str, Any] = {
        "evaluated": len(raw_videos),
        "accepted": len(raw_videos),
        "rejected": 0,
        "unverified": 0,
        "screened_pass": 0,
    }
    if english_only:
        videos, full_lang = filter_english_videos(
            raw_videos, allow_unverified_screening=allow_unverified_screening
        )
        lang_stats = {
            "evaluated": full_lang["evaluated"],
            "accepted": full_lang["accepted"],
            "rejected": full_lang["rejected"],
            "unverified": full_lang["unverified"],
            "screened_pass": full_lang["screened_pass"],
        }
        accepted_ids = {v["id"] for v in videos}
        ids = [vid for vid in ids if vid in accepted_ids]
    else:
        videos = list(raw_videos)

    # Deduplicate channel IDs before fetching channel metadata
    channel_ids = list(
        dict.fromkeys(
            x["snippet"]["channelId"] for x in videos if x.get("snippet", {}).get("channelId")
        )
    )
    channels = client.channels(channel_ids) if channel_ids else []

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

    already_fetched = {v["id"] for v in videos}
    extra_ids = sorted({vid for ids_ in baseline.values() for vid in ids_} - already_fetched)
    if extra_ids and not quota_exhausted:
        try:
            extra_videos = client.videos(extra_ids)
            if english_only:
                extra_videos, extra_lang = filter_english_videos(
                    extra_videos, allow_unverified_screening=allow_unverified_screening
                )
                lang_stats["evaluated"] += extra_lang["evaluated"]
                lang_stats["accepted"] += extra_lang["accepted"]
                lang_stats["rejected"] += extra_lang["rejected"]
                lang_stats["unverified"] += extra_lang["unverified"]
                lang_stats["screened_pass"] += extra_lang["screened_pass"]
            videos.extend(extra_videos)
        except QuotaExceededError as exc:
            warnings.append(f"Skipped baseline video details due to quota limit: {exc}")

    if source_override:
        source = source_override
    elif use_popular_chart:
        source = (
            f"mostPopular:category={category}:region={region}"
            if category
            else f"mostPopular:region={region}"
        )
    else:
        source = f"search:{query or '*'}:category={category or '*'}:region={region}"

    provenance = {
        "group_id": group_id,
        "query": query,
        "category_id": category,
        "method": eff_method,
        "region_code": region,
    }
    save_stats = (
        save(
            conn,
            videos,
            channels,
            discovery_ids=ids,
            source=source,
            baseline=baseline,
            provenance=provenance,
        )
        if (videos or channels)
        else {
            "videos_saved": 0,
            "new_videos_inserted": 0,
            "channels_saved": 0,
            "video_snapshots_added": 0,
            "channel_snapshots_added": 0,
        }
    )

    return {
        "discovered_unique": len(set(ids)),
        "videos_saved": len({x["id"] for x in videos}),
        "new_videos_inserted": save_stats["new_videos_inserted"],
        "channels_saved": save_stats["channels_saved"],
        "snapshots_added": (
            save_stats["video_snapshots_added"] + save_stats["channel_snapshots_added"]
        ),
        "video_snapshots_added": save_stats["video_snapshots_added"],
        "channel_snapshots_added": save_stats["channel_snapshots_added"],
        "language_stats": lang_stats,
        "source": source,
        "warnings": warnings,
        "quota_exhausted": quota_exhausted,
    }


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
    english_only: bool = False,
    allow_unverified_screening: bool = False,
) -> tuple[int, int, list[str]]:
    """Backward-compatible discovery entry point returning (found, saved, warnings)."""
    res = discover_detailed(
        client,
        conn,
        query=query,
        category=category,
        region=region,
        pages=pages,
        order=order,
        days=days,
        baseline_size=baseline_size,
        english_only=english_only,
        allow_unverified_screening=allow_unverified_screening,
    )
    return res["discovered_unique"], res["videos_saved"], res["warnings"]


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
    assert_db_mode(conn, "live")
    all_ids = (
        prioritized_video_ids(conn)
        if prioritize
        else [r[0] for r in conn.execute("SELECT id FROM videos")]
    )
    target_ids = all_ids[:max_videos] if (max_videos is not None and max_videos > 0) else all_ids
    full_video_scope = len(target_ids) == len(all_ids)

    videos: list[dict[str, Any]] = []
    unavailable_video_ids: set[str] = set()
    warnings: list[str] = []
    truncated_by_quota = False

    # Fetch videos in 50-ID batches; stop gracefully if quota budget is exhausted mid-run.
    for start in range(0, len(target_ids), 50):
        batch = target_ids[start : start + 50]
        try:
            returned = client.videos(batch)
            videos.extend(returned)
            returned_ids = {v["id"] for v in returned}
            # Any ID requested in a successful batch but omitted by YouTube is deleted/private.
            unavailable_video_ids.update(set(batch) - returned_ids)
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
    unavailable_channel_ids: set[str] = set()
    channel_truncated = False
    for start in range(0, len(channel_ids), 50):
        batch = channel_ids[start : start + 50]
        try:
            returned = client.channels(batch)
            channels.extend(returned)
            returned_ids = {c["id"] for c in returned}
            unavailable_channel_ids.update(set(batch) - returned_ids)
        except QuotaExceededError as exc:
            channel_truncated = True
            truncated_by_quota = True
            warnings.append(
                f"Stopped channel refresh after {len(channels)}/{len(channel_ids)} channels: {exc}"
            )
            break

    save_stats = (
        save(conn, videos, channels)
        if (videos or channels)
        else {
            "videos_saved": 0,
            "new_videos_inserted": 0,
            "channels_saved": 0,
            "video_snapshots_added": 0,
            "channel_snapshots_added": 0,
        }
    )

    # Missing/private/deleted videos are removed ONLY after a complete, un-truncated full fetch.
    removed_videos = 0
    removed_channels = 0
    if full_video_scope and not truncated_by_quota:
        available = {v["id"] for v in videos}
        available_channels = {c["id"] for c in channels}
        missing_vids = set(all_ids) - available
        with conn:
            if missing_vids:
                cur = conn.executemany(
                    "DELETE FROM videos WHERE id=?", [(x,) for x in missing_vids]
                )
                removed_videos = cur.rowcount if cur.rowcount >= 0 else len(missing_vids)
            if not channel_truncated:
                old = {r[0] for r in conn.execute("SELECT id FROM channels")}
                missing_chs = old - available_channels
                if missing_chs:
                    cur = conn.executemany(
                        "DELETE FROM channels WHERE id=?", [(x,) for x in missing_chs]
                    )
                    removed_channels = cur.rowcount if cur.rowcount >= 0 else len(missing_chs)

    return {
        "videos_updated": len(videos),
        "channels_updated": len(channels),
        "snapshots_added": (
            save_stats["video_snapshots_added"] + save_stats["channel_snapshots_added"]
        ),
        "video_snapshots_added": save_stats["video_snapshots_added"],
        "channel_snapshots_added": save_stats["channel_snapshots_added"],
        "removed_unavailable_videos": removed_videos,
        "removed_unavailable_channels": removed_channels,
        "total_candidates": len(all_ids),
        "truncated_by_quota": truncated_by_quota,
        "warnings": warnings,
    }


def refresh(client, conn: sqlite3.Connection) -> int:
    """Backward-compatible V1/V2 refresh entry point returning number of refreshed videos."""
    result = refresh_detailed(client, conn, prioritize=True)
    return int(result["videos_updated"])
