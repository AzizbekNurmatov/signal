"""YouTube Data API v3 quota accounting, separate search.list budget, and exhaustion controls."""

from __future__ import annotations

import math
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .config import (
    ENDPOINT_QUOTA_COSTS,
    QuotaConfig,
    load_compliance_config,
    load_quota_config,
)
from .db import get_db_meta, set_db_meta

QUOTA_ESTIMATION_NOTE = (
    "Locally estimated from API requests logged by Signal (videos/channels/playlistItems = 1 unit; "
    "search.list = 100 YouTube units tracked in a separate daily search bucket). "
    "Actual authoritative usage is reported in Google Cloud Console."
)

# Official YouTube Data API v3 search.list unit weight in Google Cloud Console.
YOUTUBE_SEARCH_UNIT_WEIGHT = 100


def _pacific_tz():
    try:
        return ZoneInfo("America/Los_Angeles")
    except ZoneInfoNotFoundError:
        # Windows without tzdata package: approximate PT as UTC-8.
        return timezone(timedelta(hours=-8))


def current_quota_date(now: datetime | None = None) -> str:
    """Return YYYY-MM-DD in America/Los_Angeles (YouTube Data API v3 resets at midnight PT)."""
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    return ref.astimezone(_pacific_tz()).strftime("%Y-%m-%d")


def next_quota_reset_utc(now: datetime | None = None) -> str:
    """Return the next midnight Pacific Time in UTC ISO format."""
    pt = _pacific_tz()
    ref = (now or datetime.now(timezone.utc)).astimezone(pt)
    tomorrow_midnight = datetime(ref.year, ref.month, ref.day, tzinfo=pt) + timedelta(days=1)
    return tomorrow_midnight.astimezone(timezone.utc).isoformat()


def estimate_endpoint_cost(endpoint: str) -> tuple[int, int]:
    """Return (general_units, search_calls) estimated for a single API request attempt.

    Per YouTube Data API v3 quota documentation:
    - videos.list, channels.list, playlistItems.list, videoCategories.list: 1 unit per request.
    - search.list: 1 call against its dedicated daily search.list bucket (default 100/day).
    - Failed/invalid requests still incur at least 1 point.
    """
    if endpoint == "search":
        return 0, 1
    return ENDPOINT_QUOTA_COSTS.get(endpoint, 1), 0


def estimate_refresh_quota(
    conn: sqlite3.Connection, *, max_videos: int | None = None
) -> dict[str, int]:
    """Estimate general API units needed to refresh currently tracked videos and channels."""
    video_count = int(conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0])
    channel_count = int(conn.execute("SELECT COUNT(*) FROM channels").fetchone()[0])
    target_videos = min(video_count, max_videos) if (max_videos and max_videos > 0) else video_count
    video_batches = math.ceil(target_videos / 50) if target_videos > 0 else 0
    channel_batches = math.ceil(channel_count / 50) if channel_count > 0 else 0
    return {
        "tracked_videos": target_videos,
        "tracked_channels": channel_count,
        "estimated_general_units": video_batches + channel_batches,
        "estimated_search_calls": 0,
    }


def estimate_discovery_quota(
    task_count: int,
    *,
    search_tasks: int,
    pages_per_task: int = 1,
    max_results: int = 25,
    baseline_size: int = 10,
) -> dict[str, int]:
    """Conservative upper-bound estimate for a discovery cycle."""
    popular_tasks = max(0, task_count - search_tasks)
    search_calls = search_tasks * max(1, pages_per_task)
    # videos.list for search hits + popular chart calls + channels.list + optional baseline uploads
    approx_videos = task_count * max_results * max(1, pages_per_task)
    video_detail_calls = (search_tasks * math.ceil(max_results * pages_per_task / 50)) + (
        popular_tasks * max(1, pages_per_task)
    )
    channel_calls = max(1, math.ceil(approx_videos / 50)) if approx_videos > 0 else 0
    baseline_calls = min(approx_videos, 25) if baseline_size > 0 else 0
    baseline_video_calls = math.ceil(baseline_calls * baseline_size / 50) if baseline_size > 0 else 0
    general_units = video_detail_calls + channel_calls + baseline_calls + baseline_video_calls
    return {
        "estimated_general_units": general_units,
        "estimated_search_calls": search_calls,
        "estimated_youtube_total_units": general_units + search_calls * YOUTUBE_SEARCH_UNIT_WEIGHT,
    }


def mark_quota_exhausted(
    conn: sqlite3.Connection,
    reason: str,
    *,
    scope: str = "all",
    now: datetime | None = None,
) -> str:
    """Persist a quota pause until the next midnight Pacific Time reset."""
    until_utc = next_quota_reset_utc(now)
    set_db_meta(conn, f"quota_paused_until_{scope}", until_utc)
    set_db_meta(conn, f"quota_paused_reason_{scope}", reason)
    return until_utc


def get_quota_pause_state(
    conn: sqlite3.Connection,
    *,
    scope: str = "all",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Check whether collection is currently paused due to quota exhaustion."""
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)

    for check_scope in (scope, "all") if scope != "all" else ("all",):
        until_raw = get_db_meta(conn, f"quota_paused_until_{check_scope}")
        if not until_raw:
            continue
        try:
            until_dt = datetime.fromisoformat(until_raw)
            if until_dt.tzinfo is None:
                until_dt = until_dt.replace(tzinfo=timezone.utc)
            if ref_now < until_dt:
                return {
                    "paused": True,
                    "scope": check_scope,
                    "paused_until_utc": until_dt.isoformat(),
                    "reason": get_db_meta(conn, f"quota_paused_reason_{check_scope}")
                    or "Daily YouTube API quota exhausted.",
                }
        except ValueError:
            pass
    return {"paused": False, "scope": scope, "paused_until_utc": None, "reason": None}


def clear_quota_pause(conn: sqlite3.Connection) -> None:
    """Clear any persisted quota pause markers (e.g. after reset)."""
    for scope in ("all", "search", "general"):
        set_db_meta(conn, f"quota_paused_until_{scope}", None)
        set_db_meta(conn, f"quota_paused_reason_{scope}", None)


class QuotaTracker:
    """Tracks estimated YouTube Data API v3 quota consumption in SQLite."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        config: QuotaConfig | None = None,
        run_id: int | None = None,
    ):
        self.conn = conn
        self.config = config or load_quota_config()
        self.run_id = run_id
        self.run_units = 0
        self.run_search_calls = 0
        self.run_requests = 0
        self.run_failed_requests = 0

    def get_daily_usage(self, quota_date: str | None = None) -> dict[str, Any]:
        qdate = quota_date or current_quota_date()
        totals = self.conn.execute(
            """
            SELECT
                COALESCE(SUM(request_count), 0) AS total_requests,
                COALESCE(SUM(estimated_units), 0) AS general_units,
                COALESCE(SUM(search_calls), 0) AS search_calls,
                COALESCE(SUM(CASE WHEN success = 0 THEN request_count ELSE 0 END), 0) AS failed_requests
            FROM api_quota_usage
            WHERE quota_date = ?
            """,
            (qdate,),
        ).fetchone()
        by_endpoint_rows = self.conn.execute(
            """
            SELECT
                endpoint,
                COALESCE(SUM(request_count), 0) AS requests,
                COALESCE(SUM(estimated_units), 0) AS estimated_units,
                COALESCE(SUM(search_calls), 0) AS search_calls,
                COALESCE(SUM(CASE WHEN success = 0 THEN request_count ELSE 0 END), 0) AS failed_requests
            FROM api_quota_usage
            WHERE quota_date = ?
            GROUP BY endpoint
            ORDER BY requests DESC
            """,
            (qdate,),
        ).fetchall()

        general_used = int(totals["general_units"])
        search_used = int(totals["search_calls"])
        est_yt_total = general_used + search_used * YOUTUBE_SEARCH_UNIT_WEIGHT
        pause_all = get_quota_pause_state(self.conn, scope="all")
        pause_search = get_quota_pause_state(self.conn, scope="search")
        return {
            "is_estimated": True,
            "estimation_note": QUOTA_ESTIMATION_NOTE,
            "quota_date": qdate,
            "next_reset_utc": next_quota_reset_utc(),
            "general_units_used": general_used,
            "general_budget_units": self.config.daily_budget_units,
            "general_remaining_units": max(0, self.config.daily_budget_units - general_used),
            "general_utilization_pct": round(
                100.0 * general_used / self.config.daily_budget_units, 2
            )
            if self.config.daily_budget_units > 0
            else 0.0,
            "search_calls_used": search_used,
            "search_daily_budget": self.config.search_daily_budget,
            "search_remaining_calls": max(0, self.config.search_daily_budget - search_used),
            "search_utilization_pct": round(
                100.0 * search_used / self.config.search_daily_budget, 2
            )
            if self.config.search_daily_budget > 0
            else 0.0,
            "estimated_youtube_total_units": est_yt_total,
            "total_requests": int(totals["total_requests"]),
            "failed_requests": int(totals["failed_requests"]),
            "by_endpoint": [dict(r) for r in by_endpoint_rows],
            "budgets": self.config.to_dict(),
            "paused": bool(pause_all["paused"]),
            "paused_until_utc": pause_all["paused_until_utc"],
            "paused_reason": pause_all["reason"],
            "search_paused": bool(pause_search["paused"]),
        }

    def can_spend_for_discovery(
        self,
        *,
        needed_general_units: int = 1,
        needed_search_calls: int = 0,
        refresh_reserve_units: int = 0,
    ) -> tuple[bool, str | None]:
        """Verify discovery budget while reserving enough units for refreshing tracked videos."""
        usage = self.get_daily_usage()
        if usage["paused"]:
            return False, usage["paused_reason"] or "Collection paused until PT midnight quota reset."
        if needed_search_calls > 0:
            if usage["search_paused"]:
                return False, "Daily search.list quota paused until PT midnight reset."
            if usage["search_calls_used"] + needed_search_calls > self.config.soft_limit_search:
                return (
                    False,
                    f"Daily search.list budget reached ({usage['search_calls_used']}/{self.config.soft_limit_search} calls).",
                )
        available_for_discovery = max(
            0, self.config.soft_limit_units - usage["general_units_used"] - max(0, refresh_reserve_units)
        )
        if needed_general_units > available_for_discovery:
            return (
                False,
                f"Insufficient quota for discovery after reserving {refresh_reserve_units} units for tracked-video refresh "
                f"(remaining={available_for_discovery}, needed={needed_general_units}).",
            )
        return True, None

    def can_spend(
        self,
        endpoint: str,
        *,
        requests: int = 1,
        allow_reserve: bool = False,
    ) -> tuple[bool, str | None]:
        """Check whether the requested API call fits inside today's configured budget."""
        usage = self.get_daily_usage()
        unit_cost, search_cost = estimate_endpoint_cost(endpoint)
        needed_units = unit_cost * requests
        needed_search = search_cost * requests

        unit_limit = (
            self.config.daily_budget_units if allow_reserve else self.config.soft_limit_units
        )
        search_limit = (
            self.config.search_daily_budget if allow_reserve else self.config.soft_limit_search
        )

        if needed_search > 0 and usage["search_calls_used"] + needed_search > search_limit:
            return (
                False,
                f"Daily search.list budget reached ({usage['search_calls_used']}/{search_limit} calls).",
            )
        if needed_units > 0 and usage["general_units_used"] + needed_units > unit_limit:
            return (
                False,
                f"Daily API quota budget reached ({usage['general_units_used']}/{unit_limit} units).",
            )
        return True, None

    def record_request(
        self,
        endpoint: str,
        *,
        status_code: int | None = None,
        success: bool = True,
        error_reason: str | None = None,
        occurred_at: datetime | None = None,
    ) -> None:
        """Persist a single API request attempt (including failed requests) to SQLite."""
        now = occurred_at or datetime.now(timezone.utc)
        qdate = current_quota_date(now)
        units, search_calls = estimate_endpoint_cost(endpoint)
        # Per YouTube API docs, even failed/invalid requests incur at least 1 unit.
        if not success and units == 0 and search_calls == 0:
            units = 1

        self.run_units += units
        self.run_search_calls += search_calls
        self.run_requests += 1
        if not success:
            self.run_failed_requests += 1

        with self.conn:
            self.conn.execute(
                """
                INSERT INTO api_quota_usage (
                    occurred_at, quota_date, run_id, endpoint, request_count,
                    estimated_units, search_calls, status_code, success, error_reason
                )
                VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
                """,
                (
                    now.isoformat(),
                    qdate,
                    self.run_id,
                    endpoint,
                    units,
                    search_calls,
                    status_code,
                    1 if success else 0,
                    error_reason,
                ),
            )


def get_quota_report(
    conn: sqlite3.Connection,
    *,
    quota_config: QuotaConfig | None = None,
    days: int = 7,
) -> dict[str, Any]:
    """Build a full quota + compliance summary for CLI and FastAPI."""
    tracker = QuotaTracker(conn, config=quota_config)
    today = tracker.get_daily_usage()
    daily_rows = conn.execute(
        """
        SELECT
            quota_date,
            COALESCE(SUM(request_count), 0) AS total_requests,
            COALESCE(SUM(estimated_units), 0) AS general_units,
            COALESCE(SUM(search_calls), 0) AS search_calls,
            COALESCE(SUM(CASE WHEN success = 0 THEN request_count ELSE 0 END), 0) AS failed_requests
        FROM api_quota_usage
        GROUP BY quota_date
        ORDER BY quota_date DESC
        LIMIT ?
        """,
        (days,),
    ).fetchall()
    return {
        "today": today,
        "daily_history": [dict(r) for r in daily_rows],
        "compliance": load_compliance_config().to_dict(),
    }
