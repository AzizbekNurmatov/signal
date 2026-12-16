import csv
import io
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from signal_api.app import create_app
from yt_analytics.api import YouTubeClient
from yt_analytics.db import connect, save
from yt_analytics.demo import seed


@pytest.fixture(autouse=True)
def _enable_synthetic_derived_metrics(monkeypatch):
    """Enable derived metrics on isolated synthetic test fixtures (disabled by default in prod)."""
    monkeypatch.setenv("YT_ALLOW_DERIVED_METRICS", "true")


@pytest.fixture
def demo_db(tmp_path):
    db_path = tmp_path / "demo_api.sqlite"
    conn = connect(db_path)
    seed(conn)
    conn.close()
    return db_path


@pytest.fixture
def client(demo_db):
    app = create_app(db_path=demo_db)
    with TestClient(app) as test_client:
        yield test_client


def test_health_overview_and_filters(client):
    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["videos"] == 24
    assert health["channels"] == 3

    overview = client.get("/api/overview").json()
    assert overview["kpis"]["total_videos"] == 24
    assert overview["kpis"]["discovered_videos"] == 24
    assert overview["kpis"]["total_channels"] == 3
    assert overview["kpis"]["videos_with_interval_growth"] == 24
    assert overview["trending_metric_used"] == "interval_views_per_hour"
    assert len(overview["top_breakout"]) == 6
    assert len(overview["format_breakdown"]) == 2

    filters = client.get("/api/filters").json()
    assert any(c["id"] == "28" and c["name"] == "Science & Technology" for c in filters["categories"])
    assert len(filters["sources"]) == 1


def test_videos_search_filter_sort_and_pagination(client):
    # Filter by duration bucket (long-form >180s)
    res = client.get("/api/videos", params={"duration_bucket": ">180s", "page_size": 5}).json()
    assert res["total"] == 12
    assert len(res["items"]) == 5
    assert res["total_pages"] == 3
    assert all(v["duration_bucket"] == ">180s" for v in res["items"])

    # Search by title
    search = client.get("/api/videos", params={"q": "Space"}).json()
    assert search["total"] == 8
    assert all("Space" in v["title"] for v in search["items"])

    # Breakout view returns only videos with channel_relative_performance sorted desc
    breakout = client.get("/api/videos", params={"view": "breakout"}).json()
    assert breakout["total"] == 24
    crps = [v["channel_relative_performance"] for v in breakout["items"]]
    assert all(x is not None for x in crps)
    assert crps == sorted(crps, reverse=True)


def test_video_detail_snapshots_and_baseline_peers(client):
    detail = client.get("/api/videos/demo_video_0_0").json()
    assert detail["video"]["id"] == "demo_video_0_0"
    assert detail["channel"]["id"] == "demo_channel_0"
    assert len(detail["snapshots"]) == 2
    assert detail["snapshots"][0]["interval_views_per_hour"] is None
    assert detail["snapshots"][1]["delta_views"] == 500
    assert detail["snapshots"][1]["interval_views_per_hour"] == pytest.approx(500 / 6, rel=1e-2)
    assert len(detail["baseline_peers"]) == 3

    missing = client.get("/api/videos/nonexistent")
    assert missing.status_code == 404


def test_channels_list_and_detail(client):
    channels = client.get("/api/channels", params={"sort_by": "subscriber_count"}).json()
    assert channels["total"] == 3
    subs = [c["subscriber_count"] for c in channels["items"]]
    assert subs == sorted(subs, reverse=True)

    detail = client.get("/api/channels/demo_channel_0").json()
    assert detail["channel"]["tracked_videos"] == 8
    assert len(detail["snapshots"]) == 2
    assert len(detail["videos"]) == 8

    assert client.get("/api/channels/unknown").status_code == 404


def test_watchlist_persistence_and_filtering(client):
    # Add video and channel
    r1 = client.put("/api/watchlist/videos/demo_video_0_0", json={"notes": "Strong breakout"})
    assert r1.status_code == 200
    assert r1.json()["watchlisted"] is True

    r2 = client.put("/api/watchlist/channels/demo_channel_0", json={"notes": "Track uploads"})
    assert r2.status_code == 200

    wl = client.get("/api/watchlist").json()
    assert [v["id"] for v in wl["videos"]] == ["demo_video_0_0"]
    assert wl["videos"][0]["watchlist_notes"] == "Strong breakout"
    assert [c["id"] for c in wl["channels"]] == ["demo_channel_0"]

    # Filter videos by watchlisted
    only_wl = client.get("/api/videos", params={"watchlisted": "true"}).json()
    assert only_wl["total"] == 1
    assert only_wl["items"][0]["id"] == "demo_video_0_0"

    # Remove
    assert client.delete("/api/watchlist/videos/demo_video_0_0").status_code == 200
    assert client.delete("/api/watchlist/channels/demo_channel_0").status_code == 200
    wl_after = client.get("/api/watchlist").json()
    assert wl_after["videos"] == []
    assert wl_after["channels"] == []

    # 404 for unknown
    assert client.put("/api/watchlist/videos/missing").status_code == 404
    assert client.put("/api/watchlist/channels/missing").status_code == 404


def test_csv_export_respects_filters(client):
    res = client.get(
        "/api/export/videos.csv",
        params={"q": "Space", "duration_bucket": "<=180s"},
    )
    assert res.status_code == 200
    assert "text/csv" in res.headers["content-type"]
    rows = list(csv.DictReader(io.StringIO(res.text)))
    assert len(rows) == 4
    assert all("Space" in row["title"] and row["duration_bucket"] == "<=180s" for row in rows)

    ch_res = client.get("/api/export/channels.csv", params={"q": "channel 1"})
    assert ch_res.status_code == 200
    ch_rows = list(csv.DictReader(io.StringIO(ch_res.text)))
    assert len(ch_rows) == 1


def test_manual_refresh_accumulates_snapshots(tmp_path):
    db_path = tmp_path / "refresh_test.sqlite"
    conn = connect(db_path)
    now = datetime.now(timezone.utc)
    pub = (now - timedelta(hours=12)).isoformat()
    v1_initial = {
        "id": "vid1",
        "snippet": {
            "channelId": "ch1",
            "title": "Test Video",
            "categoryId": "28",
            "publishedAt": pub,
            "liveBroadcastContent": "none",
        },
        "statistics": {"viewCount": "1000", "likeCount": "50", "commentCount": "5"},
        "contentDetails": {"duration": "PT5M"},
    }
    ch1 = {
        "id": "ch1",
        "snippet": {"title": "Test Channel"},
        "statistics": {"subscriberCount": "5000", "viewCount": "100000", "videoCount": "10"},
        "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}},
    }
    save(conn, [v1_initial], [ch1], observed_at=(now - timedelta(hours=2)).isoformat(), discovery_ids=["vid1"])
    conn.close()

    v1_updated = {
        **v1_initial,
        "statistics": {"viewCount": "1400", "likeCount": "70", "commentCount": "8"},
    }

    def fake_response(payload):
        m = Mock(status_code=200, ok=True)
        m.json.return_value = payload
        return m

    def client_factory():
        session = Mock()
        session.get.side_effect = [
            fake_response({"items": [v1_updated]}),
            fake_response({"items": [ch1]}),
        ]
        return YouTubeClient("fake-key", session)

    app = create_app(db_path=db_path, client_factory=client_factory)
    with TestClient(app) as test_client:
        trigger = test_client.post("/api/refresh").json()
        assert trigger["accepted"] is True

        # Wait briefly for background thread to finish
        for _ in range(30):
            status = test_client.get("/api/refresh/status").json()
            if not status["is_running"] and status["latest_run"]["status"] != "running":
                break
            time.sleep(0.05)

        assert status["latest_run"]["status"] == "completed"
        assert status["latest_run"]["videos_updated"] == 1
        assert status["latest_run"]["api_calls"] == {"videos": 1, "channels": 1}

        detail = test_client.get("/api/videos/vid1").json()
        assert len(detail["snapshots"]) == 2
        assert detail["video"]["view_count"] == 1400
        assert detail["video"]["interval_views_per_hour"] is not None
