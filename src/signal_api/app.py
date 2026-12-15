"""FastAPI application for Signal V2 local research dashboard."""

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

from yt_analytics.db import connect

from .config import resolve_db_path
from .service import (
    RefreshManager,
    add_channel_to_watchlist,
    add_video_to_watchlist,
    export_channels_csv,
    export_videos_csv,
    get_channel_detail,
    get_filters,
    get_overview,
    get_video_detail,
    get_watchlist,
    query_channels,
    query_videos,
    remove_channel_from_watchlist,
    remove_video_from_watchlist,
)


class WatchlistPayload(BaseModel):
    notes: str = ""


def create_app(db_path: str | Path | None = None, client_factory=None) -> FastAPI:
    resolved_db = resolve_db_path(db_path)
    refresh_manager = RefreshManager(resolved_db, client_factory=client_factory)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # Ensure schema exists and apply V1 30-day retention policy on startup.
        conn = connect(resolved_db, prune_expired=True)
        conn.close()
        yield

    app = FastAPI(
        title="Signal YouTube Research API",
        version="2.0.0",
        description="Local FastAPI backend serving V1 SQLite data and derived analytics.",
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

    def _open_read():
        return connect(resolved_db, prune_expired=False)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        conn = _open_read()
        try:
            videos = int(conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0])
            channels = int(conn.execute("SELECT COUNT(*) FROM channels").fetchone()[0])
            return {
                "status": "ok",
                "database": resolved_db.name,
                "videos": videos,
                "channels": channels,
            }
        finally:
            conn.close()

    @app.get("/api/overview")
    def overview() -> dict[str, Any]:
        conn = _open_read()
        try:
            return get_overview(conn, resolved_db)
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
                sort_by=sort_by,
                sort_dir=sort_dir,
                page=page,
                page_size=page_size,
            )
        finally:
            conn.close()

    @app.get("/api/videos/{video_id}")
    def video_detail(video_id: str) -> dict[str, Any]:
        conn = _open_read()
        try:
            detail = get_video_detail(conn, video_id)
            if detail is None:
                raise HTTPException(status_code=404, detail="Video not found")
            return detail
        finally:
            conn.close()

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
            )
        finally:
            conn.close()

    @app.get("/api/channels/{channel_id}")
    def channel_detail(channel_id: str) -> dict[str, Any]:
        conn = _open_read()
        try:
            detail = get_channel_detail(conn, channel_id)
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
            return get_watchlist(conn)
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
                sort_by=sort_by,
                sort_dir=sort_dir,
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
            )
            return PlainTextResponse(
                content=content,
                media_type="text/csv",
                headers={"Content-Disposition": 'attachment; filename="signal_channels.csv"'},
            )
        finally:
            conn.close()

    # --- Manual refresh endpoints ---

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

    return app


app = create_app()


def run() -> None:
    parser = argparse.ArgumentParser(description="Run the Signal V2 local FastAPI server")
    parser.add_argument("--db", help="Optional SQLite database path override")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    target_app = create_app(db_path=args.db) if args.db else app
    uvicorn.run(target_app, host=args.host, port=args.port)
