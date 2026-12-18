"""Collection health, operational status, and live data readiness indicators for Signal V4.1."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .api import validate_api_key_format
from .config import (
    SchedulerConfig,
    load_compliance_config,
    load_quota_config,
    load_scheduler_config,
)
from .db import get_active_lock, get_db_meta, get_db_mode
from .quota import QuotaTracker, get_quota_pause_state

COLLECTION_LOCK_NAME = "signal_collection"
SCHEDULER_INSTANCE_LOCK = "signal_scheduler_instance"

READINESS_DISCLAIMER = (
    "Operational milestones track elapsed live collection time and genuine observation depth; "
    "they are not guarantees of statistical significance."
)


def _parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def get_data_readiness(
    conn: sqlite3.Connection,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compute live data readiness indicators strictly from genuine stored observations.

    Distinguishes operationally healthy collection from sufficient historical coverage.
    A 7-day window is NEVER reported as available unless genuine snapshots span >= 5.5 days.
    """
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)

    snap_summary = conn.execute(
        """
        SELECT
            COUNT(*) AS total_observations,
            COUNT(DISTINCT video_id) AS observed_videos,
            MIN(observed_at) AS first_observed_at,
            MAX(observed_at) AS last_observed_at
        FROM video_snapshots
        """
    ).fetchone()

    total_obs = int(snap_summary["total_observations"] or 0)
    observed_videos = int(snap_summary["observed_videos"] or 0)
    first_obs_str = snap_summary["first_observed_at"]
    last_obs_str = snap_summary["last_observed_at"]

    # Per-video observation counts and genuine time spans
    per_video = conn.execute(
        """
        SELECT
            video_id,
            COUNT(*) AS snap_count,
            MIN(observed_at) AS min_obs,
            MAX(observed_at) AS max_obs
        FROM video_snapshots
        GROUP BY video_id
        """
    ).fetchall()

    multi_obs_videos = 0
    spans_hours: list[float] = []
    for r in per_video:
        if int(r["snap_count"]) >= 2:
            multi_obs_videos += 1
            t0 = _parse_utc(r["min_obs"])
            t1 = _parse_utc(r["max_obs"])
            if t0 is not None and t1 is not None:
                spans_hours.append(max(0.0, (t1 - t0).total_seconds() / 3600.0))

    max_span_hours = round(max(spans_hours), 2) if spans_hours else 0.0
    spans_sorted = sorted(spans_hours)
    if spans_sorted:
        mid = len(spans_sorted) // 2
        median_span_hours = round(
            spans_sorted[mid]
            if len(spans_sorted) % 2 == 1
            else (spans_sorted[mid - 1] + spans_sorted[mid]) / 2.0,
            2,
        )
    else:
        median_span_hours = 0.0

    first_live_meta = get_db_meta(conn, "first_live_collection_at")
    tracking_start_str = first_live_meta or first_obs_str
    tracking_start_dt = _parse_utc(tracking_start_str)
    tracking_duration_hours = (
        round(max(0.0, (ref_now - tracking_start_dt).total_seconds() / 3600.0), 2)
        if tracking_start_dt is not None
        else 0.0
    )

    # Genuine historical span across all stored snapshots (never uses wall-clock alone for windows)
    first_obs_dt = _parse_utc(first_obs_str)
    last_obs_dt = _parse_utc(last_obs_str)
    dataset_span_hours = (
        round(max(0.0, (last_obs_dt - first_obs_dt).total_seconds() / 3600.0), 2)
        if (first_obs_dt is not None and last_obs_dt is not None)
        else 0.0
    )
    coverage_days = round(dataset_span_hours / 24.0, 2)
    tracking_days = round(tracking_duration_hours / 24.0, 2)

    # Determine operational milestone stage based on genuine observation coverage
    if total_obs == 0:
        stage_id = "not_started"
        stage_label = "Not started"
        stage_description = "No live observations collected yet."
    elif dataset_span_hours < 24.0:
        stage_id = "day_1"
        stage_label = "Day 1"
        stage_description = "Initial discovery and baseline observations."
    elif dataset_span_hours < 72.0:
        stage_id = "days_2_3"
        stage_label = "Days 2–3"
        stage_description = "Early collection validation and repeated observations."
    elif dataset_span_hours < 168.0:
        stage_id = "days_4_7"
        stage_label = "Days 4–7"
        stage_description = "Initial historical coverage assessment."
    elif dataset_span_hours < 336.0:
        stage_id = "days_7_14"
        stage_label = "Days 7–14"
        stage_description = "More substantial dataset coverage and collection stability."
    else:
        stage_id = "mature_14d_plus"
        stage_label = "14+ Days"
        stage_description = "Ongoing rolling historical coverage within retention window."

    milestones = [
        {
            "id": "day_1",
            "label": "Day 1",
            "title": "Initial discovery and baseline observations",
            "reached": total_obs > 0,
            "current": stage_id == "day_1",
        },
        {
            "id": "days_2_3",
            "label": "Days 2–3",
            "title": "Early collection validation and repeated observations",
            "reached": dataset_span_hours >= 24.0 and multi_obs_videos > 0,
            "current": stage_id == "days_2_3",
        },
        {
            "id": "days_4_7",
            "label": "Days 4–7",
            "title": "Initial historical coverage assessment",
            "reached": dataset_span_hours >= 72.0 and multi_obs_videos > 0,
            "current": stage_id == "days_4_7",
        },
        {
            "id": "days_7_14",
            "label": "Days 7–14",
            "title": "More substantial dataset coverage and collection stability",
            "reached": dataset_span_hours >= 168.0 and multi_obs_videos > 0,
            "current": stage_id == "days_7_14",
        },
    ]

    # Strict analytical window availability (must match analytics.py anchor windows)
    interval_available = multi_obs_videos > 0
    window_24h_available = multi_obs_videos > 0 and max_span_hours >= 12.0
    window_7d_available = multi_obs_videos > 0 and max_span_hours >= 132.0  # 5.5d min anchor

    windows = {
        "interval_growth": {
            "available": interval_available,
            "reason": (
                f"{multi_obs_videos} videos have ≥2 genuine observations."
                if interval_available
                else "Unavailable: requires at least 2 observations of the same video."
            ),
        },
        "window_24h": {
            "available": window_24h_available,
            "reason": (
                f"Genuine observation span reaches {max_span_hours:.1f}h."
                if window_24h_available
                else f"Unavailable: max genuine video span is {max_span_hours:.1f}h (requires ≥12h)."
            ),
        },
        "window_7d": {
            "available": window_7d_available,
            "reason": (
                f"Genuine observation span reaches {max_span_hours / 24.0:.1f} days."
                if window_7d_available
                else f"Unavailable: max genuine video span is {max_span_hours / 24.0:.1f} days (requires ≥5.5 days)."
            ),
        },
    }

    return {
        "stage_id": stage_id,
        "stage_label": stage_label,
        "stage_description": stage_description,
        "tracking_started_at": tracking_start_str,
        "tracking_duration_hours": tracking_duration_hours,
        "tracking_days": tracking_days,
        "first_observed_at": first_obs_str,
        "last_observed_at": last_obs_str,
        "dataset_span_hours": dataset_span_hours,
        "coverage_days": coverage_days,
        "total_observations": total_obs,
        "observed_videos": observed_videos,
        "videos_with_multiple_observations": multi_obs_videos,
        "max_observation_span_hours": max_span_hours,
        "median_observation_span_hours": median_span_hours,
        "milestones": milestones,
        "windows": windows,
        "disclaimer": READINESS_DISCLAIMER,
    }


def get_collection_health(
    conn: sqlite3.Connection,
    *,
    db_path: str | Path | None = None,
    scheduler_config: SchedulerConfig | None = None,
    api_key: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compute unified V4.1 operational collection health summary."""
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)

    sched_cfg = scheduler_config or load_scheduler_config()
    q_cfg = load_quota_config()
    comp_cfg = load_compliance_config()
    mode = get_db_mode(conn, db_path=db_path)

    key_val = api_key if api_key is not None else os.getenv("YOUTUBE_API_KEY")
    key_ok, key_err = validate_api_key_format(key_val)

    active_collection_lock = get_active_lock(conn, COLLECTION_LOCK_NAME, now=ref_now)
    active_scheduler_lock = get_active_lock(conn, SCHEDULER_INSTANCE_LOCK, now=ref_now)

    quota_tracker = QuotaTracker(conn, config=q_cfg)
    quota_today = quota_tracker.get_daily_usage()
    pause_state = get_quota_pause_state(conn, scope="all", now=ref_now)

    latest_run = conn.execute(
        """
        SELECT id, run_type, status, started_at, finished_at, duration_seconds,
               videos_updated, channels_updated, records_processed, snapshots_added,
               new_videos_discovered, videos_refreshed,
               language_accepted_count, language_rejected_count, language_unverified_count,
               message, errors_json, estimated_quota_units, search_calls_used, trigger_source
        FROM collection_runs
        ORDER BY id DESC
        LIMIT 1
        """
    ).fetchone()

    last_success = conn.execute(
        """
        SELECT id, run_type, finished_at, new_videos_discovered, videos_refreshed,
               videos_updated, snapshots_added
        FROM collection_runs
        WHERE status IN ('completed', 'partial') AND finished_at IS NOT NULL
        ORDER BY id DESC
        LIMIT 1
        """
    ).fetchone()

    last_discover = conn.execute(
        """
        SELECT new_videos_discovered, language_accepted_count,
               language_rejected_count, language_unverified_count
        FROM collection_runs
        WHERE run_type = 'discover' AND status IN ('completed', 'partial')
        ORDER BY id DESC
        LIMIT 1
        """
    ).fetchone()

    last_refresh = conn.execute(
        """
        SELECT videos_refreshed, videos_updated
        FROM collection_runs
        WHERE run_type = 'refresh' AND status IN ('completed', 'partial')
        ORDER BY id DESC
        LIMIT 1
        """
    ).fetchone()

    lang_totals = conn.execute(
        """
        SELECT
            COALESCE(SUM(language_accepted_count), 0) AS accepted,
            COALESCE(SUM(language_rejected_count), 0) AS rejected,
            COALESCE(SUM(language_unverified_count), 0) AS unverified
        FROM collection_runs
        """
    ).fetchone()

    counts = {
        "tracked_videos": int(conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]),
        "tracked_channels": int(conn.execute("SELECT COUNT(*) FROM channels").fetchone()[0]),
        "video_snapshots": int(conn.execute("SELECT COUNT(*) FROM video_snapshots").fetchone()[0]),
        "channel_snapshots": int(
            conn.execute("SELECT COUNT(*) FROM channel_snapshots").fetchone()[0]
        ),
    }

    latest_obs = conn.execute(
        "SELECT MAX(observed_at) AS last_obs, MIN(observed_at) AS first_obs FROM video_snapshots"
    ).fetchone()
    last_obs_str = latest_obs["last_obs"] if latest_obs else None
    last_obs_dt = _parse_utc(last_obs_str)
    hours_since_refresh = (
        round(max(0.0, (ref_now - last_obs_dt).total_seconds() / 3600.0), 2)
        if last_obs_dt is not None
        else None
    )
    is_stale = (
        hours_since_refresh is not None and hours_since_refresh > sched_cfg.stale_data_hours
    )

    jobs_rows = conn.execute(
        "SELECT job_name, next_run_at, last_status, last_error FROM scheduler_state"
    ).fetchall()
    next_scheduled = None
    future_nexts = [r["next_run_at"] for r in jobs_rows if r["next_run_at"]]
    if future_nexts:
        next_scheduled = min(future_nexts)

    latest_errors: list[str] = []
    if latest_run and latest_run["errors_json"]:
        try:
            parsed_err = json.loads(latest_run["errors_json"])
            if isinstance(parsed_err, list):
                latest_errors = [str(e) for e in parsed_err]
        except ValueError:
            pass
    if latest_run and latest_run["status"] == "failed" and latest_run["message"]:
        if latest_run["message"] not in latest_errors:
            latest_errors.insert(0, str(latest_run["message"]))
    if mode == "live" and not key_ok and key_err:
        if key_err not in latest_errors:
            latest_errors.append(key_err)

    # Scheduler status
    if mode == "demo":
        scheduler_status = "demo_disabled"
    elif pause_state["paused"]:
        scheduler_status = "paused"
    elif active_collection_lock is not None:
        scheduler_status = "collecting"
    elif active_scheduler_lock is not None:
        scheduler_status = "running"
    elif jobs_rows:
        scheduler_status = "idle"
    else:
        scheduler_status = "stopped"

    # Overall operational health status:
    # healthy | collecting | stale | paused | quota_exhausted | failed | not_started
    quota_exhausted = (
        bool(pause_state["paused"])
        or quota_today["general_remaining_units"] <= 0
    )
    if active_collection_lock is not None:
        overall_status = "collecting"
    elif mode == "demo":
        overall_status = "healthy" if counts["tracked_videos"] > 0 else "not_started"
    elif quota_exhausted:
        overall_status = "quota_exhausted"
    elif latest_run is None and counts["tracked_videos"] == 0:
        overall_status = "not_started"
    elif latest_run is not None and latest_run["status"] == "failed":
        overall_status = "failed"
    elif is_stale:
        overall_status = "stale"
    elif scheduler_status == "paused":
        overall_status = "paused"
    elif last_success is not None or counts["tracked_videos"] > 0:
        overall_status = "healthy"
    else:
        overall_status = "not_started"

    latest_discovered_count = (
        int(last_discover["new_videos_discovered"] or 0) if last_discover else 0
    )
    latest_refreshed_count = (
        int(last_refresh["videos_refreshed"] or last_refresh["videos_updated"] or 0)
        if last_refresh
        else 0
    )

    readiness = get_data_readiness(conn, now=ref_now)

    return {
        "operating_mode": mode,
        "overall_status": overall_status,
        "scheduler_status": scheduler_status,
        "api_key_configured": key_ok,
        "api_key_error": None if key_ok else key_err,
        "active_collection_lock": active_collection_lock,
        "active_scheduler_instance": active_scheduler_lock,
        "last_successful_collection_at": last_success["finished_at"] if last_success else None,
        "last_successful_run_type": last_success["run_type"] if last_success else None,
        "next_scheduled_collection_at": next_scheduled,
        "hours_since_last_refresh": hours_since_refresh,
        "stale_threshold_hours": sched_cfg.stale_data_hours,
        "is_stale": is_stale,
        "counts": counts,
        "latest_run_metrics": {
            "newly_discovered_videos": latest_discovered_count,
            "videos_refreshed": latest_refreshed_count,
            "latest_run_id": latest_run["id"] if latest_run else None,
            "latest_run_type": latest_run["run_type"] if latest_run else None,
            "latest_run_status": latest_run["status"] if latest_run else None,
            "latest_run_finished_at": latest_run["finished_at"] if latest_run else None,
        },
        "language_filter": {
            "english_only_enabled": sched_cfg.english_only,
            "latest_accepted": int(last_discover["language_accepted_count"] or 0)
            if last_discover
            else 0,
            "latest_rejected": int(last_discover["language_rejected_count"] or 0)
            if last_discover
            else 0,
            "latest_unverified": int(last_discover["language_unverified_count"] or 0)
            if last_discover
            else 0,
            "total_accepted": int(lang_totals["accepted"] or 0),
            "total_rejected": int(lang_totals["rejected"] or 0),
            "total_unverified": int(lang_totals["unverified"] or 0),
        },
        "quota": quota_today,
        "readiness": readiness,
        "latest_errors": latest_errors,
        "data_source": "YouTube Data API v3" if mode == "live" else "Synthetic Demo Fixtures",
        "compliance": comp_cfg.to_dict(),
    }
