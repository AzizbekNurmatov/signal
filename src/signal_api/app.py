"""FastAPI application for Signal V3 local research & historical trend dashboard."""

from __future__ import annotations

import argparse
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from yt_analytics.db import connect, get_db_mode
from yt_analytics.discovery_config import load_discovery_config
from yt_analytics.health import get_collection_health

from .config import resolve_db_path
from .niche_radar_service import (
    NicheAnalysisManager,
    get_niche_detail,
    get_niche_history,
    get_niche_patterns,
    get_niche_radar_overview,
    get_niche_videos,
    query_niche_radar_niches,
    update_niche_label,
)
from .service import (
    RefreshManager,
    add_channel_to_watchlist,
    add_video_to_watchlist,
    export_channels_csv,
    export_videos_csv,
    get_channel_detail,
    get_filters,
    get_niche_trends,
    get_overview,
    get_quota_status,
    get_video_detail,
    get_video_history,
    get_watchlist,
    query_breakouts,
    query_channels,
    query_trends,
    query_videos,
    remove_channel_from_watchlist,
    remove_video_from_watchlist,
)


class WatchlistPayload(BaseModel):
    notes: str = ""


class NicheRenamePayload(BaseModel):
    custom_label: str | None = None


class NicheAnalyzePayload(BaseModel):
    force_recompute: bool = False


class CollectionRunPayload(BaseModel):
    mode: str = "refresh"


def create_app(
    db_path: str | Path | None = None,
    client_factory=None,
    *,
    allow_derived_metrics: bool | None = None,
) -> FastAPI:
    resolved_db = resolve_db_path(db_path)
    refresh_manager = RefreshManager(resolved_db, client_factory=client_factory)
    niche_manager = NicheAnalysisManager(
        resolved_db, allow_derived_metrics=allow_derived_metrics
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # Ensure schema + V3 migrations exist and apply retention policy on startup.
        conn = connect(resolved_db, prune_expired=True)
        conn.close()
        yield

    app = FastAPI(
        title="Signal YouTube Research API",
        version="4.1.0",
        description="Local FastAPI backend serving Signal V4.1 live data collection, historical analytics, trends, and Niche Radar.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.db_path = resolved_db
    app.state.refresh_manager = refresh_manager
    app.state.niche_manager = niche_manager

    def _open_read():
        return connect(resolved_db, prune_expired=False)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        conn = _open_read()
        try:
            videos = int(conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0])
            channels = int(conn.execute("SELECT COUNT(*) FROM channels").fetchone()[0])
            snapshots = int(conn.execute("SELECT COUNT(*) FROM video_snapshots").fetchone()[0])
            return {
                "status": "ok",
                "version": "4.1.0",
                "operating_mode": get_db_mode(conn, db_path=resolved_db),
                "database": resolved_db.name,
                "videos": videos,
                "channels": channels,
                "snapshots": snapshots,
            }
        finally:
            conn.close()

    @app.get("/api/overview")
    def overview() -> dict[str, Any]:
        conn = _open_read()
        try:
            return get_overview(conn, resolved_db, allow_derived_metrics=allow_derived_metrics)
        finally:
            conn.close()

    @app.get("/api/filters")
    def filters() -> dict[str, Any]:
        conn = _open_read()
        try:
            return get_filters(conn, resolved_db)
        finally:
            conn.close()

    @app.get("/api/videos")
    def list_videos(
        scope: str = Query("discovered", pattern="^(discovered|all)$"),
        view: str = Query("all", pattern="^(all|trending|breakout)$"),
        q: str | None = Query(None),
        category_id: str | None = Query(None),
        duration_bucket: str | None = Query(None),
        date_from: str | None = Query(None),
        date_to: str | None = Query(None),
        days: int | None = Query(None, ge=1, le=3650),
        channel_id: str | None = Query(None),
        watchlisted: bool | None = Query(None),
        min_crp: float | None = Query(None, ge=0),
        trend_classification: str | None = Query(None),
        small_channels_only: bool = Query(False),
        sort_by: str | None = Query(None),
        sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
        page: int = Query(1, ge=1),
        page_size: int = Query(25, ge=1, le=200),
    ) -> dict[str, Any]:
        conn = _open_read()
        try:
            return query_videos(
                conn,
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
                sort_by=sort_by,
                sort_dir=sort_dir,
                page=page,
                page_size=page_size,
                allow_derived_metrics=allow_derived_metrics,
            )
        finally:
            conn.close()

    @app.get("/api/videos/{video_id}")
    def video_detail(video_id: str) -> dict[str, Any]:
        conn = _open_read()
        try:
            detail = get_video_detail(
                conn, video_id, allow_derived_metrics=allow_derived_metrics
            )
            if detail is None:
                raise HTTPException(status_code=404, detail="Video not found")
            return detail
        finally:
            conn.close()

    @app.get("/api/videos/{video_id}/history")
    def video_history(video_id: str) -> dict[str, Any]:
        conn = _open_read()
        try:
            history = get_video_history(
                conn, video_id, allow_derived_metrics=allow_derived_metrics
            )
            if history is None:
                raise HTTPException(status_code=404, detail="Video not found")
            return history
        finally:
            conn.close()

    # --- V3 Trend & Niche endpoints ---

    @app.get("/api/trends")
    def list_trends(
        classification: str = Query(
            "all",
            pattern="^(all|emerging|accelerating|sustained|declining|breakout|stable|insufficient_data|disabled_by_compliance)$",
        ),
        scope: str = Query("discovered", pattern="^(discovered|all)$"),
        q: str | None = Query(None),
        category_id: str | None = Query(None),
        duration_bucket: str | None = Query(None),
        days: int | None = Query(None, ge=1, le=3650),
        sort_by: str | None = Query(None),
        sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
        page: int = Query(1, ge=1),
        page_size: int = Query(25, ge=1, le=200),
    ) -> dict[str, Any]:
        conn = _open_read()
        try:
            return query_trends(
                conn,
                classification=classification,
                scope=scope,
                q=q,
                category_id=category_id,
                duration_bucket=duration_bucket,
                days=days,
                sort_by=sort_by,
                sort_dir=sort_dir,
                page=page,
                page_size=page_size,
                allow_derived_metrics=allow_derived_metrics,
            )
        finally:
            conn.close()

    @app.get("/api/trends/breakouts")
    def list_breakouts(
        scope: str = Query("discovered", pattern="^(discovered|all)$"),
        small_channels_only: bool = Query(False),
        min_crp: float | None = Query(None, ge=0),
        category_id: str | None = Query(None),
        duration_bucket: str | None = Query(None),
        q: str | None = Query(None),
        days: int | None = Query(None, ge=1, le=3650),
        sort_by: str = Query("channel_relative_performance"),
        sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
        page: int = Query(1, ge=1),
        page_size: int = Query(25, ge=1, le=200),
    ) -> dict[str, Any]:
        conn = _open_read()
        try:
            return query_breakouts(
                conn,
                scope=scope,
                small_channels_only=small_channels_only,
                min_crp=min_crp,
                category_id=category_id,
                duration_bucket=duration_bucket,
                q=q,
                days=days,
                sort_by=sort_by,
                sort_dir=sort_dir,
                page=page,
                page_size=page_size,
                allow_derived_metrics=allow_derived_metrics,
            )
        finally:
            conn.close()

    @app.get("/api/trends/niches")
    def niche_trends() -> dict[str, Any]:
        conn = _open_read()
        try:
            return get_niche_trends(conn, allow_derived_metrics=allow_derived_metrics)
        finally:
            conn.close()

    # --- Channel endpoints ---

    @app.get("/api/channels")
    def list_channels(
        q: str | None = Query(None),
        watchlisted: bool | None = Query(None),
        sort_by: str = Query("subscriber_count"),
        sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
        page: int = Query(1, ge=1),
        page_size: int = Query(25, ge=1, le=200),
    ) -> dict[str, Any]:
        conn = _open_read()
        try:
            return query_channels(
                conn,
                q=q,
                watchlisted=watchlisted,
                sort_by=sort_by,
                sort_dir=sort_dir,
                page=page,
                page_size=page_size,
                allow_derived_metrics=allow_derived_metrics,
            )
        finally:
            conn.close()

    @app.get("/api/channels/{channel_id}")
    def channel_detail(channel_id: str) -> dict[str, Any]:
        conn = _open_read()
        try:
            detail = get_channel_detail(
                conn, channel_id, allow_derived_metrics=allow_derived_metrics
            )
            if detail is None:
                raise HTTPException(status_code=404, detail="Channel not found")
            return detail
        finally:
            conn.close()

    # --- Watchlist endpoints ---

    @app.get("/api/watchlist")
    def watchlist() -> dict[str, Any]:
        conn = _open_read()
        try:
            return get_watchlist(conn, allow_derived_metrics=allow_derived_metrics)
        finally:
            conn.close()

    @app.put("/api/watchlist/videos/{video_id}")
    def put_watchlist_video(
        video_id: str, payload: WatchlistPayload | None = None
    ) -> dict[str, Any]:
        conn = _open_read()
        try:
            notes = payload.notes if payload else ""
            ok = add_video_to_watchlist(conn, video_id, notes=notes)
            if not ok:
                raise HTTPException(status_code=404, detail="Video not found")
            return {"video_id": video_id, "watchlisted": True, "notes": notes}
        finally:
            conn.close()

    @app.delete("/api/watchlist/videos/{video_id}")
    def delete_watchlist_video(video_id: str) -> dict[str, Any]:
        conn = _open_read()
        try:
            removed = remove_video_from_watchlist(conn, video_id)
            return {"video_id": video_id, "watchlisted": False, "removed": removed}
        finally:
            conn.close()

    @app.put("/api/watchlist/channels/{channel_id}")
    def put_watchlist_channel(
        channel_id: str, payload: WatchlistPayload | None = None
    ) -> dict[str, Any]:
        conn = _open_read()
        try:
            notes = payload.notes if payload else ""
            ok = add_channel_to_watchlist(conn, channel_id, notes=notes)
            if not ok:
                raise HTTPException(status_code=404, detail="Channel not found")
            return {"channel_id": channel_id, "watchlisted": True, "notes": notes}
        finally:
            conn.close()

    @app.delete("/api/watchlist/channels/{channel_id}")
    def delete_watchlist_channel(channel_id: str) -> dict[str, Any]:
        conn = _open_read()
        try:
            removed = remove_channel_from_watchlist(conn, channel_id)
            return {"channel_id": channel_id, "watchlisted": False, "removed": removed}
        finally:
            conn.close()

    # --- CSV export endpoints ---

    @app.get("/api/export/videos.csv")
    def export_videos(
        scope: str = Query("discovered", pattern="^(discovered|all)$"),
        view: str = Query("all", pattern="^(all|trending|breakout)$"),
        q: str | None = Query(None),
        category_id: str | None = Query(None),
        duration_bucket: str | None = Query(None),
        date_from: str | None = Query(None),
        date_to: str | None = Query(None),
        days: int | None = Query(None, ge=1, le=3650),
        channel_id: str | None = Query(None),
        watchlisted: bool | None = Query(None),
        min_crp: float | None = Query(None, ge=0),
        trend_classification: str | None = Query(None),
        sort_by: str | None = Query(None),
        sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
    ) -> PlainTextResponse:
        conn = _open_read()
        try:
            content = export_videos_csv(
                conn,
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
                sort_by=sort_by,
                sort_dir=sort_dir,
                allow_derived_metrics=allow_derived_metrics,
            )
            return PlainTextResponse(
                content=content,
                media_type="text/csv",
                headers={"Content-Disposition": 'attachment; filename="signal_videos.csv"'},
            )
        finally:
            conn.close()

    @app.get("/api/export/channels.csv")
    def export_channels(
        q: str | None = Query(None),
        watchlisted: bool | None = Query(None),
        sort_by: str = Query("subscriber_count"),
        sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
    ) -> PlainTextResponse:
        conn = _open_read()
        try:
            content = export_channels_csv(
                conn,
                q=q,
                watchlisted=watchlisted,
                sort_by=sort_by,
                sort_dir=sort_dir,
                allow_derived_metrics=allow_derived_metrics,
            )
            return PlainTextResponse(
                content=content,
                media_type="text/csv",
                headers={"Content-Disposition": 'attachment; filename="signal_channels.csv"'},
            )
        finally:
            conn.close()

    # --- Collection monitoring, quota, and manual refresh endpoints ---

    @app.get("/api/refresh/status")
    def refresh_status() -> dict[str, Any]:
        conn = _open_read()
        try:
            return refresh_manager.get_status(conn)
        finally:
            conn.close()

    @app.post("/api/refresh")
    def trigger_refresh() -> dict[str, Any]:
        return refresh_manager.trigger_refresh(synchronous=False)

    @app.get("/api/collection/status")
    def collection_status() -> dict[str, Any]:
        conn = _open_read()
        try:
            return refresh_manager.get_collection_monitoring(conn)
        finally:
            conn.close()

    @app.get("/api/collection/health")
    def collection_health() -> dict[str, Any]:
        conn = _open_read()
        try:
            return get_collection_health(conn, db_path=resolved_db)
        finally:
            conn.close()

    @app.post("/api/collection/run")
    def trigger_collection_run(
        payload: CollectionRunPayload | None = None,
    ) -> dict[str, Any]:
        mode = payload.mode if payload else "refresh"
        return refresh_manager.trigger_collection(mode=mode, synchronous=False)

    @app.get("/api/discovery/config")
    def discovery_config() -> dict[str, Any]:
        return load_discovery_config().to_dict()

    @app.post("/api/collection/cleanup")
    def trigger_cleanup() -> dict[str, Any]:
        return refresh_manager.trigger_cleanup()

    @app.get("/api/quota")
    def quota_status() -> dict[str, Any]:
        conn = _open_read()
        try:
            return get_quota_status(conn)
        finally:
            conn.close()

    # --- V4 Niche Radar endpoints ---

    @app.get("/api/niche-radar/overview")
    def niche_radar_overview(
        content_type: str = Query("all", pattern="^(all|long_form|short_form)$"),
    ) -> dict[str, Any]:
        conn = _open_read()
        try:
            return get_niche_radar_overview(
                conn,
                resolved_db,
                content_type=content_type,
                allow_derived_metrics=allow_derived_metrics,
            )
        finally:
            conn.close()

    @app.get("/api/niche-radar/niches")
    def niche_radar_list(
        q: str | None = Query(None),
        broad_category: str | None = Query(None),
        content_type: str = Query("long_form", pattern="^(all|long_form|short_form)$"),
        days: int | None = Query(None, ge=1, le=3650),
        min_confidence: str | None = Query(None, pattern="^(all|high|moderate|low|insufficient)$"),
        include_insufficient: bool = Query(True),
        sort_by: str = Query("opportunity_score"),
        sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
        page: int = Query(1, ge=1),
        page_size: int = Query(25, ge=1, le=200),
    ) -> dict[str, Any]:
        conn = _open_read()
        try:
            return query_niche_radar_niches(
                conn,
                q=q,
                broad_category=broad_category,
                content_type=content_type,
                days=days,
                min_confidence=None if min_confidence == "all" else min_confidence,
                include_insufficient=include_insufficient,
                sort_by=sort_by,
                sort_dir=sort_dir,
                page=page,
                page_size=page_size,
                allow_derived_metrics=allow_derived_metrics,
            )
        finally:
            conn.close()

    @app.get("/api/niche-radar/niches/{niche_id}")
    def niche_radar_detail(niche_id: str) -> dict[str, Any]:
        conn = _open_read()
        try:
            detail = get_niche_detail(
                conn, niche_id, allow_derived_metrics=allow_derived_metrics
            )
            if detail is None:
                raise HTTPException(status_code=404, detail="Niche not found")
            return detail
        finally:
            conn.close()

    @app.get("/api/niche-radar/niches/{niche_id}/history")
    def niche_radar_history(niche_id: str) -> dict[str, Any]:
        conn = _open_read()
        try:
            history = get_niche_history(conn, niche_id)
            if history is None:
                raise HTTPException(status_code=404, detail="Niche not found")
            return history
        finally:
            conn.close()

    @app.get("/api/niche-radar/niches/{niche_id}/videos")
    def niche_radar_videos(
        niche_id: str,
        small_creators_only: bool = Query(False),
        breakouts_only: bool = Query(False),
        sort_by: str = Query("view_count"),
        sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
        limit: int = Query(50, ge=1, le=200),
    ) -> dict[str, Any]:
        conn = _open_read()
        try:
            res = get_niche_videos(
                conn,
                niche_id,
                small_creators_only=small_creators_only,
                breakouts_only=breakouts_only,
                sort_by=sort_by,
                sort_dir=sort_dir,
                limit=limit,
                allow_derived_metrics=allow_derived_metrics,
            )
            if res is None:
                raise HTTPException(status_code=404, detail="Niche not found")
            return res
        finally:
            conn.close()

    @app.get("/api/niche-radar/niches/{niche_id}/patterns")
    def niche_radar_patterns(niche_id: str) -> dict[str, Any]:
        conn = _open_read()
        try:
            res = get_niche_patterns(conn, niche_id)
            if res is None:
                raise HTTPException(status_code=404, detail="Niche not found")
            return res
        finally:
            conn.close()

    @app.patch("/api/niche-radar/niches/{niche_id}")
    def niche_radar_rename(niche_id: str, payload: NicheRenamePayload) -> dict[str, Any]:
        conn = _open_read()
        try:
            updated = update_niche_label(conn, niche_id, payload.custom_label)
            if updated is None:
                raise HTTPException(status_code=404, detail="Niche not found")
            return updated
        finally:
            conn.close()

    @app.post("/api/niche-radar/analyze")
    def niche_radar_trigger_analyze(
        payload: NicheAnalyzePayload | None = None,
    ) -> dict[str, Any]:
        force = payload.force_recompute if payload else False
        return niche_manager.trigger(force_recompute=force, synchronous=False)

    @app.get("/api/niche-radar/status")
    def niche_radar_status() -> dict[str, Any]:
        conn = _open_read()
        try:
            return niche_manager.get_status(conn)
        finally:
            conn.close()

    return app


app = create_app()


def run() -> None:
    parser = argparse.ArgumentParser(description="Run the Signal V3 local FastAPI server")
    parser.add_argument("--db", help="Optional SQLite database path override")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--allow-derived-metrics",
        action="store_true",
        default=None,
        help="Explicitly enable derived analytics (for synthetic fixtures or approved projects)",
    )
    args = parser.parse_args()
    target_app = (
        create_app(db_path=args.db, allow_derived_metrics=args.allow_derived_metrics)
        if (args.db or args.allow_derived_metrics is not None)
        else app
    )
    uvicorn.run(target_app, host=args.host, port=args.port)
