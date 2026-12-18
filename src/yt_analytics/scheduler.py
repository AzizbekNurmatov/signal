"""Lightweight, independently runnable collection orchestrator and scheduler for Signal V3/V4.1."""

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

from .api import APIError, AuthenticationError, QuotaExceededError, YouTubeClient
from .config import (
    QuotaConfig,
    SchedulerConfig,
    load_compliance_config,
    load_quota_config,
    load_scheduler_config,
)
from .db import (
    DatabaseIsolationError,
    acquire_lock,
    assert_db_mode,
    connect,
    get_active_lock,
    get_db_meta,
    prune,
    release_lock,
    set_db_meta,
    utcnow,
)
from .discovery_config import (
    DiscoveryConfig,
    load_discovery_config,
    record_discovery_rotation,
    select_rotated_discovery_tasks,
)
from .health import COLLECTION_LOCK_NAME, SCHEDULER_INSTANCE_LOCK, get_collection_health
from .ingest import discover_detailed, refresh_detailed
from .quota import (
    QuotaTracker,
    estimate_refresh_quota,
    get_quota_pause_state,
    mark_quota_exhausted,
)

logger = logging.getLogger("signal.scheduler")


class SchedulerInstanceError(RuntimeError):
    """Raised when another scheduler instance is already active on the same database."""


def _structured_log(level: int, event: str, **fields: Any) -> None:
    payload = {"event": event, "timestamp": utcnow(), **fields}
    logger.log(level, json.dumps(payload, default=str))


def recover_interrupted_runs(conn: sqlite3.Connection, *, now: datetime | None = None) -> int:
    """Mark orphaned 'running' collection_runs as failed when no active lock holds them."""
    ref_now = now or datetime.now(timezone.utc)
    if get_active_lock(conn, COLLECTION_LOCK_NAME, now=ref_now) is not None:
        return 0
    with conn:
        cur = conn.execute(
            """
            UPDATE collection_runs
            SET status = 'failed',
                finished_at = COALESCE(finished_at, ?),
                message = COALESCE(message, '') || ' (Recovered: previous run was interrupted.)'
            WHERE status = 'running'
            """,
            (ref_now.isoformat(),),
        )
        return cur.rowcount


def _update_scheduler_state(
    conn: sqlite3.Connection,
    job_name: str,
    *,
    status: str,
    interval_hours: float | None,
    last_run_at: str,
    last_success_at: str | None = None,
    last_error: str | None = None,
    next_run_override: str | None = None,
    now: datetime | None = None,
) -> None:
    ref_now = now or datetime.now(timezone.utc)
    next_run_at = next_run_override or (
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
    discovery_config: DiscoveryConfig | None = None,
    query: str | None = None,
    category: str | None = None,
    region: str | None = None,
    pages: int | None = None,
    days: int | None = None,
    baseline_size: int | None = None,
    max_videos: int | None = None,
    english_only: bool | None = None,
) -> dict[str, Any]:
    """Execute a single locked collection run ('refresh', 'discover', or 'cleanup').

    Prevents overlapping runs via SQLite collection_locks, enforces live/demo DB isolation,
    logs structured metrics to collection_runs and api_quota_usage, and pauses gracefully
    when daily quota is exhausted.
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
        # Enforce live database isolation before acquiring locks or running live API jobs.
        if mode in ("refresh", "discover"):
            assert_db_mode(conn, "live", db_path=db_path)

        # Recover any orphaned 'running' entries from crashed previous runs.
        recover_interrupted_runs(conn, now=started_dt)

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

        # Respect active quota exhaustion pause for API-consuming jobs.
        if mode in ("refresh", "discover"):
            pause_state = get_quota_pause_state(conn, scope="all", now=started_dt)
            if pause_state["paused"]:
                msg = (
                    f"Paused {mode} run until {pause_state['paused_until_utc']}: "
                    f"{pause_state['reason']}"
                )
                _update_scheduler_state(
                    conn,
                    mode,
                    status="paused",
                    interval_hours=(
                        sched_cfg.refresh_interval_hours
                        if mode == "refresh"
                        else sched_cfg.discover_interval_hours
                    ),
                    last_run_at=started_at,
                    last_error=pause_state["reason"],
                    next_run_override=pause_state["paused_until_utc"],
                    now=started_dt,
                )
                _structured_log(logging.WARNING, "collection_paused_quota", mode=mode, message=msg)
                return {
                    "mode": mode,
                    "status": "paused",
                    "quota_exhausted": True,
                    "paused_until_utc": pause_state["paused_until_utc"],
                    "message": msg,
                }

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
        new_videos_discovered = 0
        videos_refreshed = 0
        lang_accepted = 0
        lang_rejected = 0
        lang_unverified = 0
        status = "completed"
        quota_exhausted_hit = False
        next_run_override: str | None = None

        if mode == "refresh":
            result = refresh_detailed(
                client,
                conn,
                max_videos=max_videos if max_videos is not None else sched_cfg.max_refresh_videos,
                prioritize=True,
            )
            videos_updated = result["videos_updated"]
            videos_refreshed = result["videos_updated"]
            channels_updated = result["channels_updated"]
            snapshots_added = result["snapshots_added"]
            records_processed = result["videos_updated"] + result["channels_updated"]
            errors.extend(result["warnings"])
            if result["truncated_by_quota"]:
                quota_exhausted_hit = True
                status = "partial"
                next_run_override = mark_quota_exhausted(
                    conn,
                    "; ".join(result["warnings"]) or "Daily quota budget reached during refresh.",
                    scope="all",
                    now=started_dt,
                )
                msg = (
                    f"Partially refreshed {videos_updated}/{result['total_candidates']} videos "
                    f"(paused until {next_run_override})."
                )
            else:
                removed = result.get("removed_unavailable_videos", 0)
                removed_note = f" Removed {removed} unavailable videos." if removed else ""
                msg = f"Refreshed {videos_updated} videos across {channels_updated} channels.{removed_note}"
            interval_hrs = sched_cfg.refresh_interval_hours

        elif mode == "discover":
            eff_region = (region or sched_cfg.discover_region).upper()
            eff_pages = pages if pages is not None else sched_cfg.discover_pages
            eff_days = days if days is not None else sched_cfg.discover_days
            eff_baseline = (
                baseline_size if baseline_size is not None else sched_cfg.discover_baseline_size
            )
            eff_english = (
                english_only if english_only is not None else sched_cfg.english_only
            )
            eff_screen = sched_cfg.allow_unverified_screening

            # Reserve sufficient general quota for refreshing already-tracked videos first.
            refresh_est = estimate_refresh_quota(conn, max_videos=sched_cfg.max_refresh_videos)
            refresh_reserve = refresh_est["estimated_general_units"]

            total_found = 0
            total_saved = 0
            total_new = 0
            total_snaps = 0
            groups_run: list[str] = []

            use_curated = (
                not query
                and not category
                and not sched_cfg.discover_queries
                and not sched_cfg.discover_categories
                and (discovery_config is not None or sched_cfg.use_discovery_config)
            )

            if use_curated:
                d_cfg = discovery_config or load_discovery_config()
                eff_english = english_only if english_only is not None else d_cfg.english_only
                eff_screen = d_cfg.allow_unverified_screening
                eff_baseline = (
                    baseline_size if baseline_size is not None else d_cfg.baseline_size
                )
                # Compute remaining search budget so rotation stays within quota
                usage_now = tracker.get_daily_usage()
                remaining_search = max(
                    0, q_cfg.soft_limit_search - int(usage_now["search_calls_used"])
                )
                tasks = select_rotated_discovery_tasks(
                    conn,
                    d_cfg,
                    now=started_dt,
                    max_search_tasks=remaining_search,
                )
                groups_by_id = {g.id: g for g in d_cfg.groups}
                for task in tasks:
                    can_go, budget_reason = tracker.can_spend_for_discovery(
                        needed_general_units=2,
                        needed_search_calls=task.pages if task.is_search else 0,
                        refresh_reserve_units=refresh_reserve,
                    )
                    if not can_go:
                        errors.append(budget_reason or "Discovery paused to protect refresh quota.")
                        quota_exhausted_hit = True
                        status = "partial" if total_saved > 0 else "paused"
                        break
                    try:
                        d_res = discover_detailed(
                            client,
                            conn,
                            query=task.query,
                            category=task.category_id,
                            region=region.upper() if region else task.region,
                            pages=pages if pages is not None else task.pages,
                            max_results=task.max_results,
                            order=task.order if task.is_search else "relevance",
                            days=days if days is not None else task.published_within_days,
                            baseline_size=eff_baseline,
                            english_only=eff_english,
                            allow_unverified_screening=eff_screen,
                            group_id=task.group_id,
                            method=task.method,
                            source_override=task.provenance_source,
                        )
                        total_found += d_res["discovered_unique"]
                        total_saved += d_res["videos_saved"]
                        total_new += d_res["new_videos_inserted"]
                        total_snaps += d_res["snapshots_added"]
                        ls = d_res["language_stats"]
                        lang_accepted += ls["accepted"]
                        lang_rejected += ls["rejected"]
                        lang_unverified += ls["unverified"]
                        errors.extend(d_res["warnings"])
                        groups_run.append(task.group_id)

                        grp = groups_by_id.get(task.group_id)
                        record_discovery_rotation(
                            conn,
                            task,
                            keyword_count=len(grp.keywords) if grp and grp.keywords else 1,
                            method_count=len(grp.methods) if grp and grp.methods else 1,
                            now=started_dt,
                        )
                        if d_res["quota_exhausted"]:
                            quota_exhausted_hit = True
                            status = "partial" if total_saved > 0 else "failed"
                            break
                    except QuotaExceededError as exc:
                        errors.append(str(exc))
                        quota_exhausted_hit = True
                        status = "partial" if total_saved > 0 else "failed"
                        next_run_override = mark_quota_exhausted(
                            conn, str(exc), scope="all", now=started_dt
                        )
                        break
            else:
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

                for t_query, t_cat in targets:
                    try:
                        d_res = discover_detailed(
                            client,
                            conn,
                            query=t_query,
                            category=t_cat,
                            region=eff_region,
                            pages=eff_pages,
                            days=eff_days,
                            baseline_size=eff_baseline,
                            english_only=eff_english,
                            allow_unverified_screening=eff_screen,
                        )
                        total_found += d_res["discovered_unique"]
                        total_saved += d_res["videos_saved"]
                        total_new += d_res["new_videos_inserted"]
                        total_snaps += d_res["snapshots_added"]
                        ls = d_res["language_stats"]
                        lang_accepted += ls["accepted"]
                        lang_rejected += ls["rejected"]
                        lang_unverified += ls["unverified"]
                        errors.extend(d_res["warnings"])
                        if d_res["quota_exhausted"]:
                            quota_exhausted_hit = True
                            status = "partial" if total_saved > 0 else "failed"
                            break
                    except QuotaExceededError as exc:
                        errors.append(str(exc))
                        quota_exhausted_hit = True
                        status = "partial" if total_saved > 0 else "failed"
                        next_run_override = mark_quota_exhausted(
                            conn, str(exc), scope="all", now=started_dt
                        )
                        break

            videos_updated = total_saved
            new_videos_discovered = total_new
            channels_updated = int(conn.execute("SELECT COUNT(*) FROM channels").fetchone()[0])
            records_processed = total_saved
            snapshots_added = total_snaps
            group_note = f" across groups [{', '.join(groups_run)}]" if groups_run else ""
            msg = (
                f"Discovered {total_found} unique videos ({total_new} new){group_note}; "
                f"saved {total_saved} videos incl. baselines."
            )
            interval_hrs = sched_cfg.discover_interval_hours
        else:
            raise ValueError(f"Unsupported collection mode: {mode}")

        finished_dt = datetime.now(timezone.utc)
        duration = round((finished_dt - started_dt).total_seconds(), 3)

        if status in ("completed", "partial") and get_db_meta(conn, "first_live_collection_at") is None:
            set_db_meta(conn, "first_live_collection_at", finished_dt.isoformat())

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
                    new_videos_discovered = ?,
                    videos_refreshed = ?,
                    language_accepted_count = ?,
                    language_rejected_count = ?,
                    language_unverified_count = ?,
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
                    new_videos_discovered,
                    videos_refreshed,
                    lang_accepted,
                    lang_rejected,
                    lang_unverified,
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
            next_run_override=next_run_override,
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
            new_videos_discovered=new_videos_discovered,
            language_accepted=lang_accepted,
            language_rejected=lang_rejected,
            language_unverified=lang_unverified,
            estimated_quota_units=tracker.run_units,
            search_calls_used=tracker.run_search_calls,
        )

        return {
            "run_id": run_id,
            "mode": mode,
            "status": status,
            "duration_seconds": duration,
            "videos_updated": videos_updated,
            "new_videos_discovered": new_videos_discovered,
            "videos_refreshed": videos_refreshed,
            "channels_updated": channels_updated,
            "snapshots_added": snapshots_added,
            "records_processed": records_processed,
            "language_filter": {
                "accepted": lang_accepted,
                "rejected": lang_rejected,
                "unverified": lang_unverified,
            },
            "estimated_quota_units": tracker.run_units,
            "search_calls_used": tracker.run_search_calls,
            "quota_exhausted": quota_exhausted_hit,
            "api_calls": dict(client.calls),
            "errors": errors,
            "message": msg,
        }

    except (APIError, DatabaseIsolationError, sqlite3.Error, OSError, ValueError) as exc:
        finished_dt = datetime.now(timezone.utc)
        duration = round((finished_dt - started_dt).total_seconds(), 3)
        err_msg = str(exc)
        err_category = getattr(exc, "category", type(exc).__name__)
        next_override = None
        if isinstance(exc, QuotaExceededError):
            next_override = mark_quota_exhausted(conn, err_msg, scope="all", now=finished_dt)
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
        if not isinstance(exc, DatabaseIsolationError):
            _update_scheduler_state(
                conn,
                mode,
                status="failed",
                interval_hours=interval_hrs,
                last_run_at=started_at,
                last_error=err_msg,
                next_run_override=next_override,
                now=finished_dt,
            )
        _structured_log(
            logging.ERROR,
            "collection_failed",
            run_id=run_id,
            mode=mode,
            error_category=err_category,
            duration_seconds=duration,
            error=err_msg,
        )
        return {
            "run_id": run_id,
            "mode": mode,
            "status": "failed",
            "error_category": err_category,
            "authentication_failed": isinstance(exc, AuthenticationError),
            "quota_exhausted": isinstance(exc, QuotaExceededError),
            "duration_seconds": duration,
            "message": err_msg,
            "errors": [err_msg],
        }
    finally:
        if lock_acquired:
            release_lock(conn, COLLECTION_LOCK_NAME, owner=owner)
        conn.close()


class CollectionScheduler:
    """Lightweight standalone scheduler loop for recurring Signal collection jobs.

    Enforces a single active scheduler instance per live database via SQLite heartbeat lock.
    """

    def __init__(
        self,
        db_path: str | Path,
        *,
        config: SchedulerConfig | None = None,
        quota_config: QuotaConfig | None = None,
        discovery_config: DiscoveryConfig | None = None,
        client_factory: Callable[..., YouTubeClient] | None = None,
        api_key: str | None = None,
    ):
        self.db_path = Path(db_path)
        self.config = config or load_scheduler_config()
        self.quota_config = quota_config or load_quota_config()
        self.discovery_config = discovery_config
        self.client_factory = client_factory
        self.api_key = api_key
        self._instance_owner = f"scheduler:{os.getpid()}:{uuid.uuid4().hex[:8]}"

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
        """Check all scheduled jobs and run any that are currently due.

        Runs cleanup -> refresh -> discover so tracked video refresh always executes before
        spending remaining quota on new discovery.
        """
        ref_now = now or datetime.now(timezone.utc)
        conn = connect(self.db_path, prune_expired=False)
        try:
            assert_db_mode(conn, "live", db_path=self.db_path)
            recover_interrupted_runs(conn, now=ref_now)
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
                discovery_config=self.discovery_config,
            )
            results.append(res)
        return results

    def _acquire_instance_lock(self, ttl_seconds: int) -> bool:
        conn = connect(self.db_path, prune_expired=False)
        try:
            assert_db_mode(conn, "live", db_path=self.db_path)
            return acquire_lock(
                conn,
                SCHEDULER_INSTANCE_LOCK,
                self._instance_owner,
                ttl_seconds=ttl_seconds,
            )
        finally:
            conn.close()

    def _renew_instance_lock(self, ttl_seconds: int) -> None:
        conn = connect(self.db_path, prune_expired=False)
        try:
            expires_iso = (datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)).isoformat()
            with conn:
                conn.execute(
                    "UPDATE collection_locks SET expires_at = ? WHERE lock_name = ? AND owner = ?",
                    (expires_iso, SCHEDULER_INSTANCE_LOCK, self._instance_owner),
                )
        finally:
            conn.close()

    def _release_instance_lock(self) -> None:
        conn = connect(self.db_path, prune_expired=False)
        try:
            release_lock(conn, SCHEDULER_INSTANCE_LOCK, owner=self._instance_owner)
        finally:
            conn.close()

    def run_forever(
        self,
        *,
        poll_seconds: float = 60.0,
        stop_event: threading.Event | None = None,
    ) -> None:
        """Run the scheduler loop continuously until interrupted or stop_event is set.

        Enforces single active scheduler instance per live database.
        """
        lock_ttl = max(120, int(poll_seconds * 3))
        if not self._acquire_instance_lock(lock_ttl):
            conn = connect(self.db_path, prune_expired=False)
            try:
                active = get_active_lock(conn, SCHEDULER_INSTANCE_LOCK)
            finally:
                conn.close()
            raise SchedulerInstanceError(
                f"Another Signal scheduler instance is already active on {self.db_path} "
                f"(owner={active['owner'] if active else 'unknown'}). "
                "Stop the existing scheduler before starting another."
            )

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

        try:
            while not stopper.is_set():
                try:
                    self._renew_instance_lock(lock_ttl)
                    self.run_pending_once()
                except Exception as exc:  # pragma: no cover - defensive top-level guard
                    _structured_log(logging.ERROR, "scheduler_loop_error", error=str(exc))
                stopper.wait(timeout=poll_seconds)
        finally:
            self._release_instance_lock()
            _structured_log(logging.INFO, "scheduler_stopped")


def get_scheduler_status(
    conn: sqlite3.Connection,
    *,
    config: SchedulerConfig | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return scheduler job states, active lock, data freshness, recent runs, and V4.1 health."""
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
               new_videos_discovered, videos_refreshed,
               language_accepted_count, language_rejected_count, language_unverified_count,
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
                "new_videos_discovered": r["new_videos_discovered"] or 0,
                "videos_refreshed": r["videos_refreshed"] or 0,
                "language_accepted_count": r["language_accepted_count"] or 0,
                "language_rejected_count": r["language_rejected_count"] or 0,
                "language_unverified_count": r["language_unverified_count"] or 0,
                "message": r["message"],
                "api_calls": api_calls,
                "errors": errors,
                "estimated_quota_units": r["estimated_quota_units"] or 0,
                "search_calls_used": r["search_calls_used"] or 0,
                "trigger_source": r["trigger_source"] or "manual",
            }
        )

    health = get_collection_health(conn, db_path=db_path, scheduler_config=cfg, now=now)

    return {
        "active_lock": health["active_collection_lock"],
        "active_scheduler_instance": health["active_scheduler_instance"],
        "last_successful_collection_at": health["last_successful_collection_at"],
        "last_successful_run_type": health["last_successful_run_type"],
        "next_scheduled_collection_at": health["next_scheduled_collection_at"],
        "jobs": jobs,
        "recent_runs": runs,
        "counts": health["counts"],
        "freshness": {
            "first_observed_at": health["readiness"]["first_observed_at"],
            "last_observed_at": health["readiness"]["last_observed_at"],
            "hours_since_last_observation": health["hours_since_last_refresh"],
            "stale_threshold_hours": cfg.stale_data_hours,
            "is_stale": health["is_stale"],
        },
        "health": health,
        "readiness": health["readiness"],
        "scheduler_config": cfg.to_dict(),
    }
