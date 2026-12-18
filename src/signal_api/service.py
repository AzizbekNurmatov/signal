"""Data query, aggregation, watchlist, CSV export, and refresh orchestration for Signal V2.

Reuses yt_analytics.analytics.load_metrics and yt_analytics.ingest directly so V1 and V2
share one source of truth for all metrics and ingestion logic.
"""

from __future__ import annotations

import csv
import io
import math
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from yt_analytics.analytics import compute_video_snapshot_series, load_metrics, validate
from yt_analytics.api import YouTubeClient
from yt_analytics.config import (
    load_compliance_config,
    load_scheduler_config,
    load_trend_thresholds,
)
from yt_analytics.db import connect, get_db_mode, utcnow
from yt_analytics.health import get_collection_health
from yt_analytics.quota import get_quota_pause_state, get_quota_report
from yt_analytics.scheduler import get_scheduler_status, run_collection
from yt_analytics.trends import compute_niche_trends

from .config import category_name, get_api_key

VIDEO_SORT_COLUMNS = {
    "avg_views_per_hour",
    "interval_views_per_hour",
    "recent_velocity_vph",
    "previous_velocity_vph",
    "velocity_ratio",
    "view_acceleration",
    "views_gained_latest",
    "views_gained_24h",
    "views_gained_7d",
    "growth_pct_latest",
    "growth_pct_24h",
    "growth_pct_7d",
    "channel_relative_performance",
    "age_adjusted_crp",
    "views_to_subscriber_ratio",
    "engagement_pct",
    "view_count",
    "like_count",
    "comment_count",
    "published_at",
    "duration_seconds",
    "age_hours",
    "snapshot_count",
}

CHANNEL_SORT_COLUMNS = {
    "subscriber_count",
    "view_count",
    "video_count",
    "tracked_videos",
    "discovered_videos",
    "median_avg_vph",
    "max_channel_relative_performance",
    "title",
}


def _clean_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return round(value, 4)
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat()
    if pd.isna(value):
        return None
    if hasattr(value, "item"):
        return _clean_value(value.item())
    return value


def _clean_int(value: Any) -> int | None:
    cleaned = _clean_value(value)
    if cleaned is None:
        return None
    return int(cleaned)


def _format_video_row(
    row: dict[str, Any],
    snapshot_counts: dict[str, int],
    watchlist_map: dict[str, dict[str, Any]],
    sources_map: dict[str, list[str]],
) -> dict[str, Any]:
    vid = str(row["id"])
    wl = watchlist_map.get(vid)
    cat_id = _clean_value(row.get("category_id"))
    cat_id_str = str(cat_id) if cat_id is not None else None
    return {
        "id": vid,
        "channel_id": str(row["channel_id"]),
        "channel_title": _clean_value(row.get("channel_title")) or "Unknown channel",
        "title": str(row["title"]),
        "description": _clean_value(row.get("description")) or "",
        "published_at": str(row["published_at"]),
        "observed_at": str(row["observed_at"]),
        "category_id": cat_id_str,
        "category_name": category_name(cat_id_str),
        "duration_seconds": _clean_int(row.get("duration_seconds")),
        "duration_bucket": str(row.get("duration_bucket") or "unknown"),
        "thumbnail_url": _clean_value(row.get("thumbnail_url")),
        "live_status": str(row.get("live_status") or "none"),
        "url": str(row.get("url") or f"https://www.youtube.com/watch?v={vid}"),
        "discovered": bool(row.get("discovered")),
        "discovery_sources": sources_map.get(vid, []),
        "view_count": _clean_int(row.get("view_count")),
        "like_count": _clean_int(row.get("like_count")),
        "comment_count": _clean_int(row.get("comment_count")),
        "subscriber_count": _clean_int(row.get("subscriber_count")),
        "age_hours": _clean_value(row.get("age_hours")),
        "avg_views_per_hour": _clean_value(row.get("avg_views_per_hour")),
        "interval_hours": _clean_value(row.get("interval_hours")),
        "interval_views_per_hour": _clean_value(row.get("interval_views_per_hour")),
        "views_to_subscriber_ratio": _clean_value(row.get("views_to_subscriber_ratio")),
        "engagement_pct": _clean_value(row.get("engagement_pct")),
        "baseline_peer_count": _clean_int(row.get("baseline_peer_count")) or 0,
        "baseline_median_avg_vph": _clean_value(row.get("baseline_median_avg_vph")),
        "channel_relative_performance": _clean_value(row.get("channel_relative_performance")),
        "age_adjusted_peer_count": _clean_int(row.get("age_adjusted_peer_count")) or 0,
        "age_adjusted_crp": _clean_value(row.get("age_adjusted_crp")),
        "is_small_channel_breakout": bool(row.get("is_small_channel_breakout")),
        "first_observed_at": _clean_value(row.get("first_observed_at")),
        "observation_span_hours": _clean_value(row.get("observation_span_hours")),
        "recent_velocity_vph": _clean_value(row.get("recent_velocity_vph")),
        "previous_velocity_vph": _clean_value(row.get("previous_velocity_vph")),
        "velocity_ratio": _clean_value(row.get("velocity_ratio")),
        "view_acceleration": _clean_value(row.get("view_acceleration")),
        "views_gained_latest": _clean_int(row.get("views_gained_latest")),
        "views_gained_24h": _clean_int(row.get("views_gained_24h")),
        "views_gained_7d": _clean_int(row.get("views_gained_7d")),
        "growth_pct_latest": _clean_value(row.get("growth_pct_latest")),
        "growth_pct_24h": _clean_value(row.get("growth_pct_24h")),
        "growth_pct_7d": _clean_value(row.get("growth_pct_7d")),
        "trend_classification": str(row.get("trend_classification") or "insufficient_data"),
        "trend_reason": str(row.get("trend_reason") or ""),
        "snapshot_count": snapshot_counts.get(vid, 1),
        "watchlisted": wl is not None,
        "watchlist_notes": wl["notes"] if wl else None,
        "watchlist_added_at": wl["added_at"] if wl else None,
    }


def _aux_maps(
    conn: sqlite3.Connection,
) -> tuple[dict[str, int], dict[str, dict[str, Any]], dict[str, list[str]]]:
    snap_counts = {
        r["video_id"]: int(r["cnt"])
        for r in conn.execute(
            "SELECT video_id, COUNT(*) AS cnt FROM video_snapshots GROUP BY video_id"
        )
    }
    wl_videos = {
        r["video_id"]: {"added_at": r["added_at"], "notes": r["notes"] or ""}
        for r in conn.execute("SELECT video_id, added_at, notes FROM watchlist_videos")
    }
    sources: dict[str, list[str]] = {}
    for r in conn.execute("SELECT video_id, source FROM discoveries ORDER BY last_seen_at DESC"):
        sources.setdefault(r["video_id"], []).append(r["source"])
    return snap_counts, wl_videos, sources


def _filter_videos_df(
    df: pd.DataFrame,
    *,
    wl_video_ids: set[str],
    scope: str = "discovered",
    view: str = "all",
    q: str | None = None,
    category_id: str | None = None,
    duration_bucket: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    days: int | None = None,
    channel_id: str | None = None,
    watchlisted: bool | None = None,
    min_crp: float | None = None,
    trend_classification: str | None = None,
    small_channels_only: bool = False,
) -> pd.DataFrame:
    if df.empty:
        return df

    filtered = df.copy()
    if scope == "discovered":
        filtered = filtered[filtered["discovered"] == 1]

    if view == "breakout":
        filtered = filtered[filtered["channel_relative_performance"].notna()]
        if min_crp is not None:
            filtered = filtered[filtered["channel_relative_performance"] >= min_crp]

    if trend_classification and trend_classification != "all":
        filtered = filtered[filtered["trend_classification"] == trend_classification]

    if small_channels_only:
        filtered = filtered[filtered["is_small_channel_breakout"].fillna(False)]

    if q and q.strip():
        needle = q.strip().lower()
        mask = (
            filtered["title"].fillna("").str.lower().str.contains(needle, regex=False)
            | filtered["channel_title"].fillna("").str.lower().str.contains(needle, regex=False)
            | filtered["description"].fillna("").str.lower().str.contains(needle, regex=False)
            | filtered["id"].fillna("").str.lower().str.contains(needle, regex=False)
        )
        filtered = filtered[mask]

    if category_id and category_id != "all":
        filtered = filtered[filtered["category_id"].astype(str) == str(category_id)]

    if duration_bucket and duration_bucket != "all":
        filtered = filtered[filtered["duration_bucket"] == duration_bucket]

    if channel_id:
        filtered = filtered[filtered["channel_id"] == channel_id]

    if watchlisted is True:
        filtered = filtered[filtered["id"].isin(wl_video_ids)]
    elif watchlisted is False:
        filtered = filtered[~filtered["id"].isin(wl_video_ids)]

    pub_dt = pd.to_datetime(filtered["published_at"], utc=True, errors="coerce")
    if days is not None and days > 0:
        cutoff = pd.Timestamp(datetime.now(timezone.utc) - timedelta(days=days))
        filtered = filtered[pub_dt >= cutoff]
        pub_dt = pub_dt.loc[filtered.index]
    if date_from:
        start_dt = pd.to_datetime(date_from, utc=True, errors="coerce")
        if pd.notna(start_dt):
            filtered = filtered[pub_dt >= start_dt]
            pub_dt = pub_dt.loc[filtered.index]
    if date_to:
        end_dt = pd.to_datetime(date_to, utc=True, errors="coerce")
        if pd.notna(end_dt):
            # If user passed a bare YYYY-MM-DD date, include the entire day.
            if len(date_to.strip()) == 10:
                end_dt = end_dt + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
            filtered = filtered[pub_dt <= end_dt]

    return filtered


def query_videos(
    conn: sqlite3.Connection,
    *,
    scope: str = "discovered",
    view: str = "all",
    q: str | None = None,
    category_id: str | None = None,
    duration_bucket: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    days: int | None = None,
    channel_id: str | None = None,
    watchlisted: bool | None = None,
    min_crp: float | None = None,
    trend_classification: str | None = None,
    small_channels_only: bool = False,
    sort_by: str | None = None,
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 25,
    allow_derived_metrics: bool | None = None,
) -> dict[str, Any]:
    df = load_metrics(conn, allow_derived_metrics=allow_derived_metrics)
    snap_counts, wl_videos, sources_map = _aux_maps(conn)
    filtered = _filter_videos_df(
        df,
        wl_video_ids=set(wl_videos.keys()),
        scope=scope,
        view=view,
        q=q,
        category_id=category_id,
        duration_bucket=duration_bucket,
        date_from=date_from,
        date_to=date_to,
        days=days,
        channel_id=channel_id,
        watchlisted=watchlisted,
        min_crp=min_crp,
        trend_classification=trend_classification,
        small_channels_only=small_channels_only,
    )

    interval_available_count = (
        int(filtered["interval_views_per_hour"].notna().sum()) if not filtered.empty else 0
    )

    effective_sort = sort_by
    if not effective_sort or effective_sort not in VIDEO_SORT_COLUMNS:
        if view == "breakout":
            effective_sort = "channel_relative_performance"
        elif view == "trending":
            effective_sort = (
                "interval_views_per_hour" if interval_available_count > 0 else "avg_views_per_hour"
            )
        else:
            effective_sort = "avg_views_per_hour"

    ascending = sort_dir.lower() == "asc"
    if not filtered.empty:
        if effective_sort == "published_at":
            sort_key = pd.to_datetime(filtered["published_at"], utc=True, errors="coerce")
            filtered = filtered.assign(_sort_key=sort_key).sort_values(
                "_sort_key", ascending=ascending, na_position="last"
            ).drop(columns="_sort_key")
        else:
            filtered = filtered.sort_values(
                effective_sort, ascending=ascending, na_position="last"
            )

    total = len(filtered)
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    safe_page = max(1, min(page, total_pages))
    start = (safe_page - 1) * page_size
    page_df = filtered.iloc[start : start + page_size]

    items = [
        _format_video_row(rec, snap_counts, wl_videos, sources_map)
        for rec in page_df.to_dict(orient="records")
    ]

    return {
        "items": items,
        "total": total,
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
        "effective_sort": effective_sort,
        "sort_dir": "asc" if ascending else "desc",
        "interval_available_count": interval_available_count,
    }


def _compliance_payload(allow_derived_metrics: bool | None = None) -> dict[str, Any]:
    cfg = load_compliance_config()
    payload = cfg.to_dict()
    if allow_derived_metrics is not None:
        payload["allow_derived_metrics"] = allow_derived_metrics
    return payload


def _freshness_info(observed_at: str | None) -> dict[str, Any]:
    stale_hours = load_scheduler_config().stale_data_hours
    if not observed_at:
        return {
            "hours_since_last_observation": None,
            "stale_threshold_hours": stale_hours,
            "is_stale": True,
        }
    try:
        obs_dt = pd.to_datetime(observed_at, utc=True).to_pydatetime()
        hrs = round((datetime.now(timezone.utc) - obs_dt).total_seconds() / 3600.0, 2)
        return {
            "hours_since_last_observation": hrs,
            "stale_threshold_hours": stale_hours,
            "is_stale": hrs > stale_hours,
        }
    except ValueError:
        return {
            "hours_since_last_observation": None,
            "stale_threshold_hours": stale_hours,
            "is_stale": False,
        }


def get_video_detail(
    conn: sqlite3.Connection,
    video_id: str,
    *,
    allow_derived_metrics: bool | None = None,
) -> dict[str, Any] | None:
    df = load_metrics(conn, allow_derived_metrics=allow_derived_metrics)
    if df.empty:
        return None
    match = df[df["id"] == video_id]
    if match.empty:
        return None

    derived_allowed = (
        allow_derived_metrics
        if allow_derived_metrics is not None
        else load_compliance_config().allow_derived_metrics
    )
    snap_counts, wl_videos, sources_map = _aux_maps(conn)
    video_data = _format_video_row(
        match.iloc[0].to_dict(), snap_counts, wl_videos, sources_map
    )

    # Historical snapshots with interval deltas (strictly observed, never fabricated).
    snap_rows = conn.execute(
        """
        SELECT observed_at, view_count, like_count, comment_count
        FROM video_snapshots
        WHERE video_id = ?
        ORDER BY observed_at ASC
        """,
        (video_id,),
    ).fetchall()
    snapshots = compute_video_snapshot_series(snap_rows, allow_derived_metrics=derived_allowed)

    # Channel summary
    ch_row = conn.execute(
        "SELECT * FROM channels WHERE id = ?", (video_data["channel_id"],)
    ).fetchone()
    ch_wl = conn.execute(
        "SELECT added_at, notes FROM watchlist_channels WHERE channel_id = ?",
        (video_data["channel_id"],),
    ).fetchone()
    channel_summary = None
    if ch_row:
        channel_summary = {
            "id": ch_row["id"],
            "title": ch_row["title"],
            "subscriber_count": ch_row["subscriber_count"],
            "hidden_subscribers": bool(ch_row["hidden_subscribers"]),
            "view_count": ch_row["view_count"],
            "video_count": ch_row["video_count"],
            "fetched_at": ch_row["fetched_at"],
            "url": f"https://www.youtube.com/channel/{ch_row['id']}",
            "watchlisted": ch_wl is not None,
        }

    # Same-channel, same-bucket baseline peers used for channel_relative_performance.
    member_ids = {
        r["video_id"]
        for r in conn.execute(
            "SELECT video_id FROM baseline_members WHERE channel_id = ?",
            (video_data["channel_id"],),
        )
    }
    peers_df = df[
        (df["channel_id"] == video_data["channel_id"])
        & (df["id"] != video_id)
        & (df["id"].isin(member_ids))
        & (df["duration_bucket"] == video_data["duration_bucket"])
        & (df["live_status"] == "none")
        & (df["avg_views_per_hour"].notna())
    ].sort_values("avg_views_per_hour", ascending=False)

    peers = [
        _format_video_row(rec, snap_counts, wl_videos, sources_map)
        for rec in peers_df.to_dict(orient="records")
    ]

    return {
        "video": video_data,
        "channel": channel_summary,
        "snapshots": snapshots,
        "baseline_peers": peers,
        "freshness": _freshness_info(video_data.get("observed_at")),
        "compliance": _compliance_payload(allow_derived_metrics),
    }


def get_video_history(
    conn: sqlite3.Connection,
    video_id: str,
    *,
    allow_derived_metrics: bool | None = None,
) -> dict[str, Any] | None:
    detail = get_video_detail(conn, video_id, allow_derived_metrics=allow_derived_metrics)
    if detail is None:
        return None
    video = detail["video"]
    snapshots = detail["snapshots"]
    return {
        "video_id": video_id,
        "title": video["title"],
        "channel_id": video["channel_id"],
        "channel_title": video["channel_title"],
        "published_at": video["published_at"],
        "first_observed_at": snapshots[0]["observed_at"] if snapshots else None,
        "latest_observed_at": snapshots[-1]["observed_at"] if snapshots else None,
        "snapshot_count": len(snapshots),
        "observation_span_hours": video["observation_span_hours"],
        "trend_classification": video["trend_classification"],
        "trend_reason": video["trend_reason"],
        "recent_velocity_vph": video["recent_velocity_vph"],
        "previous_velocity_vph": video["previous_velocity_vph"],
        "velocity_ratio": video["velocity_ratio"],
        "view_acceleration": video["view_acceleration"],
        "views_gained_24h": video["views_gained_24h"],
        "views_gained_7d": video["views_gained_7d"],
        "growth_pct_24h": video["growth_pct_24h"],
        "growth_pct_7d": video["growth_pct_7d"],
        "freshness": detail["freshness"],
        "snapshots": snapshots,
        "compliance": detail["compliance"],
    }


def query_trends(
    conn: sqlite3.Connection,
    *,
    classification: str = "all",
    scope: str = "discovered",
    q: str | None = None,
    category_id: str | None = None,
    duration_bucket: str | None = None,
    days: int | None = None,
    sort_by: str | None = None,
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 25,
    allow_derived_metrics: bool | None = None,
) -> dict[str, Any]:
    df = load_metrics(conn, allow_derived_metrics=allow_derived_metrics)
    snap_counts, wl_videos, sources_map = _aux_maps(conn)

    scoped = _filter_videos_df(
        df,
        wl_video_ids=set(wl_videos.keys()),
        scope=scope,
        q=q,
        category_id=category_id,
        duration_bucket=duration_bucket,
        days=days,
    )
    classification_counts = (
        {str(k): int(v) for k, v in scoped["trend_classification"].value_counts().to_dict().items()}
        if not scoped.empty
        else {}
    )

    if classification and classification != "all":
        filtered = scoped[scoped["trend_classification"] == classification]
    else:
        filtered = scoped

    effective_sort = sort_by
    if not effective_sort or effective_sort not in VIDEO_SORT_COLUMNS:
        if classification == "breakout":
            effective_sort = "channel_relative_performance"
        elif classification == "accelerating":
            effective_sort = "view_acceleration"
        elif classification == "declining":
            effective_sort = "velocity_ratio"
        else:
            has_recent = (
                int(filtered["recent_velocity_vph"].notna().sum()) if not filtered.empty else 0
            )
            effective_sort = "recent_velocity_vph" if has_recent > 0 else "avg_views_per_hour"

    ascending = sort_dir.lower() == "asc"
    if not filtered.empty:
        filtered = filtered.sort_values(effective_sort, ascending=ascending, na_position="last")

    total = len(filtered)
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    safe_page = max(1, min(page, total_pages))
    start = (safe_page - 1) * page_size
    page_df = filtered.iloc[start : start + page_size]

    items = [
        _format_video_row(rec, snap_counts, wl_videos, sources_map)
        for rec in page_df.to_dict(orient="records")
    ]
    return {
        "items": items,
        "total": total,
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
        "effective_sort": effective_sort,
        "sort_dir": "asc" if ascending else "desc",
        "classification": classification,
        "classification_counts": classification_counts,
        "thresholds": load_trend_thresholds().to_dict(),
        "compliance": _compliance_payload(allow_derived_metrics),
    }


def query_breakouts(
    conn: sqlite3.Connection,
    *,
    scope: str = "discovered",
    small_channels_only: bool = False,
    min_crp: float | None = None,
    category_id: str | None = None,
    duration_bucket: str | None = None,
    q: str | None = None,
    days: int | None = None,
    sort_by: str = "channel_relative_performance",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 25,
    allow_derived_metrics: bool | None = None,
) -> dict[str, Any]:
    res = query_videos(
        conn,
        scope=scope,
        view="breakout",
        q=q,
        category_id=category_id,
        duration_bucket=duration_bucket,
        days=days,
        min_crp=min_crp,
        small_channels_only=small_channels_only,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
        allow_derived_metrics=allow_derived_metrics,
    )
    res["small_channels_only"] = small_channels_only
    res["thresholds"] = load_trend_thresholds().to_dict()
    res["compliance"] = _compliance_payload(allow_derived_metrics)
    return res


def get_niche_trends(
    conn: sqlite3.Connection,
    *,
    allow_derived_metrics: bool | None = None,
) -> dict[str, Any]:
    derived_allowed = (
        allow_derived_metrics
        if allow_derived_metrics is not None
        else load_compliance_config().allow_derived_metrics
    )
    df = load_metrics(conn, allow_derived_metrics=derived_allowed)
    result = compute_niche_trends(
        conn,
        df,
        category_resolver=category_name,
        allow_derived_metrics=derived_allowed,
    )
    result["compliance"] = _compliance_payload(derived_allowed)
    return result


def get_quota_status(conn: sqlite3.Connection) -> dict[str, Any]:
    return get_quota_report(conn)


def _build_channels_list(
    conn: sqlite3.Connection, *, allow_derived_metrics: bool | None = None
) -> list[dict[str, Any]]:
    ch_rows = conn.execute("SELECT * FROM channels").fetchall()
    if not ch_rows:
        return []

    df = load_metrics(conn, allow_derived_metrics=allow_derived_metrics)
    wl_channels = {
        r["channel_id"]: {"added_at": r["added_at"], "notes": r["notes"] or ""}
        for r in conn.execute("SELECT channel_id, added_at, notes FROM watchlist_channels")
    }
    ch_snap_counts = {
        r["channel_id"]: int(r["cnt"])
        for r in conn.execute(
            "SELECT channel_id, COUNT(*) AS cnt FROM channel_snapshots GROUP BY channel_id"
        )
    }

    by_channel: dict[str, pd.DataFrame] = {}
    if not df.empty:
        for cid, group in df.groupby("channel_id"):
            by_channel[str(cid)] = group

    items: list[dict[str, Any]] = []
    for row in ch_rows:
        cid = row["id"]
        group = by_channel.get(cid)
        tracked_videos = int(len(group)) if group is not None else 0
        discovered_videos = int((group["discovered"] == 1).sum()) if group is not None else 0
        short_form_videos = (
            int((group["duration_bucket"] == "<=180s").sum()) if group is not None else 0
        )
        long_form_videos = (
            int((group["duration_bucket"] == ">180s").sum()) if group is not None else 0
        )

        median_avg_vph = None
        max_crp = None
        top_video = None
        if group is not None and not group.empty:
            valid_vph = group["avg_views_per_hour"].dropna()
            if not valid_vph.empty:
                median_avg_vph = _clean_value(float(valid_vph.median()))
            valid_crp = group["channel_relative_performance"].dropna()
            if not valid_crp.empty:
                max_crp = _clean_value(float(valid_crp.max()))
            top_row = group.sort_values(
                ["channel_relative_performance", "avg_views_per_hour", "view_count"],
                ascending=[False, False, False],
                na_position="last",
            ).iloc[0]
            top_video = {
                "id": str(top_row["id"]),
                "title": str(top_row["title"]),
                "view_count": _clean_int(top_row.get("view_count")),
                "channel_relative_performance": _clean_value(
                    top_row.get("channel_relative_performance")
                ),
            }

        wl = wl_channels.get(cid)
        items.append(
            {
                "id": cid,
                "title": row["title"],
                "subscriber_count": row["subscriber_count"],
                "hidden_subscribers": bool(row["hidden_subscribers"]),
                "view_count": row["view_count"],
                "video_count": row["video_count"],
                "fetched_at": row["fetched_at"],
                "url": f"https://www.youtube.com/channel/{cid}",
                "tracked_videos": tracked_videos,
                "discovered_videos": discovered_videos,
                "short_form_videos": short_form_videos,
                "long_form_videos": long_form_videos,
                "median_avg_vph": median_avg_vph,
                "max_channel_relative_performance": max_crp,
                "top_video": top_video,
                "snapshot_count": ch_snap_counts.get(cid, 1),
                "watchlisted": wl is not None,
                "watchlist_notes": wl["notes"] if wl else None,
                "watchlist_added_at": wl["added_at"] if wl else None,
            }
        )
    return items


def query_channels(
    conn: sqlite3.Connection,
    *,
    q: str | None = None,
    watchlisted: bool | None = None,
    sort_by: str = "subscriber_count",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 25,
    allow_derived_metrics: bool | None = None,
) -> dict[str, Any]:
    items = _build_channels_list(conn, allow_derived_metrics=allow_derived_metrics)

    if q and q.strip():
        needle = q.strip().lower()
        items = [
            ch
            for ch in items
            if needle in ch["title"].lower() or needle in ch["id"].lower()
        ]

    if watchlisted is True:
        items = [ch for ch in items if ch["watchlisted"]]
    elif watchlisted is False:
        items = [ch for ch in items if not ch["watchlisted"]]

    effective_sort = sort_by if sort_by in CHANNEL_SORT_COLUMNS else "subscriber_count"
    reverse = sort_dir.lower() != "asc"

    def _sort_key(ch: dict[str, Any]) -> tuple[bool, Any]:
        val = ch.get(effective_sort)
        if val is None:
            return (True, "" if effective_sort == "title" else 0)
        if isinstance(val, str):
            return (False, val.lower())
        return (False, -val if reverse else val)

    if effective_sort == "title":
        items.sort(key=lambda ch: ch["title"].lower(), reverse=reverse)
    else:
        # Put None values last regardless of asc/desc.
        items.sort(key=_sort_key)

    total = len(items)
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    safe_page = max(1, min(page, total_pages))
    start = (safe_page - 1) * page_size

    return {
        "items": items[start : start + page_size],
        "total": total,
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
        "effective_sort": effective_sort,
        "sort_dir": "asc" if not reverse else "desc",
    }


def get_channel_detail(
    conn: sqlite3.Connection,
    channel_id: str,
    *,
    allow_derived_metrics: bool | None = None,
) -> dict[str, Any] | None:
    channels = _build_channels_list(conn, allow_derived_metrics=allow_derived_metrics)
    channel = next((c for c in channels if c["id"] == channel_id), None)
    if channel is None:
        return None

    snap_rows = conn.execute(
        """
        SELECT observed_at, subscriber_count, view_count, video_count
        FROM channel_snapshots
        WHERE channel_id = ?
        ORDER BY observed_at ASC
        """,
        (channel_id,),
    ).fetchall()
    snapshots = [
        {
            "observed_at": r["observed_at"],
            "subscriber_count": r["subscriber_count"],
            "view_count": r["view_count"],
            "video_count": r["video_count"],
        }
        for r in snap_rows
    ]

    videos_result = query_videos(
        conn,
        scope="all",
        channel_id=channel_id,
        sort_by="avg_views_per_hour",
        sort_dir="desc",
        page=1,
        page_size=100,
        allow_derived_metrics=allow_derived_metrics,
    )

    return {
        "channel": channel,
        "snapshots": snapshots,
        "videos": videos_result["items"],
    }


def get_overview(
    conn: sqlite3.Connection,
    db_path: Path,
    *,
    allow_derived_metrics: bool | None = None,
) -> dict[str, Any]:
    df = load_metrics(conn, allow_derived_metrics=allow_derived_metrics)
    validation = validate(df)
    snap_counts, wl_videos, sources_map = _aux_maps(conn)
    compliance = _compliance_payload(allow_derived_metrics)
    collection_health = get_collection_health(conn, db_path=db_path)

    total_channels = int(conn.execute("SELECT COUNT(*) FROM channels").fetchone()[0])
    total_snapshots = int(conn.execute("SELECT COUNT(*) FROM video_snapshots").fetchone()[0])
    wl_channel_count = int(conn.execute("SELECT COUNT(*) FROM watchlist_channels").fetchone()[0])
    obs_bounds = conn.execute(
        "SELECT MIN(observed_at) AS first_obs, MAX(observed_at) AS last_obs FROM video_snapshots"
    ).fetchone()

    if df.empty:
        return {
            "database": db_path.name,
            "kpis": {
                "total_videos": 0,
                "discovered_videos": 0,
                "total_channels": total_channels,
                "total_snapshots": total_snapshots,
                "videos_with_interval_growth": 0,
                "videos_with_breakout_baseline": 0,
                "median_discovered_vph": None,
                "total_discovered_views": 0,
                "watchlist_videos": len(wl_videos),
                "watchlist_channels": wl_channel_count,
            },
            "observation_window": {
                "first_observed_at": None,
                "last_observed_at": None,
            },
            "format_breakdown": [],
            "category_breakdown": [],
            "top_trending": [],
            "top_breakout": [],
            "trend_counts": {},
            "validation": validation,
            "compliance": compliance,
            "operating_mode": collection_health["operating_mode"],
            "collection_health": collection_health,
            "readiness": collection_health["readiness"],
        }

    discovered_df = df[df["discovered"] == 1]
    base_df = discovered_df if not discovered_df.empty else df

    median_vph = base_df["avg_views_per_hour"].dropna()
    median_vph_val = _clean_value(float(median_vph.median())) if not median_vph.empty else None
    total_disc_views = int(base_df["view_count"].fillna(0).sum())

    # Format breakdown across all tracked and discovered
    format_breakdown = []
    for bucket, label in (
        ("<=180s", "Short-form (<=180s)"),
        (">180s", "Long-form (>180s)"),
        ("unknown", "Unknown duration"),
    ):
        all_cnt = int((df["duration_bucket"] == bucket).sum())
        disc_cnt = int((discovered_df["duration_bucket"] == bucket).sum())
        if all_cnt > 0:
            format_breakdown.append(
                {
                    "bucket": bucket,
                    "label": label,
                    "all_count": all_cnt,
                    "discovered_count": disc_cnt,
                }
            )

    # Category breakdown
    category_breakdown = []
    for cat_id, group in df.groupby("category_id", dropna=False):
        cid = None if pd.isna(cat_id) else str(cat_id)
        disc_in_cat = int((group["discovered"] == 1).sum())
        vph_series = group["avg_views_per_hour"].dropna()
        category_breakdown.append(
            {
                "category_id": cid,
                "category_name": category_name(cid),
                "video_count": int(len(group)),
                "discovered_count": disc_in_cat,
                "median_avg_vph": _clean_value(float(vph_series.median()))
                if not vph_series.empty
                else None,
            }
        )
    category_breakdown.sort(key=lambda x: (-x["discovered_count"], -x["video_count"]))

    # Top trending (prefer observed interval VPH if available, else lifetime avg VPH)
    has_interval = int(base_df["interval_views_per_hour"].notna().sum()) > 0
    trending_sort = "interval_views_per_hour" if has_interval else "avg_views_per_hour"
    top_trending_df = base_df.sort_values(trending_sort, ascending=False, na_position="last").head(
        6
    )
    top_trending = [
        _format_video_row(rec, snap_counts, wl_videos, sources_map)
        for rec in top_trending_df.to_dict(orient="records")
    ]

    # Top breakout (channel_relative_performance)
    top_breakout_df = (
        base_df[base_df["channel_relative_performance"].notna()]
        .sort_values("channel_relative_performance", ascending=False)
        .head(6)
    )
    top_breakout = [
        _format_video_row(rec, snap_counts, wl_videos, sources_map)
        for rec in top_breakout_df.to_dict(orient="records")
    ]

    return {
        "database": db_path.name,
        "kpis": {
            "total_videos": int(len(df)),
            "discovered_videos": int(len(discovered_df)),
            "total_channels": total_channels,
            "total_snapshots": total_snapshots,
            "videos_with_interval_growth": int(df["interval_views_per_hour"].notna().sum()),
            "videos_with_breakout_baseline": int(df["channel_relative_performance"].notna().sum()),
            "median_discovered_vph": median_vph_val,
            "total_discovered_views": total_disc_views,
            "watchlist_videos": len(wl_videos),
            "watchlist_channels": wl_channel_count,
        },
        "observation_window": {
            "first_observed_at": obs_bounds["first_obs"] if obs_bounds else None,
            "last_observed_at": obs_bounds["last_obs"] if obs_bounds else None,
        },
        "trending_metric_used": trending_sort,
        "format_breakdown": format_breakdown,
        "category_breakdown": category_breakdown,
        "top_trending": top_trending,
        "top_breakout": top_breakout,
        "trend_counts": validation.get("trend_counts", {}),
        "validation": validation,
        "compliance": compliance,
        "operating_mode": collection_health["operating_mode"],
        "collection_health": collection_health,
        "readiness": collection_health["readiness"],
    }


def get_filters(conn: sqlite3.Connection, db_path: Path) -> dict[str, Any]:
    cats = []
    for r in conn.execute(
        """
        SELECT category_id, COUNT(*) AS cnt
        FROM videos
        GROUP BY category_id
        ORDER BY cnt DESC
        """
    ):
        cid = r["category_id"]
        cats.append(
            {
                "id": cid if cid is not None else "uncategorized",
                "name": category_name(cid),
                "count": int(r["cnt"]),
            }
        )

    sources = [
        {"source": r["source"], "count": int(r["cnt"]), "last_seen_at": r["last_seen"]}
        for r in conn.execute(
            """
            SELECT source, COUNT(*) AS cnt, MAX(last_seen_at) AS last_seen
            FROM discoveries
            GROUP BY source
            ORDER BY last_seen DESC
            """
        )
    ]

    pub_bounds = conn.execute(
        "SELECT MIN(published_at) AS min_pub, MAX(published_at) AS max_pub FROM videos"
    ).fetchone()

    return {
        "database": db_path.name,
        "categories": cats,
        "duration_buckets": [
            {"id": "all", "label": "All formats"},
            {"id": "<=180s", "label": "Short-form (<=180s)"},
            {"id": ">180s", "label": "Long-form (>180s)"},
            {"id": "unknown", "label": "Unknown duration"},
        ],
        "sources": sources,
        "published_range": {
            "min": pub_bounds["min_pub"] if pub_bounds else None,
            "max": pub_bounds["max_pub"] if pub_bounds else None,
        },
    }


# --- Watchlist CRUD ---


def get_watchlist(
    conn: sqlite3.Connection, *, allow_derived_metrics: bool | None = None
) -> dict[str, Any]:
    videos = query_videos(
        conn,
        scope="all",
        watchlisted=True,
        sort_by="avg_views_per_hour",
        sort_dir="desc",
        page=1,
        page_size=200,
        allow_derived_metrics=allow_derived_metrics,
    )["items"]
    channels = query_channels(
        conn,
        watchlisted=True,
        sort_by="subscriber_count",
        sort_dir="desc",
        page=1,
        page_size=200,
        allow_derived_metrics=allow_derived_metrics,
    )["items"]
    return {"videos": videos, "channels": channels}


def add_video_to_watchlist(conn: sqlite3.Connection, video_id: str, notes: str = "") -> bool:
    exists = conn.execute("SELECT 1 FROM videos WHERE id = ?", (video_id,)).fetchone()
    if not exists:
        return False
    now = utcnow()
    with conn:
        conn.execute(
            """
            INSERT INTO watchlist_videos (video_id, added_at, notes)
            VALUES (?, ?, ?)
            ON CONFLICT(video_id) DO UPDATE SET notes = excluded.notes
            """,
            (video_id, now, notes),
        )
    return True


def remove_video_from_watchlist(conn: sqlite3.Connection, video_id: str) -> bool:
    with conn:
        cur = conn.execute("DELETE FROM watchlist_videos WHERE video_id = ?", (video_id,))
    return cur.rowcount > 0


def add_channel_to_watchlist(conn: sqlite3.Connection, channel_id: str, notes: str = "") -> bool:
    exists = conn.execute("SELECT 1 FROM channels WHERE id = ?", (channel_id,)).fetchone()
    if not exists:
        return False
    now = utcnow()
    with conn:
        conn.execute(
            """
            INSERT INTO watchlist_channels (channel_id, added_at, notes)
            VALUES (?, ?, ?)
            ON CONFLICT(channel_id) DO UPDATE SET notes = excluded.notes
            """,
            (channel_id, now, notes),
        )
    return True


def remove_channel_from_watchlist(conn: sqlite3.Connection, channel_id: str) -> bool:
    with conn:
        cur = conn.execute("DELETE FROM watchlist_channels WHERE channel_id = ?", (channel_id,))
    return cur.rowcount > 0


# --- CSV Exports ---


def export_videos_csv(conn: sqlite3.Connection, **filters: Any) -> str:
    result = query_videos(conn, **filters, page=1, page_size=10000)
    fieldnames = [
        "id",
        "title",
        "channel_id",
        "channel_title",
        "category_id",
        "category_name",
        "duration_seconds",
        "duration_bucket",
        "published_at",
        "observed_at",
        "discovered",
        "watchlisted",
        "view_count",
        "like_count",
        "comment_count",
        "subscriber_count",
        "age_hours",
        "avg_views_per_hour",
        "interval_hours",
        "interval_views_per_hour",
        "views_to_subscriber_ratio",
        "engagement_pct",
        "baseline_peer_count",
        "baseline_median_avg_vph",
        "channel_relative_performance",
        "recent_velocity_vph",
        "view_acceleration",
        "views_gained_24h",
        "views_gained_7d",
        "trend_classification",
        "snapshot_count",
        "url",
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for item in result["items"]:
        writer.writerow(item)
    return buf.getvalue()


def export_channels_csv(conn: sqlite3.Connection, **filters: Any) -> str:
    result = query_channels(conn, **filters, page=1, page_size=10000)
    fieldnames = [
        "id",
        "title",
        "subscriber_count",
        "hidden_subscribers",
        "view_count",
        "video_count",
        "tracked_videos",
        "discovered_videos",
        "short_form_videos",
        "long_form_videos",
        "median_avg_vph",
        "max_channel_relative_performance",
        "snapshot_count",
        "watchlisted",
        "fetched_at",
        "url",
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for item in result["items"]:
        writer.writerow(item)
    return buf.getvalue()


# --- Manual Refresh Manager ---


class RefreshManager:
    """Runs V3 locked refresh/cleanup in a background thread and reports collection monitoring."""

    def __init__(self, db_path: Path, client_factory=None):
        self.db_path = db_path
        self._client_factory = client_factory
        self._lock = threading.Lock()
        self._running = False

    def _create_client(self) -> YouTubeClient:
        if self._client_factory is not None:
            return self._client_factory()
        return YouTubeClient(get_api_key())

    def get_status(self, conn: sqlite3.Connection) -> dict[str, Any]:
        status = get_scheduler_status(conn, db_path=self.db_path)
        runs = status["recent_runs"][:10]
        latest = runs[0] if runs else None
        return {
            "is_running": self._running or status["active_lock"] is not None,
            "api_key_configured": bool(get_api_key()) or self._client_factory is not None,
            "operating_mode": status["health"]["operating_mode"],
            "overall_status": status["health"]["overall_status"],
            "latest_run": latest,
            "history": runs,
        }

    def get_collection_monitoring(self, conn: sqlite3.Connection) -> dict[str, Any]:
        status = get_scheduler_status(conn, db_path=self.db_path)
        quota = get_quota_report(conn)
        return {
            **status,
            "is_running": self._running or status["active_lock"] is not None,
            "api_key_configured": bool(get_api_key()) or self._client_factory is not None,
            "operating_mode": status["health"]["operating_mode"],
            "quota": quota["today"],
            "compliance": quota["compliance"],
        }

    def trigger_collection(
        self, *, mode: str = "refresh", synchronous: bool = False
    ) -> dict[str, Any]:
        if mode not in ("refresh", "discover", "both"):
            return {"accepted": False, "message": f"Unsupported collection mode: {mode}"}

        check_conn = connect(self.db_path, prune_expired=False)
        try:
            db_mode = get_db_mode(check_conn, db_path=self.db_path)
            if db_mode == "demo":
                return {
                    "accepted": False,
                    "message": "Manual live collection is disabled in isolated demo mode.",
                }
            pause = get_quota_pause_state(check_conn, scope="all")
            if pause["paused"]:
                return {
                    "accepted": False,
                    "quota_exhausted": True,
                    "message": f"Collection paused until {pause['paused_until_utc']}: {pause['reason']}",
                }
        finally:
            check_conn.close()

        with self._lock:
            if self._running:
                return {"accepted": False, "message": "A collection run is already in progress."}
            self._running = True

        result_holder: dict[str, Any] = {}
        modes = ["refresh", "discover"] if mode == "both" else [mode]

        def _worker() -> None:
            try:
                last_res: dict[str, Any] = {}
                for m in modes:
                    last_res = run_collection(
                        self.db_path,
                        mode=m,
                        trigger_source="manual",
                        client_factory=self._client_factory,
                        api_key=get_api_key(),
                    )
                    if last_res.get("status") in ("failed", "paused", "skipped"):
                        break
                result_holder.update(last_res)
            finally:
                with self._lock:
                    self._running = False

        if synchronous:
            _worker()
            check_conn = connect(self.db_path, prune_expired=False)
            try:
                status = self.get_status(check_conn)
            finally:
                check_conn.close()
            return {
                "accepted": not result_holder.get("locked", False),
                "run_id": result_holder.get("run_id"),
                "status": status["latest_run"],
                "message": result_holder.get("message", f"{mode.title()} completed."),
            }

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()
        return {"accepted": True, "message": f"{mode.title()} collection started."}

    def trigger_refresh(self, *, synchronous: bool = False) -> dict[str, Any]:
        return self.trigger_collection(mode="refresh", synchronous=synchronous)

    def trigger_cleanup(self) -> dict[str, Any]:
        return run_collection(
            self.db_path,
            mode="cleanup",
            trigger_source="manual",
        )
