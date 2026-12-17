"""Comprehensive tests for Signal V4 — Niche Discovery & Market Intelligence."""

from __future__ import annotations

import sqlite3
import subprocess
import sys

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from signal_api.app import create_app
from yt_analytics.categorization import (
    classify_and_persist_videos,
    classify_video_metadata,
)
from yt_analytics.clustering import rename_niche
from yt_analytics.config import CreatorSizeSegments, NicheAnalysisConfig
from yt_analytics.db import connect, migrate, save
from yt_analytics.demo import seed, seed_v3_trajectories, seed_v4_niches
from yt_analytics.embeddings import (
    LocalHashedTfidfProvider,
    ensure_video_embeddings,
)
from yt_analytics.niche_analytics import (
    analyze_content_patterns,
    analyze_creator_segments,
    compute_evidence_confidence,
    score_niches_by_content_type,
)
from yt_analytics.niche_pipeline import run_niche_analysis


def test_categorization_separates_broad_category_and_format_and_leaves_ambiguous_unclassified(
    tmp_path,
):
    c1 = classify_video_metadata(
        video_id="v1",
        title="How to Build Local AI Agents in Python Step-by-Step Tutorial",
        description="Complete coding guide for local LLM automation.",
        tags=["python", "ai", "tutorial"],
        category_id="28",
        channel_title="Indie AI Lab",
        duration_seconds=900,
    )
    assert c1.broad_category == "Technology"
    assert c1.content_format == "tutorial"
    assert c1.broad_category_confidence > 0.5
    assert c1.content_format_confidence > 0.5

    c2 = classify_video_metadata(
        video_id="v2",
        title="The Untold Story of the Titanic Shipwreck Disaster Documentary",
        description="Historical chronicle of the maritime disaster.",
        tags=["history", "shipwreck", "documentary"],
        category_id="27",
        channel_title="Archive Chronicles",
        duration_seconds=1600,
    )
    assert c2.broad_category == "History"
    assert c2.content_format == "documentary"

    # Ambiguous metadata should remain explicitly unclassified
    c3 = classify_video_metadata(
        video_id="v3",
        title="Untitled #42",
        description="",
        tags=[],
        category_id=None,
        channel_title="Misc",
        duration_seconds=300,
    )
    assert c3.broad_category == "unclassified"
    assert c3.content_format == "unclassified"

    # Persistence does not modify original videos table and caches by content_hash
    db_path = tmp_path / "cat.sqlite"
    conn = connect(db_path, prune_expired=False)
    try:
        seed(conn)
        orig_titles = {
            r["id"]: r["title"] for r in conn.execute("SELECT id, title FROM videos").fetchall()
        }
        s1 = classify_and_persist_videos(conn)
        assert s1["updated"] == len(orig_titles)
        assert s1["cached"] == 0

        s2 = classify_and_persist_videos(conn)
        assert s2["updated"] == 0
        assert s2["cached"] == len(orig_titles)

        after_titles = {
            r["id"]: r["title"] for r in conn.execute("SELECT id, title FROM videos").fetchall()
        }
        assert after_titles == orig_titles
    finally:
        conn.close()


def test_embedding_caching_and_invalidation(tmp_path):
    db_path = tmp_path / "emb.sqlite"
    conn = connect(db_path, prune_expired=False)
    try:
        seed(conn)
        provider = LocalHashedTfidfProvider(n_features=128, model_name="local-tfidf-test")

        # First run computes all embeddings
        res1 = ensure_video_embeddings(conn, provider=provider)
        assert res1.computed_count > 0
        assert res1.cached_count == 0
        # Embeddings must be L2-normalized
        norms = np.linalg.norm(res1.vectors, axis=1)
        assert np.allclose(norms, 1.0, atol=1e-4)

        # Second run reuses 100% cache
        res2 = ensure_video_embeddings(conn, provider=provider)
        assert res2.computed_count == 0
        assert res2.cached_count == len(res1.video_ids)

        # Updating one video's title invalidates only that video's cache entry
        target_vid = res1.video_ids[0]
        with conn:
            conn.execute(
                "UPDATE videos SET title = 'Completely New Quantum Black Hole Topic' WHERE id = ?",
                (target_vid,),
            )
        res3 = ensure_video_embeddings(conn, provider=provider)
        assert res3.computed_count == 1
        assert res3.cached_count == len(res1.video_ids) - 1

        # Bumping model_version invalidates all cached entries
        provider.model_version = "local-tfidf-test:v2"
        res4 = ensure_video_embeddings(conn, provider=provider)
        assert res4.computed_count == len(res1.video_ids)
        assert res4.cached_count == 0
    finally:
        conn.close()


def test_empty_and_small_dataset_handling(tmp_path):
    db_path = tmp_path / "small.sqlite"
    conn = connect(db_path, prune_expired=False)
    provider = LocalHashedTfidfProvider(n_features=128)
    try:
        # Empty DB
        res_empty = run_niche_analysis(conn, provider=provider, allow_derived_metrics=True)
        assert res_empty["status"] == "insufficient_data"
        assert res_empty["niches_discovered"] == 0

        # Tiny dataset (2 videos < min_cluster_size=3)
        save(
            conn,
            [
                {
                    "id": "tiny1",
                    "snippet": {
                        "channelId": "ch1",
                        "title": "Black Hole Mystery Explained",
                        "publishedAt": "2026-12-10T00:00:00+00:00",
                        "categoryId": "28",
                    },
                    "contentDetails": {"duration": "PT10M"},
                    "statistics": {"viewCount": "1000"},
                },
                {
                    "id": "tiny2",
                    "snippet": {
                        "channelId": "ch2",
                        "title": "Sourdough Bread Recipe",
                        "publishedAt": "2026-12-11T00:00:00+00:00",
                        "categoryId": "22",
                    },
                    "contentDetails": {"duration": "PT8M"},
                    "statistics": {"viewCount": "500"},
                },
            ],
            [
                {"id": "ch1", "snippet": {"title": "Ch1"}, "statistics": {"subscriberCount": "5000"}},
                {"id": "ch2", "snippet": {"title": "Ch2"}, "statistics": {"hiddenSubscriberCount": True}},
            ],
        )
        res_small = run_niche_analysis(conn, provider=provider, allow_derived_metrics=True)
        assert res_small["status"] == "insufficient_data"
        assert res_small["niches_discovered"] == 0
        assert res_small["unclassified_videos"] == 2
    finally:
        conn.close()


def test_creator_size_segmentation_handles_hidden_missing_zero():
    segs = CreatorSizeSegments()
    assert segs.classify(500) == "micro"
    assert segs.classify(999) == "micro"
    assert segs.classify(1_000) == "small"
    assert segs.classify(9_999) == "small"
    assert segs.classify(10_000) == "emerging"
    assert segs.classify(99_999) == "emerging"
    assert segs.classify(100_000) == "established"
    assert segs.classify(999_999) == "established"
    assert segs.classify(1_000_000) == "large"
    assert segs.classify(0) == "unknown"
    assert segs.classify(None) == "unknown"
    assert segs.classify(50_000, hidden=True) == "unknown"

    df = pd.DataFrame(
        [
            {
                "channel_id": "c1",
                "subscriber_count": 800,
                "hidden_subscribers": 0,
                "view_count": 12000,
                "avg_views_per_hour": 100.0,
                "channel_relative_performance": 4.2,
                "views_to_subscriber_ratio": 15.0,
                "baseline_peer_count": 4,
                "is_small_channel_breakout": True,
                "trend_classification": "breakout",
            },
            {
                "channel_id": "c2",
                "subscriber_count": None,
                "hidden_subscribers": 1,
                "view_count": 5000,
                "avg_views_per_hour": 40.0,
                "channel_relative_performance": None,
                "views_to_subscriber_ratio": None,
                "baseline_peer_count": 0,
                "is_small_channel_breakout": False,
                "trend_classification": "stable",
            },
            {
                "channel_id": "c3",
                "subscriber_count": 2_000_000,
                "hidden_subscribers": 0,
                "view_count": 100000,
                "avg_views_per_hour": 500.0,
                "channel_relative_performance": 1.1,
                "views_to_subscriber_ratio": 0.05,
                "baseline_peer_count": 5,
                "is_small_channel_breakout": False,
                "trend_classification": "sustained",
            },
        ]
    )
    res = analyze_creator_segments(df, segments=segs)
    seg_names = {s["segment"] for s in res["segments"]}
    assert {"micro", "unknown", "large"} == seg_names
    assert res["small_creator_video_count"] == 1
    assert res["small_creator_breakout_count"] == 1


def test_content_pattern_analysis_reports_sample_sizes_and_lift():
    df = pd.DataFrame(
        [
            {
                "channel_id": "c1",
                "title": "Why Does This Black Hole Mystery Defy Physics?",
                "view_count": 80000,
                "avg_views_per_hour": 400.0,
                "channel_relative_performance": 4.0,
                "baseline_peer_count": 4,
                "is_small_channel_breakout": True,
                "trend_classification": "breakout",
                "duration_seconds": 900,
                "content_format": "explainer",
                "published_at": "2026-12-15T00:00:00+00:00",
            },
            {
                "channel_id": "c2",
                "title": "What Happens Inside a Black Hole?",
                "view_count": 60000,
                "avg_views_per_hour": 300.0,
                "channel_relative_performance": 3.2,
                "baseline_peer_count": 4,
                "is_small_channel_breakout": True,
                "trend_classification": "breakout",
                "duration_seconds": 1020,
                "content_format": "explainer",
                "published_at": "2026-12-14T00:00:00+00:00",
            },
            {
                "channel_id": "c3",
                "title": "Black Hole Lecture Notes Part 2",
                "view_count": 10000,
                "avg_views_per_hour": 50.0,
                "channel_relative_performance": 0.9,
                "baseline_peer_count": 4,
                "is_small_channel_breakout": False,
                "trend_classification": "stable",
                "duration_seconds": 1500,
                "content_format": "unclassified",
                "published_at": "2026-12-12T00:00:00+00:00",
            },
            {
                "channel_id": "c4",
                "title": "Astronomy Telescope Setup Update",
                "view_count": 8000,
                "avg_views_per_hour": 40.0,
                "channel_relative_performance": 0.8,
                "baseline_peer_count": 4,
                "is_small_channel_breakout": False,
                "trend_classification": "stable",
                "duration_seconds": 400,
                "content_format": "news",
                "published_at": "2026-12-10T00:00:00+00:00",
            },
        ]
    )
    patterns = analyze_content_patterns(df, content_type="long_form")
    by_key = {p["pattern"]: p for p in patterns["title_patterns"]}
    assert "question" in by_key
    assert by_key["question"]["sample_count"] == 2
    assert by_key["question"]["views_lift_ratio"] > 5.0
    assert len(patterns["duration_ranges"]) >= 2
    assert "correlations" in patterns["caveat"].lower()


def test_opportunity_scoring_redistributes_missing_components_and_unranks_insufficient():
    cfg = NicheAnalysisConfig(min_videos_for_ranking=3, min_creators_for_ranking=2)
    raw_items = [
        # Complete high-performing niche
        {
            "niche_id": "n_complete",
            "content_type": "long_form",
            "sampled_videos": 8,
            "unique_creators": 5,
            "median_views": 65000.0,
            "median_avg_vph": 450.0,
            "median_interval_vph": 520.0,
            "median_growth_pct_24h": 42.0,
            "median_crp": 3.8,
            "breakout_frequency": 0.5,
            "creator_concentration_hhi": 0.22,
            "top_creator_share": 0.25,
            "non_large_creator_share": 0.9,
            "small_creator_video_count": 6,
            "small_creator_breakout_rate": 0.5,
            "small_creator_success_rate": 0.67,
            "small_creator_median_crp": 4.1,
            "metadata_completeness": 0.95,
            "with_history_fraction": 0.9,
            "with_baseline_fraction": 0.8,
            "data_freshness_hours": 4.0,
        },
        # Missing momentum (no interval snapshots) -> provisional with redistributed weights
        {
            "niche_id": "n_missing_momentum",
            "content_type": "long_form",
            "sampled_videos": 5,
            "unique_creators": 3,
            "median_views": 25000.0,
            "median_avg_vph": 140.0,
            "median_interval_vph": None,
            "median_growth_pct_24h": None,
            "median_crp": 1.8,
            "breakout_frequency": 0.2,
            "creator_concentration_hhi": 0.36,
            "top_creator_share": 0.4,
            "non_large_creator_share": 0.8,
            "small_creator_video_count": 3,
            "small_creator_breakout_rate": 0.2,
            "small_creator_success_rate": 0.33,
            "small_creator_median_crp": 1.9,
            "metadata_completeness": 0.8,
            "with_history_fraction": 0.0,
            "with_baseline_fraction": 0.6,
            "data_freshness_hours": 10.0,
        },
        # Insufficient sample size (only 2 videos, 1 creator) -> unranked
        {
            "niche_id": "n_insufficient",
            "content_type": "long_form",
            "sampled_videos": 2,
            "unique_creators": 1,
            "median_views": 90000.0,
            "median_avg_vph": 600.0,
            "median_interval_vph": 700.0,
            "median_growth_pct_24h": 50.0,
            "median_crp": 5.0,
            "breakout_frequency": 1.0,
            "creator_concentration_hhi": 1.0,
            "top_creator_share": 1.0,
            "non_large_creator_share": 1.0,
            "small_creator_video_count": 2,
            "small_creator_breakout_rate": 1.0,
            "small_creator_success_rate": 1.0,
            "small_creator_median_crp": 5.0,
            "metadata_completeness": 0.9,
            "with_history_fraction": 1.0,
            "with_baseline_fraction": 1.0,
            "data_freshness_hours": 2.0,
        },
    ]

    scored = {x["niche_id"]: x for x in score_niches_by_content_type(raw_items, config=cfg)}

    c = scored["n_complete"]
    assert c["opportunity_rank_eligible"] is True
    assert c["opportunity_score"] is not None
    assert 0.0 <= c["opportunity_score"] <= 100.0
    assert c["is_provisional"] is False
    assert c["confidence_label"] == "high"

    m = scored["n_missing_momentum"]
    assert m["opportunity_rank_eligible"] is True
    assert m["opportunity_score"] is not None
    assert m["is_provisional"] is True
    assert "momentum" in m["score_breakdown"]["missing_components"]
    assert abs(sum(m["score_breakdown"]["effective_weights"].values()) - 1.0) < 1e-3
    assert m["score_breakdown"]["effective_weights"]["momentum"] == 0.0

    ins = scored["n_insufficient"]
    assert ins["opportunity_rank_eligible"] is False
    assert ins["opportunity_score"] is None
    assert ins["confidence_label"] == "insufficient"

    conf_score, conf_lbl, conf_bd = compute_evidence_confidence(raw_items[2], config=cfg)
    assert conf_lbl == "insufficient"
    assert len(conf_bd["limitations"]) >= 2


def test_v4_pipeline_clustering_stable_identity_rename_and_api(tmp_path):
    db_path = tmp_path / "v4_demo.sqlite"
    conn = connect(db_path, prune_expired=False)
    provider = LocalHashedTfidfProvider(n_features=256)
    try:
        seeded = seed_v4_niches(conn)
        assert seeded > 25

        # Run 1: discover niches across long-form and short-form
        r1 = run_niche_analysis(conn, provider=provider, allow_derived_metrics=True)
        assert r1["status"] == "completed"
        assert r1["niches_discovered"] >= 3
        assert r1["unclassified_videos"] >= 1

        # Verify Shorts and long-form are kept separate
        ctypes = {
            r["content_type"]
            for r in conn.execute("SELECT DISTINCT content_type FROM niches WHERE is_active = 1").fetchall()
        }
        assert "long_form" in ctypes
        assert "short_form" in ctypes

        # Manually rename one niche and re-run analysis to verify stable ID & custom_label preserved
        first_niche = conn.execute(
            "SELECT id, auto_label FROM niches WHERE is_active = 1 ORDER BY id LIMIT 1"
        ).fetchone()
        nid = str(first_niche["id"])
        renamed = rename_niche(conn, nid, "Curated Custom Niche")
        assert renamed is not None
        assert renamed["display_label"] == "Curated Custom Niche"

        # Run 2: idempotent re-run should preserve niche ID and custom_label, reuse embedding cache
        r2 = run_niche_analysis(conn, provider=provider, allow_derived_metrics=True)
        assert r2["status"] == "completed"
        assert r2["embeddings_computed"] == 0
        assert r2["embeddings_cached"] > 0

        after_niche = conn.execute(
            "SELECT id, custom_label, is_active FROM niches WHERE id = ?", (nid,)
        ).fetchone()
        assert after_niche is not None
        assert after_niche["custom_label"] == "Curated Custom Niche"
        assert after_niche["is_active"] == 1

        # History now has 2 snapshots for this niche
        snap_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM niche_metric_snapshots WHERE niche_id = ?", (nid,)
            ).fetchone()[0]
        )
        assert snap_cnt == 2
    finally:
        conn.close()

    # FastAPI V4 endpoint tests
    app = create_app(db_path=db_path, allow_derived_metrics=True)
    client = TestClient(app)

    ov = client.get("/api/niche-radar/overview")
    assert ov.status_code == 200
    ov_data = ov.json()
    assert ov_data["is_demo"] is True
    assert ov_data["kpis"]["discovered_niches"] >= 3
    assert ov_data["last_analysis"] is not None

    ls = client.get("/api/niche-radar/niches?content_type=long_form&sort_by=opportunity_score")
    assert ls.status_code == 200
    ls_data = ls.json()
    assert ls_data["total"] >= 2
    target_id = ls_data["items"][0]["id"]

    det = client.get(f"/api/niche-radar/niches/{target_id}")
    assert det.status_code == 200
    det_data = det.json()
    assert det_data["niche"]["id"] == target_id
    assert "components" in det_data["score_breakdown"]
    assert "components" in det_data["confidence_breakdown"]
    assert "segments" in det_data["creator_segments"]
    assert len(det_data["successful_videos"]) >= 1

    hist = client.get(f"/api/niche-radar/niches/{target_id}/history")
    assert hist.status_code == 200
    assert len(hist.json()["points"]) == 2

    vids = client.get(f"/api/niche-radar/niches/{target_id}/videos")
    assert vids.status_code == 200
    assert vids.json()["total"] >= 3

    pats = client.get(f"/api/niche-radar/niches/{target_id}/patterns")
    assert pats.status_code == 200
    assert "title_patterns" in pats.json()["pattern_analysis"]

    patch_res = client.patch(
        f"/api/niche-radar/niches/{target_id}",
        json={"custom_label": "Renamed Via API"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["display_label"] == "Renamed Via API"

    st = client.get("/api/niche-radar/status")
    assert st.status_code == 200
    assert st.json()["last_successful_run"] is not None

    # Verify V1-V3 endpoints remain operational
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/overview").status_code == 200
    assert client.get("/api/trends").status_code == 200
    assert client.get("/api/trends/niches").status_code == 200


def test_backward_compatible_v1_database_migration(tmp_path):
    """Ensure V4 migrate() safely upgrades a legacy V1 SQLite DB without tags_json or V4 tables."""
    db_path = tmp_path / "legacy_v1.sqlite"
    raw_conn = sqlite3.connect(db_path)
    raw_conn.row_factory = sqlite3.Row
    raw_conn.executescript(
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
        CREATE TABLE collection_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_type TEXT NOT NULL, status TEXT NOT NULL, started_at TEXT NOT NULL,
            finished_at TEXT, videos_updated INTEGER, channels_updated INTEGER,
            message TEXT, api_calls_json TEXT
        );
        INSERT INTO channels VALUES ('c1', 'Legacy Ch', NULL, 5000, 0, 10000, 5, '2026-12-15T00:00:00+00:00');
        INSERT INTO videos VALUES ('v1', 'c1', 'Legacy Video', 'Desc', '2026-12-14T00:00:00+00:00', '28', 600, NULL, 'none', '2026-12-15T00:00:00+00:00');
        """
    )
    raw_conn.commit()

    migrate(raw_conn)
    cols = {r["name"] for r in raw_conn.execute("PRAGMA table_info(videos)").fetchall()}
    assert "tags_json" in cols
    tables = {
        r["name"]
        for r in raw_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    for expected in (
        "video_embeddings",
        "video_classifications",
        "niches",
        "niche_analysis_runs",
        "video_niche_assignments",
        "niche_metric_snapshots",
    ):
        assert expected in tables
    # Legacy row preserved intact
    assert raw_conn.execute("SELECT title FROM videos WHERE id = 'v1'").fetchone()["title"] == "Legacy Video"
    raw_conn.close()


def test_cli_niches_commands(tmp_path):
    db_path = tmp_path / "cli_demo.sqlite"
    conn = connect(db_path, prune_expired=False)
    try:
        seed(conn)
        seed_v3_trajectories(conn)
        seed_v4_niches(conn)
    finally:
        conn.close()

    res = subprocess.run(
        [
            sys.executable,
            "-m",
            "yt_analytics",
            "--db",
            str(db_path),
            "niches",
            "analyze",
            "--model",
            "local-tfidf-hash-v1",
            "--allow-derived-metrics",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    assert '"status": "completed"' in res.stdout

    ls = subprocess.run(
        [
            sys.executable,
            "-m",
            "yt_analytics",
            "--db",
            str(db_path),
            "niches",
            "list",
            "--content-type",
            "long_form",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ls.returncode == 0, ls.stderr
    assert '"opportunity_score"' in ls.stdout
