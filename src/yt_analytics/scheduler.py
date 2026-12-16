"""Lightweight, independently runnable collection orchestrator and scheduler for Signal V3."""

from __future__ import annotations

import json
import logging
import os
import signal
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .api import APIError, QuotaExceededError, YouTubeClient
from .config import (
    QuotaConfig,
    SchedulerConfig,
    load_compliance_config,
    load_quota_config,
    load_scheduler_config,
)
from .db import acquire_lock, connect, get_active_lock, prune, release_lock, utcnow
from .ingest import discover, refresh_detailed
from .quota import QuotaTracker

logger = logging.getLogger("signal.scheduler")

COLLECTION_LOCK_NAME = "signal_collection"


def _structured_log(level: int, event: str, **fields: Any) -> None:
    payload = {"event": event, "timestamp": utcnow(), **fields}
    logger.log(level, json.dumps(payload, default=str))


def _update_scheduler_state(
    conn: sqlite3.Connection,
    job_name: str,
    *,
    status: str,
    interval_hours: float | None,
    last_run_at: str,
    last_success_at: str | None = None,
    last_error: str | None = None,
    now: datetime | None = None,
) -> None:
    ref_now = now or datetime.now(timezone.utc)
    next_run_at = (
        (ref_now + timedelta(hours=interval_hours)).isoformat()
        if interval_hours is not None
        else None
    )
    with conn:
        existing = conn.execute(
            "SELECT last_success_at FROM scheduler_state WHERE job_name = ?", (job_name,)
        ).fetchone()
        effective_success = last_success_at or (existing["last_success_at"] if existing else None)
        conn.execute(
            """
            INSERT INTO scheduler_state (
                job_name, last_run_at, last_success_at, next_run_at,
                last_status, last_error, interval_hours, pid, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_name) DO UPDATE SET
                last_run_at = excluded.last_run_at,
                last_success_at = excluded.last_success_at,
                next_run_at = excluded.next_run_at,
                last_status = excluded.last_status,
                last_error = excluded.last_error,
                interval_hours = COALESCE(excluded.interval_hours, scheduler_state.interval_hours),
                pid = excluded.pid,
                updated_at = excluded.updated_at
            """,
            (
                job_name,
                last_run_at,
                effective_success,
                next_run_at,
                status,
                last_error,
                interval_hours,
                os.getpid(),
                ref_now.isoformat(),
            ),
        )


def run_collection(
    db_path: str | Path,
    *,
    mode: str = "refresh",
    trigger_source: str = "cli",
    client_factory: Callable[..., YouTubeClient] | None = None,
    api_key: str | None = None,
    scheduler_config: SchedulerConfig | None = None,
    quota_config: QuotaConfig | None = None,
    query: str | None = None,
    category: str | None = None,
    region: str | None = None,
    pages: int | None = None,
    days: int | None = None,
    baseline_size: int | None = None,
    max_videos: int | None = None,
) -> dict[str, Any]:
    """Execute a single locked collection run ('refresh', 'discover', or 'cleanup').

    Prevents overlapping runs via SQLite collection_locks, logs structured metrics to
    collection_runs and api_quota_usage, and handles quota exhaustion gracefully.
    """
    sched_cfg = scheduler_config or load_scheduler_config()
    q_cfg = quota_config or load_quota_config()
    comp_cfg = load_compliance_config()
    owner = f"{trigger_source}:{os.getpid()}:{uuid.uuid4().hex[:8]}"

    conn = connect(db_path, prune_expired=False, compliance=comp_cfg)
    lock_acquired = False
    run_id: int | None = None
    started_dt = datetime.now(timezone.utc)
    started_at = started_dt.isoformat()

    try:
        lock_acquired = acquire_lock(
            conn,
            COLLECTION_LOCK_NAME,
            owner,
            ttl_seconds=sched_cfg.lock_ttl_seconds,
            now=started_dt,
        )
        if not lock_acquired:
            active = get_active_lock(conn, COLLECTION_LOCK_NAME, now=started_dt)
            msg = (
                f"Skipped {mode} run: another collection is already active "
                f"(owner={active['owner'] if active else 'unknown'})."
            )
            _structured_log(logging.WARNING, "collection_skipped_locked", mode=mode, message=msg)
            return {"status": "skipped", "locked": True, "message": msg}

        with conn:
            cur = conn.execute(
                """
                INSERT INTO collection_runs (
                    run_type, status, started_at, message, trigger_source
                )
                VALUES (?, 'running', ?, ?, ?)
                """,
                (mode, started_at, f"Running {mode} collection...", trigger_source),
            )
            run_id = cur.lastrowid

        _structured_log(
            logging.INFO,
            "collection_started",
            run_id=run_id,
            mode=mode,
            trigger_source=trigger_source,
        )

        # Cleanup-only mode does not require a YouTube API client.
        if mode == "cleanup":
            deleted = prune(conn, compliance=comp_cfg)
            total_deleted = sum(deleted.values())
            finished_dt = datetime.now(timezone.utc)
            duration = round((finished_dt - started_dt).total_seconds(), 3)
            msg = f"Retention cleanup ({comp_cfg.effective_retention_days}d): removed {total_deleted} expired rows."
            with conn:
                conn.execute(
                    """
                    UPDATE collection_runs
                    SET status = 'completed',
                        finished_at = ?,
                        duration_seconds = ?,
                        records_processed = ?,
                        snapshots_added = 0,
                        message = ?
                    WHERE id = ?
                    """,
                    (finished_dt.isoformat(), duration, total_deleted, msg, run_id),
                )
            _update_scheduler_state(
                conn,
                "cleanup",
                status="completed",
                interval_hours=sched_cfg.cleanup_interval_hours,
                last_run_at=started_at,
                last_success_at=finished_dt.isoformat(),
                now=finished_dt,
            )
            return {
                "run_id": run_id,
                "mode": mode,
                "status": "completed",
                "duration_seconds": duration,
                "deleted": deleted,
                "message": msg,
            }

        # Enforce retention policy before live collection.
        prune(conn, compliance=comp_cfg)

        tracker = QuotaTracker(conn, config=q_cfg, run_id=run_id)
        if client_factory is not None:
            client = client_factory()
            if getattr(client, "quota_tracker", None) is None:
                client.quota_tracker = tracker
        else:
            key = api_key if api_key is not None else os.getenv("YOUTUBE_API_KEY")
            client = YouTubeClient(key, quota_tracker=tracker)

        errors: list[str] = []
        videos_updated = 0
        channels_updated = 0
        snapshots_added = 0
        records_processed = 0
        status = "completed"

        if mode == "refresh":
            result = refresh_detailed(
                client,
                conn,
                max_videos=max_videos if max_videos is not None else sched_cfg.max_refresh_videos,
                prioritize=True,
            )
            videos_updated = result["videos_updated"]
            channels_updated = result["channels_updated"]
            snapshots_added = result["snapshots_added"]
            records_processed = result["videos_updated"] + result["channels_updated"]
            errors.extend(result["warnings"])
            if result["truncated_by_quota"]:
                status = "partial"
                msg = (
                    f"Partially refreshed {videos_updated}/{result['total_candidates']} videos "
                    f"(stopped near daily quota limit)."
                )
            else:
                msg = f"Refreshed {videos_updated} videos across {channels_updated} channels."
            interval_hrs = sched_cfg.refresh_interval_hours

        elif mode == "discover":
            eff_region = (region or sched_cfg.discover_region).upper()
            eff_pages = pages if pages is not None else sched_cfg.discover_pages
            eff_days = days if days is not None else sched_cfg.discover_days
            eff_baseline = (
                baseline_size if baseline_size is not None else sched_cfg.discover_baseline_size
            )

            targets: list[tuple[str | None, str | None]] = []
            if query or category:
                targets.append((query, category))
            else:
                for q in sched_cfg.discover_queries:
                    targets.append((q, None))
                for cat in sched_cfg.discover_categories:
                    targets.append((None, cat))
                if not targets:
                    targets.append((None, None))  # Regional mostPopular fallback

            total_found = 0
            total_saved = 0
            for t_query, t_cat in targets:
                try:
                    found, saved, warnings = discover(
                        client,
                        conn,
                        query=t_query,
                        category=t_cat,
                        region=eff_region,
                        pages=eff_pages,
                        days=eff_days,
                        baseline_size=eff_baseline,
                    )
                    total_found += found
                    total_saved += saved
                    errors.extend(warnings)
                except QuotaExceededError as exc:
                    errors.append(str(exc))
                    status = "partial" if total_saved > 0 else "failed"
                    break

            videos_updated = total_saved
            channels_updated = int(conn.execute("SELECT COUNT(*) FROM channels").fetchone()[0])
            records_processed = total_saved
            snapshots_added = total_saved
            msg = f"Discovered {total_found} unique videos; saved {total_saved} videos incl. baselines."
            interval_hrs = sched_cfg.discover_interval_hours
        else:
            raise ValueError(f"Unsupported collection mode: {mode}")

        finished_dt = datetime.now(timezone.utc)
        duration = round((finished_dt - started_dt).total_seconds(), 3)
        with conn:
            conn.execute(
                """
                UPDATE collection_runs
                SET status = ?,
                    finished_at = ?,
                    duration_seconds = ?,
                    videos_updated = ?,
                    channels_updated = ?,
                    records_processed = ?,
                    snapshots_added = ?,
                    message = ?,
                    api_calls_json = ?,
                    errors_json = ?,
                    estimated_quota_units = ?,
                    search_calls_used = ?
                WHERE id = ?
                """,
                (
                    status,
                    finished_dt.isoformat(),
                    duration,
                    videos_updated,
                    channels_updated,
                    records_processed,
                    snapshots_added,
                    msg,
                    json.dumps(dict(client.calls)),
                    json.dumps(errors) if errors else None,
                    tracker.run_units,
                    tracker.run_search_calls,
                    run_id,
                ),
            )

        _update_scheduler_state(
            conn,
            mode,
            status=status,
            interval_hours=interval_hrs,
            last_run_at=started_at,
            last_success_at=finished_dt.isoformat() if status in ("completed", "partial") else None,
            last_error="; ".join(errors) if errors else None,
            now=finished_dt,
        )

        _structured_log(
            logging.INFO,
            "collection_finished",
            run_id=run_id,
            mode=mode,
            status=status,
            duration_seconds=duration,
            videos_updated=videos_updated,
            estimated_quota_units=tracker.run_units,
            search_calls_used=tracker.run_search_calls,
        )

        return {
            "run_id": run_id,
            "mode": mode,
            "status": status,
            "duration_seconds": duration,
            "videos_updated": videos_updated,
            "channels_updated": channels_updated,
            "snapshots_added": snapshots_added,
            "records_processed": records_processed,
            "estimated_quota_units": tracker.run_units,
            "search_calls_used": tracker.run_search_calls,
            "api_calls": dict(client.calls),
            "errors": errors,
            "message": msg,
        }

    except (APIError, sqlite3.Error, OSError, ValueError) as exc:
        finished_dt = datetime.now(timezone.utc)
        duration = round((finished_dt - started_dt).total_seconds(), 3)
        err_msg = str(exc)
        if run_id is not None:
            with conn:
                conn.execute(
                    """
                    UPDATE collection_runs
                    SET status = 'failed',
                        finished_at = ?,
                        duration_seconds = ?,
                        message = ?,
                        errors_json = ?
                    WHERE id = ?
                    """,
                    (finished_dt.isoformat(), duration, err_msg, json.dumps([err_msg]), run_id),
                )
        interval_hrs = (
            sched_cfg.refresh_interval_hours
            if mode == "refresh"
            else (
                sched_cfg.discover_interval_hours
                if mode == "discover"
                else sched_cfg.cleanup_interval_hours
            )
        )
        _update_scheduler_state(
            conn,
            mode,
            status="failed",
            interval_hours=interval_hrs,
            last_run_at=started_at,
            last_error=err_msg,
            now=finished_dt,
        )
        _structured_log(
            logging.ERROR,
            "collection_failed",
            run_id=run_id,
            mode=mode,
            duration_seconds=duration,
            error=err_msg,
        )
        return {
            "run_id": run_id,
            "mode": mode,
            "status": "failed",
            "duration_seconds": duration,
            "message": err_msg,
            "errors": [err_msg],
        }
    finally:
        if lock_acquired:
            release_lock(conn, COLLECTION_LOCK_NAME, owner=owner)
        conn.close()


class CollectionScheduler:
    """Lightweight standalone scheduler loop for recurring Signal collection jobs."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        config: SchedulerConfig | None = None,
        quota_config: QuotaConfig | None = None,
        client_factory: Callable[..., YouTubeClient] | None = None,
        api_key: str | None = None,
    ):
        self.db_path = Path(db_path)
        self.config = config or load_scheduler_config()
        self.quota_config = quota_config or load_quota_config()
        self.client_factory = client_factory
        self.api_key = api_key

    def _is_job_due(
        self, conn: sqlite3.Connection, job_name: str, interval_hours: float, now: datetime
    ) -> bool:
        row = conn.execute(
            "SELECT last_run_at, next_run_at FROM scheduler_state WHERE job_name = ?",
            (job_name,),
        ).fetchone()
        if row is None or not row["last_run_at"]:
            return True
        if row["next_run_at"]:
            try:
                next_dt = datetime.fromisoformat(row["next_run_at"])
                if next_dt.tzinfo is None:
                    next_dt = next_dt.replace(tzinfo=timezone.utc)
                return now >= next_dt
            except ValueError:
                pass
        try:
            last_dt = datetime.fromisoformat(row["last_run_at"])
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            return (now - last_dt).total_seconds() >= interval_hours * 3600
        except ValueError:
            return True

    def run_pending_once(self, *, now: datetime | None = None) -> list[dict[str, Any]]:
        """Check all scheduled jobs and run any that are currently due."""
        ref_now = now or datetime.now(timezone.utc)
        conn = connect(self.db_path, prune_expired=False)
        try:
            due_jobs = []
            for job_name, interval in (
                ("cleanup", self.config.cleanup_interval_hours),
                ("refresh", self.config.refresh_interval_hours),
                ("discover", self.config.discover_interval_hours),
            ):
                if self._is_job_due(conn, job_name, interval, ref_now):
                    due_jobs.append(job_name)
        finally:
            conn.close()

        results: list[dict[str, Any]] = []
        for job_name in due_jobs:
            res = run_collection(
                self.db_path,
                mode=job_name,
                trigger_source="scheduler",
                client_factory=self.client_factory,
                api_key=self.api_key,
                scheduler_config=self.config,
                quota_config=self.quota_config,
            )
            results.append(res)
        return results

    def run_forever(
        self,
        *,
        poll_seconds: float = 60.0,
        stop_event: threading.Event | None = None,
    ) -> None:
        """Run the scheduler loop continuously until interrupted or stop_event is set."""
        stopper = stop_event or threading.Event()

        def _handle_signal(_signum, _frame):
            _structured_log(logging.INFO, "scheduler_stopping", reason="signal")
            stopper.set()

        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGINT, signal.SIGTERM):
                try:
                    signal.signal(sig, _handle_signal)
                except (ValueError, OSError):
                    pass

        _structured_log(
            logging.INFO,
            "scheduler_started",
            db=str(self.db_path),
            refresh_interval_hours=self.config.refresh_interval_hours,
            discover_interval_hours=self.config.discover_interval_hours,
            cleanup_interval_hours=self.config.cleanup_interval_hours,
        )

        while not stopper.is_set():
            try:
                self.run_pending_once()
            except Exception as exc:  # pragma: no cover - defensive top-level guard
                _structured_log(logging.ERROR, "scheduler_loop_error", error=str(exc))
            stopper.wait(timeout=poll_seconds)

        _structured_log(logging.INFO, "scheduler_stopped")


def get_scheduler_status(
    conn: sqlite3.Connection, *, config: SchedulerConfig | None = None
) -> dict[str, Any]:
    """Return scheduler job states, active lock, data freshness, and recent runs."""
    cfg = config or load_scheduler_config()
    now = datetime.now(timezone.utc)

    jobs_rows = conn.execute(
        """
        SELECT job_name, last_run_at, last_success_at, next_run_at,
               last_status, last_error, interval_hours, pid, updated_at
        FROM scheduler_state
        ORDER BY job_name ASC
        """
    ).fetchall()
    jobs = [dict(r) for r in jobs_rows]

    run_rows = conn.execute(
        """
        SELECT id, run_type, status, started_at, finished_at, duration_seconds,
               videos_updated, channels_updated, records_processed, snapshots_added,
               message, api_calls_json, errors_json, estimated_quota_units,
               search_calls_used, trigger_source
        FROM collection_runs
        ORDER BY id DESC
        LIMIT 20
        """
    ).fetchall()

    runs = []
    for r in run_rows:
        api_calls = {}
        if r["api_calls_json"]:
            try:
                api_calls = json.loads(r["api_calls_json"])
            except ValueError:
                api_calls = {}
        errors = []
        if r["errors_json"]:
            try:
                errors = json.loads(r["errors_json"])
            except ValueError:
                errors = []
        runs.append(
            {
                "id": r["id"],
                "run_type": r["run_type"],
                "status": r["status"],
                "started_at": r["started_at"],
                "finished_at": r["finished_at"],
                "duration_seconds": r["duration_seconds"],
                "videos_updated": r["videos_updated"],
                "channels_updated": r["channels_updated"],
                "records_processed": r["records_processed"],
                "snapshots_added": r["snapshots_added"],
                "message": r["message"],
                "api_calls": api_calls,
                "errors": errors,
                "estimated_quota_units": r["estimated_quota_units"] or 0,
                "search_calls_used": r["search_calls_used"] or 0,
                "trigger_source": r["trigger_source"] or "manual",
            }
        )

    last_success = conn.execute(
        """
        SELECT finished_at, run_type
        FROM collection_runs
        WHERE status IN ('completed', 'partial') AND finished_at IS NOT NULL
        ORDER BY id DESC
        LIMIT 1
        """
    ).fetchone()

    latest_obs = conn.execute(
        "SELECT MAX(observed_at) AS last_obs, MIN(observed_at) AS first_obs FROM video_snapshots"
    ).fetchone()
    last_observed_at = latest_obs["last_obs"] if latest_obs else None
    hours_since_last_obs: float | None = None
    is_stale = False
    if last_observed_at:
        try:
            obs_dt = datetime.fromisoformat(last_observed_at)
            if obs_dt.tzinfo is None:
                obs_dt = obs_dt.replace(tzinfo=timezone.utc)
            hours_since_last_obs = round((now - obs_dt).total_seconds() / 3600.0, 2)
            is_stale = hours_since_last_obs > cfg.stale_data_hours
        except ValueError:
            pass

    next_scheduled = None
    future_nexts = [j["next_run_at"] for j in jobs if j.get("next_run_at")]
    if future_nexts:
        next_scheduled = min(future_nexts)

    return {
        "active_lock": get_active_lock(conn, COLLECTION_LOCK_NAME, now=now),
        "last_successful_collection_at": last_success["finished_at"] if last_success else None,
        "last_successful_run_type": last_success["run_type"] if last_success else None,
        "next_scheduled_collection_at": next_scheduled,
        "jobs": jobs,
        "recent_runs": runs,
        "counts": {
            "tracked_videos": int(conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]),
            "tracked_channels": int(conn.execute("SELECT COUNT(*) FROM channels").fetchone()[0]),
            "video_snapshots": int(
                conn.execute("SELECT COUNT(*) FROM video_snapshots").fetchone()[0]
            ),
            "channel_snapshots": int(
                conn.execute("SELECT COUNT(*) FROM channel_snapshots").fetchone()[0]
            ),
        },
        "freshness": {
            "first_observed_at": latest_obs["first_obs"] if latest_obs else None,
            "last_observed_at": last_observed_at,
            "hours_since_last_observation": hours_since_last_obs,
            "stale_threshold_hours": cfg.stale_data_hours,
            "is_stale": is_stale,
        },
        "scheduler_config": cfg.to_dict(),
    }
