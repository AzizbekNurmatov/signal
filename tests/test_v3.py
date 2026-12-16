"""Comprehensive V3 test suite: migrations, historical math, trends, scheduler, quota, compliance, API."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from signal_api.app import create_app
from yt_analytics.analytics import load_metrics
from yt_analytics.api import QuotaExceededError, YouTubeClient
from yt_analytics.config import ComplianceConfig, QuotaConfig, SchedulerConfig
from yt_analytics.db import acquire_lock, connect, get_active_lock, prune, release_lock, save
from yt_analytics.demo import seed_v3_trajectories
from yt_analytics.ingest import prioritized_video_ids, refresh_detailed
from yt_analytics.quota import QuotaTracker, get_quota_report
from yt_analytics.scheduler import COLLECTION_LOCK_NAME, CollectionScheduler, run_collection


def _make_video(
    vid: str,
    *,
    cid: str = "ch1",
    views: int | None = 1000,
    likes: int | None = 50,
    comments: int | None = 10,
    published: str | None = None,
    duration: str = "PT8M",
    category: str = "28",
):
    stats = {}
    if views is not None:
        stats["viewCount"] = str(views)
    if likes is not None:
        stats["likeCount"] = str(likes)
    if comments is not None:
        stats["commentCount"] = str(comments)
    return {
        "id": vid,
        "snippet": {
            "channelId": cid,
            "title": f"SYNTHETIC {vid}",
            "categoryId": category,
            "publishedAt": published
            or (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat(),
            "liveBroadcastContent": "none",
        },
        "statistics": stats,
        "contentDetails": {"duration": duration},
    }


def _make_channel(cid: str = "ch1", subs: int | None = 20000, hidden: bool = False):
    stats = {"hiddenSubscriberCount": hidden, "viewCount": "500000", "videoCount": "20"}
    if subs is not None:
        stats["subscriberCount"] = str(subs)
    return {
        "id": cid,
        "snippet": {"title": f"SYNTHETIC Channel {cid}"},
        "statistics": stats,
        "contentDetails": {"relatedPlaylists": {"uploads": f"UU_{cid}"}},
    }


def _mock_response(payload, status=200):
    m = Mock(status_code=status, ok=status < 400)
    m.json.return_value = payload
    return m


# --- 1. Additive Migration & Data Preservation ---


def test_v2_to_v3_additive_migration_preserves_existing_data(tmp_path):
    db_path = tmp_path / "legacy_v2.sqlite"
    # Create a legacy V2 database without V3 columns or tables
    raw = sqlite3.connect(db_path)
    raw.executescript(
        """
        CREATE TABLE channels (
            id TEXT PRIMARY KEY, title TEXT NOT NULL, uploads_playlist TEXT,
            subscriber_count INTEGER, hidden_subscribers INTEGER NOT NULL,
            view_count INTEGER, video_count INTEGER, fetched_at TEXT NOT NULL
        );
        CREATE TABLE videos (
            id TEXT PRIMARY KEY, channel_id TEXT NOT NULL, title TEXT NOT NULL,
            description TEXT, published_at TEXT NOT NULL, category_id TEXT,
            duration_seconds INTEGER, thumbnail_url TEXT, live_status TEXT,
            fetched_at TEXT NOT NULL
        );
        CREATE TABLE video_snapshots (
            video_id TEXT NOT NULL, observed_at TEXT NOT NULL,
            view_count INTEGER, like_count INTEGER, comment_count INTEGER,
            PRIMARY KEY(video_id, observed_at)
        );
        CREATE TABLE collection_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_type TEXT NOT NULL, status TEXT NOT NULL,
            started_at TEXT NOT NULL, finished_at TEXT,
            videos_updated INTEGER, channels_updated INTEGER,
            message TEXT, api_calls_json TEXT
        );
        """
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    raw.execute(
        "INSERT INTO channels VALUES ('c1','Legacy Ch','UU1',5000,0,100000,10,?)", (now_iso,)
    )
    raw.execute(
        "INSERT INTO videos VALUES ('v1','c1','Legacy Vid','',?,'28',300,NULL,'none',?)",
        (now_iso, now_iso),
    )
    raw.execute("INSERT INTO video_snapshots VALUES ('v1',?,1234,50,5)", (now_iso,))
    raw.execute(
        "INSERT INTO collection_runs (run_type, status, started_at, videos_updated) "
        "VALUES ('refresh','completed',?,1)",
        (now_iso,),
    )
    raw.commit()
    raw.close()

    # Open via V3 connect() -> applies additive migrations without losing rows
    conn = connect(db_path, prune_expired=False)
    try:
        assert conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 1
        assert conn.execute("SELECT view_count FROM video_snapshots WHERE video_id='v1'").fetchone()[0] == 1234
        assert conn.execute("SELECT COUNT(*) FROM collection_runs").fetchone()[0] == 1

        cols = {r["name"] for r in conn.execute("PRAGMA table_info(collection_runs)").fetchall()}
        assert {"duration_seconds", "records_processed", "snapshots_added", "estimated_quota_units", "search_calls_used"}.issubset(cols)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert {"api_quota_usage", "scheduler_state", "collection_locks"}.issubset(tables)
    finally:
        conn.close()


# --- 2. Historical Snapshot Immutability & Deduplication ---


def test_historical_snapshots_are_immutable_and_deduplicated(tmp_path):
    conn = connect(tmp_path / "snap.sqlite", prune_expired=False)
    try:
        t1 = (datetime.now(timezone.utc) - timedelta(hours=4)).isoformat()
        res1 = save(conn, [_make_video("v1", views=1000)], [_make_channel()], observed_at=t1)
        assert res1["video_snapshots_added"] == 1

        # Re-saving at the exact same timestamp with a different view count must NOT overwrite
        res2 = save(conn, [_make_video("v1", views=9999)], [_make_channel()], observed_at=t1)
        assert res2["video_snapshots_added"] == 0
        row = conn.execute(
            "SELECT view_count FROM video_snapshots WHERE video_id='v1' AND observed_at=?", (t1,)
        ).fetchone()
        assert row["view_count"] == 1000
    finally:
        conn.close()


# --- 3 & 4. Historical Math, Irregular Intervals, Edge Cases ---


def test_velocity_acceleration_24h_7d_and_irregular_intervals(tmp_path):
    conn = connect(tmp_path / "hist.sqlite", prune_expired=False)
    try:
        now = datetime.now(timezone.utc)
        pub = (now - timedelta(days=10)).isoformat()
        ch = _make_channel()
        # Irregular timestamps: -7d, -24h, -8h, -2h, 0h
        points = [
            (now - timedelta(days=7), 1000),
            (now - timedelta(hours=24), 5000),
            (now - timedelta(hours=8), 6600),  # 16h elapsed -> 100 VPH
            (now - timedelta(hours=2), 7800),  # 6h elapsed -> 200 VPH
            (now, 8800),                       # 2h elapsed -> 500 VPH
        ]
        for ts, views in points:
            save(conn, [_make_video("v1", views=views, published=pub)], [ch], observed_at=ts.isoformat())

        df = load_metrics(conn, allow_derived_metrics=True)
        row = df.iloc[0]
        assert row["snapshot_count"] == 5
        assert row["recent_velocity_vph"] == pytest.approx(500.0)
        assert row["previous_velocity_vph"] == pytest.approx(200.0)
        assert row["velocity_ratio"] == pytest.approx(2.5)
        # Midpoint elapsed between 6h and 2h intervals is 4h -> (500 - 200) / 4 = 75 VPH/hr
        assert row["view_acceleration"] == pytest.approx(75.0)
        assert row["views_gained_24h"] == pytest.approx(3800.0)
        assert row["growth_pct_24h"] == pytest.approx(76.0)
        assert row["views_gained_7d"] == pytest.approx(7800.0)
        assert row["growth_pct_7d"] == pytest.approx(780.0)
    finally:
        conn.close()


def test_irregular_missing_zero_negative_and_insufficient_data(tmp_path):
    conn = connect(tmp_path / "edge.sqlite", prune_expired=False)
    try:
        now = datetime.now(timezone.utc)
        ch = _make_channel(hidden=True)

        # v_single: only 1 snapshot
        save(conn, [_make_video("v_single", views=1000)], [ch], observed_at=now.isoformat())

        # v_zero: starts at 0 views -> growth_pct_latest must be NaN (no zero division)
        save(
            conn,
            [_make_video("v_zero", views=0)],
            [ch],
            observed_at=(now - timedelta(hours=4)).isoformat(),
        )
        save(conn, [_make_video("v_zero", views=200)], [ch], observed_at=now.isoformat())

        # v_neg: negative count correction -> velocity & gain must be NaN, classified insufficient_data
        save(
            conn,
            [_make_video("v_neg", views=1000)],
            [ch],
            observed_at=(now - timedelta(hours=4)).isoformat(),
        )
        save(conn, [_make_video("v_neg", views=950)], [ch], observed_at=now.isoformat())

        # v_missing_views: viewCount omitted
        save(
            conn,
            [_make_video("v_missing", views=None)],
            [ch],
            observed_at=(now - timedelta(hours=4)).isoformat(),
        )
        save(conn, [_make_video("v_missing", views=None)], [ch], observed_at=now.isoformat())

        df = load_metrics(conn, allow_derived_metrics=True).set_index("id")
        assert df.loc["v_single", "trend_classification"] == "insufficient_data"
        assert pd.isna(df.loc["v_single", "views_gained_24h"])
        assert pd.isna(df.loc["v_zero", "growth_pct_latest"])
        assert df.loc["v_zero", "recent_velocity_vph"] == pytest.approx(50.0)
        assert pd.isna(df.loc["v_neg", "recent_velocity_vph"])
        assert df.loc["v_neg", "trend_classification"] == "insufficient_data"
        assert pd.isna(df.loc["v_missing", "recent_velocity_vph"])
        assert df.loc["v_missing", "trend_classification"] == "insufficient_data"
        assert pd.isna(df.loc["v_single", "views_to_subscriber_ratio"])
    finally:
        conn.close()


# --- 5. Deterministic Trend Classification & Low-Volume Protection ---


def test_trend_classifications_on_synthetic_trajectories(tmp_path):
    conn = connect(tmp_path / "trends.sqlite", prune_expired=False)
    try:
        seed_v3_trajectories(conn)
        df = load_metrics(conn, allow_derived_metrics=True).set_index("id")

        assert df.loc["syn_breakout", "trend_classification"] == "breakout"
        assert bool(df.loc["syn_breakout", "is_small_channel_breakout"]) is True
        assert df.loc["syn_accelerating", "trend_classification"] == "accelerating"
        assert df.loc["syn_emerging", "trend_classification"] == "emerging"
        assert df.loc["syn_sustained", "trend_classification"] == "sustained"
        assert df.loc["syn_declining", "trend_classification"] == "declining"
        assert df.loc["syn_insufficient", "trend_classification"] == "insufficient_data"

        # Low-volume high-% growth (e.g., 10 -> 30 views = +200%) must NOT be labeled emerging
        now = datetime.now(timezone.utc)
        save(
            conn,
            [_make_video("low_vol", views=10)],
            [_make_channel()],
            observed_at=(now - timedelta(hours=6)).isoformat(),
        )
        save(
            conn,
            [_make_video("low_vol", views=30)],
            [_make_channel()],
            observed_at=now.isoformat(),
        )
        df2 = load_metrics(conn, allow_derived_metrics=True).set_index("id")
        assert df2.loc["low_vol", "trend_classification"] == "stable"
    finally:
        conn.close()


# --- 6. Prioritized Refresh, Scheduler & Overlap Lock ---


def test_prioritized_refresh_order_and_overlap_prevention(tmp_path):
    db_path = tmp_path / "sched.sqlite"
    conn = connect(db_path, prune_expired=False)
    now = datetime.now(timezone.utc)
    try:
        save(
            conn,
            [
                _make_video("v_old", views=100, published=(now - timedelta(days=20)).isoformat()),
                _make_video("v_recent", views=500, published=(now - timedelta(hours=12)).isoformat()),
                _make_video("v_watch", views=50, published=(now - timedelta(days=15)).isoformat()),
            ],
            [_make_channel()],
            observed_at=(now - timedelta(hours=6)).isoformat(),
        )
        with conn:
            conn.execute(
                "INSERT INTO watchlist_videos (video_id, added_at, notes) VALUES ('v_watch', ?, '')",
                (now.isoformat(),),
            )

        ordered = prioritized_video_ids(conn, now=now)
        assert ordered == ["v_watch", "v_recent", "v_old"]

        # Acquire lock externally to simulate an already-running collection
        assert acquire_lock(conn, COLLECTION_LOCK_NAME, "other-worker", ttl_seconds=600) is True
        assert get_active_lock(conn, COLLECTION_LOCK_NAME) is not None
    finally:
        conn.close()

    # Attempting to run_collection while locked must be skipped without overlapping
    skipped = run_collection(db_path, mode="refresh", trigger_source="test")
    assert skipped["status"] == "skipped"
    assert skipped["locked"] is True

    # Release lock and run scheduler once
    conn = connect(db_path, prune_expired=False)
    release_lock(conn, COLLECTION_LOCK_NAME, owner="other-worker")
    conn.close()

    shared_session = Mock()
    shared_session.get.side_effect = [
        _mock_response(
            {
                "items": [
                    _make_video("v_watch", views=120),
                    _make_video("v_recent", views=900),
                    _make_video("v_old", views=150),
                ]
            }
        ),
        _mock_response({"items": [_make_channel()]}),
        # Second call for scheduled discover (mostPopular fallback)
        _mock_response({"items": [_make_video("v_new_disc", views=2000)]}),
        _mock_response({"items": [_make_channel()]}),
        _mock_response({"items": []}),
    ]

    def client_factory():
        return YouTubeClient("fake-key", shared_session)

    scheduler = CollectionScheduler(
        db_path,
        config=SchedulerConfig(refresh_interval_hours=6.0, discover_interval_hours=12.0),
        client_factory=client_factory,
    )
    results = scheduler.run_pending_once()
    modes_ran = [r["mode"] for r in results]
    assert "cleanup" in modes_ran
    assert "refresh" in modes_ran
    assert "discover" in modes_ran
    # Running again immediately should find no jobs due
    assert scheduler.run_pending_once() == []


# --- 7. API Quota Accounting & Exhaustion Handling ---


def test_quota_accounting_separate_search_bucket_and_exhaustion(tmp_path):
    conn = connect(tmp_path / "quota.sqlite", prune_expired=False)
    try:
        q_cfg = QuotaConfig(
            daily_budget_units=3,
            reserve_units=0,
            search_daily_budget=1,
            search_reserve_calls=0,
        )
        tracker = QuotaTracker(conn, config=q_cfg)
        session = Mock()
        session.get.side_effect = [
            _mock_response({"items": [{"id": {"videoId": "v1"}}]}),  # search (1 search call)
            _mock_response({"error": {"errors": [{"reason": "playlistNotFound"}]}}, status=404),  # failed (1 unit)
            _mock_response({"items": [_make_video("v1")]}),          # videos (1 unit)
        ]
        client = YouTubeClient("fake-key", session, quota_tracker=tracker)

        # 1. Search uses 1 search call
        client.get("search", part="snippet", q="test")
        # 2. Second search exceeds separate search_daily_budget=1
        with pytest.raises(QuotaExceededError):
            client.get("search", part="snippet", q="test2")

        # 3. Failed request still records 1 general unit
        with pytest.raises(Exception):
            client.get("playlistItems", playlistId="bad")

        # 4. Successful videos call records 1 general unit
        client.get("videos", id="v1")

        report = get_quota_report(conn, quota_config=q_cfg)
        assert report["today"]["search_calls_used"] == 1
        assert report["today"]["general_units_used"] == 2
        assert report["today"]["failed_requests"] == 1
    finally:
        conn.close()


def test_refresh_stops_gracefully_on_quota_exhaustion(tmp_path):
    conn = connect(tmp_path / "q_grace.sqlite", prune_expired=False)
    try:
        now = datetime.now(timezone.utc)
        # 60 videos -> 2 batches of 50 & 10
        vids = [_make_video(f"v{i}", views=100 + i) for i in range(60)]
        save(conn, vids, [_make_channel()], observed_at=(now - timedelta(hours=6)).isoformat())

        # Budget allows only 1 general unit (first batch of 50 videos)
        tracker = QuotaTracker(conn, config=QuotaConfig(daily_budget_units=1, reserve_units=0))
        session = Mock()
        session.get.return_value = _mock_response(
            {"items": [_make_video(f"v{i}", views=200 + i) for i in range(50)]}
        )
        client = YouTubeClient("fake-key", session, quota_tracker=tracker)

        res = refresh_detailed(client, conn, prioritize=True)
        assert res["truncated_by_quota"] is True
        assert res["videos_updated"] == 50
        # Unrefreshed videos must NOT be deleted when truncated by quota!
        assert conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 60
    finally:
        conn.close()


# --- 8. Compliance & Data Retention Enforcement ---


def test_compliance_defaults_and_retention_cap(tmp_path, monkeypatch):
    monkeypatch.delenv("YT_ALLOW_DERIVED_METRICS", raising=False)
    monkeypatch.delenv("YT_ALLOW_EXTENDED_RETENTION", raising=False)
    monkeypatch.setenv("YT_RETENTION_DAYS", "90")

    conn = connect(tmp_path / "comp.sqlite", prune_expired=False)
    try:
        seed_v3_trajectories(conn)
        # Default: derived metrics MUST be disabled
        df = load_metrics(conn)
        assert (df["trend_classification"] == "disabled_by_compliance").all()
        assert df["avg_views_per_hour"].isna().all()
        assert df["recent_velocity_vph"].isna().all()
        assert df["channel_relative_performance"].isna().all()

        # Default: retention > 30 days MUST be capped to 30 days
        now = datetime.now(timezone.utc)
        old_35d = (now - timedelta(days=35)).isoformat()
        save(conn, [_make_video("v_old_35d", views=500)], [_make_channel("ch_old")], observed_at=old_35d)
        deleted = prune(conn, now=now)
        assert deleted["videos"] >= 1
        assert conn.execute("SELECT COUNT(*) FROM videos WHERE id='v_old_35d'").fetchone()[0] == 0

        # When extended retention IS explicitly allowed, 35-day data is preserved under 90d policy
        save(conn, [_make_video("v_ext_35d", views=500)], [_make_channel("ch_ext")], observed_at=old_35d)
        ext_cfg = ComplianceConfig(allow_extended_retention=True, requested_retention_days=90)
        prune(conn, now=now, compliance=ext_cfg)
        assert conn.execute("SELECT COUNT(*) FROM videos WHERE id='v_ext_35d'").fetchone()[0] == 1
    finally:
        conn.close()


# --- 9. New V3 FastAPI Endpoints ---


def test_v3_api_endpoints(tmp_path):
    db_path = tmp_path / "v3_api.sqlite"
    conn = connect(db_path, prune_expired=False)
    seed_v3_trajectories(conn)
    conn.close()

    app = create_app(db_path=db_path, allow_derived_metrics=True)
    with TestClient(app) as client:
        # /api/trends
        trends = client.get("/api/trends", params={"classification": "accelerating"}).json()
        assert trends["total"] == 1
        assert trends["items"][0]["id"] == "syn_accelerating"
        assert trends["classification_counts"]["breakout"] == 1
        assert trends["classification_counts"]["declining"] == 1

        # /api/trends/breakouts (small_channels_only)
        breakouts = client.get(
            "/api/trends/breakouts", params={"small_channels_only": "true"}
        ).json()
        assert breakouts["total"] == 1
        assert breakouts["items"][0]["id"] == "syn_breakout"
        assert breakouts["items"][0]["is_small_channel_breakout"] is True

        # /api/trends/niches
        niches = client.get("/api/trends/niches").json()
        assert len(niches["categories"]) >= 2
        assert len(niches["topics"]) >= 4
        assert "not all of YouTube" in niches["dataset_context"]["note"]

        # /api/videos/{id}/history
        hist = client.get("/api/videos/syn_accelerating/history").json()
        assert hist["snapshot_count"] == 4
        assert hist["trend_classification"] == "accelerating"
        assert hist["view_acceleration"] is not None
        assert client.get("/api/videos/missing/history").status_code == 404

        # /api/collection/status & /api/quota & /api/collection/cleanup
        mon = client.get("/api/collection/status").json()
        assert mon["counts"]["tracked_videos"] == 10
        assert "quota" in mon and "freshness" in mon

        quota = client.get("/api/quota").json()
        assert quota["today"]["general_budget_units"] > 0
        assert quota["today"]["search_daily_budget"] > 0

        cleanup = client.post("/api/collection/cleanup").json()
        assert cleanup["status"] == "completed"
