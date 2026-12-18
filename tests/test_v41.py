"""Comprehensive V4.1 test suite covering live/demo isolation, credentials, English filter,
discovery config & keyword rotation, deduplication, snapshot correctness, retention,
scheduler single-instance & overlap locks, failure recovery, quota pause/reset,
collection health & readiness indicators, and policy-restricted defaults.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from signal_api.app import create_app
from yt_analytics.api import (
    AuthenticationError,
    QuotaExceededError,
    RateLimitError,
    TransientNetworkError,
    YouTubeClient,
    validate_api_key_format,
)
from yt_analytics.config import ComplianceConfig, QuotaConfig, SchedulerConfig
from yt_analytics.db import (
    DatabaseIsolationError,
    acquire_lock,
    assert_db_mode,
    connect,
    get_db_mode,
    prune,
    release_lock,
    save,
)
from yt_analytics.demo import seed
from yt_analytics.dev import DevStartupError, resolve_dev_db_path
from yt_analytics.discovery_config import (
    load_discovery_config,
    record_discovery_rotation,
    select_rotated_discovery_tasks,
)
from yt_analytics.health import (
    SCHEDULER_INSTANCE_LOCK,
    get_collection_health,
    get_data_readiness,
)
from yt_analytics.ingest import discover_detailed
from yt_analytics.language_filter import evaluate_video_language, filter_english_videos
from yt_analytics.niche_pipeline import run_niche_analysis
from yt_analytics.quota import (
    QuotaTracker,
    clear_quota_pause,
    estimate_refresh_quota,
    get_quota_pause_state,
    mark_quota_exhausted,
)
from yt_analytics.scheduler import (
    CollectionScheduler,
    SchedulerInstanceError,
    recover_interrupted_runs,
    run_collection,
)


def _mock_response(payload, status=200):
    m = Mock(status_code=status, ok=status < 400)
    m.json.return_value = payload
    return m


def _make_video(
    vid: str,
    *,
    cid: str = "ch1",
    title: str = "How Space Telescopes Observe Distant Galaxies",
    views: int | None = 1500,
    likes: int | None = 80,
    comments: int | None = 12,
    audio_lang: str | None = "en-US",
    default_lang: str | None = "en",
    published: str | None = None,
):
    snippet: dict = {
        "channelId": cid,
        "title": title,
        "description": "An English explainer about astronomy and physics.",
        "categoryId": "28",
        "publishedAt": published or (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(),
        "liveBroadcastContent": "none",
    }
    if audio_lang is not None:
        snippet["defaultAudioLanguage"] = audio_lang
    if default_lang is not None:
        snippet["defaultLanguage"] = default_lang
    stats = {}
    if views is not None:
        stats["viewCount"] = str(views)
    if likes is not None:
        stats["likeCount"] = str(likes)
    if comments is not None:
        stats["commentCount"] = str(comments)
    return {
        "id": vid,
        "snippet": snippet,
        "statistics": stats,
        "contentDetails": {"duration": "PT10M"},
    }


def _make_channel(cid: str = "ch1", subs: int | None = 12000):
    stats = {"hiddenSubscriberCount": False, "viewCount": "400000", "videoCount": "25"}
    if subs is not None:
        stats["subscriberCount"] = str(subs)
    return {
        "id": cid,
        "snippet": {"title": f"Channel {cid}"},
        "statistics": stats,
        "contentDetails": {"relatedPlaylists": {"uploads": f"UU_{cid}"}},
    }


# --- 1. Live & Demo Database Isolation ---


def test_live_and_demo_database_isolation(tmp_path):
    # Live DB refuses synthetic seed()
    live_db = tmp_path / "youtube.sqlite"
    conn = connect(live_db, prune_expired=False)
    try:
        assert_db_mode(conn, "live", db_path=live_db)
        assert get_db_mode(conn, db_path=live_db) == "live"
        with pytest.raises(DatabaseIsolationError):
            seed(conn)
    finally:
        conn.close()

    # Demo DB refuses live collection
    demo_db = tmp_path / "demo.sqlite"
    conn2 = connect(demo_db, prune_expired=False)
    try:
        seed(conn2)
        assert get_db_mode(conn2, db_path=demo_db) == "demo"
        with pytest.raises(DatabaseIsolationError):
            assert_db_mode(conn2, "live", db_path=demo_db)
    finally:
        conn2.close()

    res = run_collection(demo_db, mode="refresh", trigger_source="test")
    assert res["status"] == "failed"
    assert "demo" in res["message"].lower()

    # yt dev live mode refuses demo filename; demo mode refuses non-demo filename
    with pytest.raises(DevStartupError):
        resolve_dev_db_path(tmp_path, "data/demo.sqlite", demo=False)
    with pytest.raises(DevStartupError):
        resolve_dev_db_path(tmp_path, "data/youtube.sqlite", demo=True)


# --- 2. API Credential Validation & Error Classification ---


def test_api_credential_validation_and_error_classification():
    ok, err = validate_api_key_format(None)
    assert not ok and err

    ok2, err2 = validate_api_key_format("your_key_here")
    assert not ok2 and "placeholder" in (err2 or "").lower()

    ok3, _ = validate_api_key_format("AIzaSyRealLookingKey1234567890")
    assert ok3

    with pytest.raises(AuthenticationError):
        YouTubeClient("")

    # keyInvalid -> AuthenticationError (no retry)
    sess_auth = Mock()
    sess_auth.get.return_value = _mock_response(
        {"error": {"errors": [{"reason": "keyInvalid"}]}}, status=400
    )
    client_auth = YouTubeClient("AIzaSyTestKey123456789", sess_auth, backoff_base=0.0)
    with pytest.raises(AuthenticationError):
        client_auth.get("videos", id="v1")
    assert sess_auth.get.call_count == 1

    # 429 -> RateLimitError after retries
    sess_429 = Mock()
    sess_429.get.return_value = _mock_response({}, status=429)
    client_429 = YouTubeClient("AIzaSyTestKey123456789", sess_429, backoff_base=0.0)
    with pytest.raises(RateLimitError):
        client_429.get("videos", id="v1")
    assert sess_429.get.call_count == 4

    # 503 -> TransientNetworkError after retries
    sess_503 = Mock()
    sess_503.get.return_value = _mock_response({}, status=503)
    client_503 = YouTubeClient("AIzaSyTestKey123456789", sess_503, backoff_base=0.0)
    with pytest.raises(TransientNetworkError):
        client_503.get("videos", id="v1")
    assert sess_503.get.call_count == 4

    # quotaExceeded -> QuotaExceededError (no retry)
    sess_q = Mock()
    sess_q.get.return_value = _mock_response(
        {"error": {"errors": [{"reason": "quotaExceeded"}]}}, status=403
    )
    client_q = YouTubeClient("AIzaSyTestKey123456789", sess_q, backoff_base=0.0)
    with pytest.raises(QuotaExceededError):
        client_q.get("videos", id="v1")
    assert sess_q.get.call_count == 1


# --- 3. English-Language Discovery Filtering ---


def test_english_language_filter_rules():
    # Accept en-US, en-GB audio
    assert evaluate_video_language(_make_video("v1", audio_lang="en-US", default_lang="en")).status == "accepted"
    assert evaluate_video_language(_make_video("v2", audio_lang="en-GB", default_lang=None)).status == "accepted"

    # Prefer audio over defaultLanguage: non-English audio rejected even if defaultLanguage=en
    dec_audio_non_en = evaluate_video_language(_make_video("v3", audio_lang="es", default_lang="en"))
    assert dec_audio_non_en.status == "rejected"

    # Conflicting metadata (audio=en, default=fr) -> unverified
    dec_conflict = evaluate_video_language(_make_video("v4", audio_lang="en", default_lang="fr"))
    assert dec_conflict.status == "unverified"

    # Missing both -> unverified (excluded by default)
    dec_missing = evaluate_video_language(_make_video("v5", audio_lang=None, default_lang=None))
    assert dec_missing.status == "unverified"

    # Optional conservative screening accepts clearly English metadata when explicitly enabled
    dec_screened = evaluate_video_language(
        _make_video("v6", audio_lang=None, default_lang=None),
        allow_unverified_screening=True,
    )
    assert dec_screened.status == "accepted"
    assert dec_screened.screened_pass is True

    # Batch filter records operational counts and excludes unverified/rejected
    items = [
        _make_video("a1", audio_lang="en-US"),
        _make_video("r1", audio_lang="hi", default_lang="hi"),
        _make_video("u1", audio_lang=None, default_lang=None),
    ]
    accepted, stats = filter_english_videos(items, allow_unverified_screening=False)
    assert [v["id"] for v in accepted] == ["a1"]
    assert stats["accepted"] == 1
    assert stats["rejected"] == 1
    assert stats["unverified"] == 1


# --- 4. Discovery Configuration & Keyword Rotation ---


def test_discovery_config_and_keyword_rotation(tmp_path):
    cfg_file = tmp_path / "disc.json"
    cfg_file.write_text(
        json.dumps(
            {
                "region": "US",
                "english_only": True,
                "max_groups_per_cycle": 2,
                "groups": [
                    {
                        "id": "g_high",
                        "name": "High Priority",
                        "enabled": True,
                        "priority": 1,
                        "frequency_hours": 12,
                        "category_ids": ["28"],
                        "methods": ["recent_search", "relevance_search"],
                        "keywords": ["astronomy", "physics"],
                    },
                    {
                        "id": "g_disabled",
                        "name": "Disabled",
                        "enabled": False,
                        "priority": 1,
                        "keywords": ["ignored"],
                    },
                    {
                        "id": "g_low",
                        "name": "Low Priority",
                        "enabled": True,
                        "priority": 3,
                        "frequency_hours": 12,
                        "category_ids": ["27"],
                        "methods": ["recent_search", "popular_chart"],
                        "keywords": ["history", "geography"],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    cfg = load_discovery_config(cfg_file)
    assert [g.id for g in cfg.enabled_groups()] == ["g_high", "g_low"]

    conn = connect(tmp_path / "rot.sqlite", prune_expired=False)
    try:
        t0 = datetime.now(timezone.utc)
        tasks1 = select_rotated_discovery_tasks(conn, cfg, now=t0)
        assert [t.group_id for t in tasks1] == ["g_high", "g_low"]
        assert tasks1[0].query == "astronomy"
        assert tasks1[0].order == "date"

        record_discovery_rotation(conn, tasks1[0], keyword_count=2, method_count=2, now=t0)
        record_discovery_rotation(conn, tasks1[1], keyword_count=2, method_count=2, now=t0)

        # Next cycle rotates keywords & methods
        tasks2 = select_rotated_discovery_tasks(conn, cfg, now=t0 + timedelta(hours=13))
        assert tasks2[0].query == "physics"
        assert tasks2[0].order == "relevance"
        assert tasks2[1].method == "popular_chart"
    finally:
        conn.close()


# --- 5. Duplicate Prevention, Missing Stats Null, Provenance, Retention ---


def test_discovery_dedup_provenance_null_stats_and_retention(tmp_path):
    conn = connect(tmp_path / "live.sqlite", prune_expired=False)
    try:
        sess = Mock()
        sess.get.side_effect = [
            # search.list
            _mock_response({"items": [{"id": {"videoId": "v1"}}, {"id": {"videoId": "v1"}}, {"id": {"videoId": "v2"}}]}),
            # videos.list (v1 English with missing commentCount, v2 non-English)
            _mock_response(
                {
                    "items": [
                        _make_video("v1", comments=None, audio_lang="en-US"),
                        _make_video("v2", audio_lang="ja", default_lang="ja"),
                    ]
                }
            ),
            # channels.list
            _mock_response({"items": [_make_channel("ch1")]}),
        ]
        client = YouTubeClient("AIzaSyTestKey123456789", sess, backoff_base=0.0)
        res = discover_detailed(
            client,
            conn,
            query="astronomy",
            category="28",
            region="US",
            baseline_size=0,
            english_only=True,
            group_id="science_space",
            method="recent_search",
        )
        assert res["discovered_unique"] == 1
        assert res["new_videos_inserted"] == 1
        assert res["language_stats"]["accepted"] == 1
        assert res["language_stats"]["rejected"] == 1

        # Verify relevanceLanguage=en was passed to search.list
        search_call_params = sess.get.call_args_list[0].kwargs["params"]
        assert search_call_params["relevanceLanguage"] == "en"

        # Verify missing comment_count stays NULL (never 0)
        snap = conn.execute("SELECT comment_count FROM video_snapshots WHERE video_id='v1'").fetchone()
        assert snap["comment_count"] is None

        # Verify provenance stored
        prov = conn.execute("SELECT group_id, query, method, region_code FROM discoveries WHERE video_id='v1'").fetchone()
        assert prov["group_id"] == "science_space"
        assert prov["query"] == "astronomy"
        assert prov["region_code"] == "US"

        # Insert an old expired snapshot (40 days old) and verify prune deletes it
        old_ts = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
        with conn:
            conn.execute(
                "INSERT INTO video_snapshots VALUES ('v1', ?, 100, 5, NULL)", (old_ts,)
            )
        deleted = prune(conn, compliance=ComplianceConfig(requested_retention_days=30))
        assert deleted["video_snapshots"] == 1
    finally:
        conn.close()


# --- 6. Scheduler Single-Instance Lock, Recovery, and Quota Pause ---


def test_scheduler_single_instance_recovery_and_quota_pause(tmp_path):
    db_path = tmp_path / "ops.sqlite"
    conn = connect(db_path, prune_expired=False)
    try:
        # Simulate crashed orphaned running record
        with conn:
            conn.execute(
                "INSERT INTO collection_runs (run_type, status, started_at, message) VALUES ('refresh', 'running', ?, 'Interrupted')",
                (datetime.now(timezone.utc).isoformat(),),
            )
        recovered = recover_interrupted_runs(conn)
        assert recovered == 1
        assert conn.execute("SELECT status FROM collection_runs").fetchone()["status"] == "failed"

        # Acquire scheduler instance lock externally -> second scheduler refuses to start
        assert acquire_lock(conn, SCHEDULER_INSTANCE_LOCK, "other:999", ttl_seconds=300) is True
    finally:
        conn.close()

    sched = CollectionScheduler(db_path, config=SchedulerConfig())
    with pytest.raises(SchedulerInstanceError):
        sched.run_forever(poll_seconds=1.0)

    conn = connect(db_path, prune_expired=False)
    try:
        release_lock(conn, SCHEDULER_INSTANCE_LOCK, owner="other:999")
        # Mark quota exhausted -> run_collection pauses cleanly without calling API
        until = mark_quota_exhausted(conn, "Simulated exhaustion", scope="all")
        assert get_quota_pause_state(conn)["paused"] is True
    finally:
        conn.close()

    paused_res = run_collection(db_path, mode="refresh", trigger_source="test")
    assert paused_res["status"] == "paused"
    assert paused_res["quota_exhausted"] is True
    assert paused_res["paused_until_utc"] == until

    # Clear pause and verify refresh quota reservation protects tracked videos
    conn = connect(db_path, prune_expired=False)
    try:
        clear_quota_pause(conn)
        save(conn, [_make_video(f"v{i}") for i in range(100)], [_make_channel("ch1")])
        est = estimate_refresh_quota(conn)
        assert est["estimated_general_units"] == 3  # 2 video batches + 1 channel batch
        tracker = QuotaTracker(conn, config=QuotaConfig(daily_budget_units=4, reserve_units=0))
        ok, reason = tracker.can_spend_for_discovery(
            needed_general_units=2, refresh_reserve_units=est["estimated_general_units"]
        )
        assert ok is False
        assert "reserving 3 units" in (reason or "")
    finally:
        conn.close()


# --- 7. Health, Readiness Milestones & Analytical Window Guards ---


def test_health_and_readiness_windows_never_overclaim(tmp_path):
    db_path = tmp_path / "readiness.sqlite"
    conn = connect(db_path, prune_expired=False)
    try:
        # Empty DB -> not_started, all windows unavailable
        h0 = get_collection_health(conn, db_path=db_path, api_key="AIzaSyTestKey123456789")
        assert h0["operating_mode"] == "live"
        assert h0["overall_status"] == "not_started"
        assert h0["readiness"]["stage_id"] == "not_started"
        assert h0["readiness"]["windows"]["window_7d"]["available"] is False

        # Add 2 days of genuine observations -> Days 2-3, 24h available, 7d MUST remain unavailable!
        now = datetime.now(timezone.utc)
        save(conn, [_make_video("v1", views=100)], [_make_channel()], observed_at=(now - timedelta(hours=48)).isoformat())
        save(conn, [_make_video("v1", views=500)], [_make_channel()], observed_at=now.isoformat())

        r2 = get_data_readiness(conn, now=now)
        assert r2["stage_id"] == "days_2_3"
        assert r2["windows"]["interval_growth"]["available"] is True
        assert r2["windows"]["window_24h"]["available"] is True
        assert r2["windows"]["window_7d"]["available"] is False

        # Add 8 days of genuine observations -> Days 7-14, 7d window now available
        save(conn, [_make_video("v1", views=50)], [_make_channel()], observed_at=(now - timedelta(days=8)).isoformat())
        r8 = get_data_readiness(conn, now=now)
        assert r8["stage_id"] == "days_7_14"
        assert r8["windows"]["window_7d"]["available"] is True
    finally:
        conn.close()


# --- 8. Policy-Restricted V4 Analytics Disabled By Default ---


def test_policy_restricted_v4_niche_analysis_disabled_by_default(tmp_path):
    db_path = tmp_path / "compliance.sqlite"
    conn = connect(db_path, prune_expired=False)
    try:
        save(conn, [_make_video("v1")], [_make_channel()])
        res = run_niche_analysis(conn, allow_derived_metrics=False)
        assert res["status"] == "disabled_by_compliance"
        assert conn.execute("SELECT COUNT(*) FROM video_embeddings").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM niches").fetchone()[0] == 0
    finally:
        conn.close()


# --- 9. FastAPI Health Endpoints & `yt status` CLI ---


def test_api_collection_health_and_yt_status_cli(tmp_path):
    db_path = tmp_path / "api_live.sqlite"
    conn = connect(db_path, prune_expired=False)
    try:
        save(conn, [_make_video("v1")], [_make_channel()])
    finally:
        conn.close()

    app = create_app(db_path=db_path)
    client = TestClient(app)

    h = client.get("/api/collection/health")
    assert h.status_code == 200
    body = h.json()
    assert body["operating_mode"] == "live"
    assert "readiness" in body
    assert "language_filter" in body
    assert body["quota"]["is_estimated"] is True

    dc = client.get("/api/discovery/config")
    assert dc.status_code == 200
    assert len(dc.json()["groups"]) == 9

    ov = client.get("/api/overview")
    assert ov.status_code == 200
    assert ov.json()["operating_mode"] == "live"
    assert "collection_health" in ov.json()

    cli = subprocess.run(
        [sys.executable, "-m", "yt_analytics", "--db", str(db_path), "status", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli.returncode == 0, cli.stderr
    parsed = json.loads(cli.stdout)
    assert parsed["operating_mode"] == "live"
    assert parsed["counts"]["tracked_videos"] == 1
