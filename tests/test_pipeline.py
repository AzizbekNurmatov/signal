from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pandas as pd
import pytest

from yt_analytics.analytics import load_metrics, validate
from yt_analytics.api import APIError, YouTubeClient
from yt_analytics.db import connect, duration_seconds, prune, save
from yt_analytics.demo import seed
from yt_analytics.ingest import discover, refresh


@pytest.fixture(autouse=True)
def _enable_synthetic_derived_metrics(monkeypatch):
    """Enable derived metrics on isolated synthetic test fixtures (disabled by default in prod)."""
    monkeypatch.setenv("YT_ALLOW_DERIVED_METRICS", "true")


@pytest.fixture
def conn(tmp_path):
    connection = connect(tmp_path / "test.sqlite")
    yield connection
    connection.close()


def video(vid="v1", views=1000, published=None):
    return {
        "id": vid,
        "snippet": {
            "channelId": "c1",
            "title": "Example",
            "categoryId": "28",
            "publishedAt": published
            or (datetime.now(timezone.utc) - timedelta(hours=10)).isoformat(),
            "liveBroadcastContent": "none",
        },
        "statistics": {"viewCount": str(views), "likeCount": "50", "commentCount": "10"},
        "contentDetails": {"duration": "PT8M"},
    }


def channel(hidden=False):
    return {
        "id": "c1",
        "snippet": {"title": "Example channel"},
        "statistics": {"hiddenSubscriberCount": hidden, "subscriberCount": "100"},
        "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}},
    }


def response(payload, status=200):
    result = Mock(status_code=status, ok=status < 400)
    result.json.return_value = payload
    return result


def test_observed_growth_and_idempotent_metadata(conn):
    now = datetime.now(timezone.utc)
    pub = (now - timedelta(hours=10)).isoformat()
    save(
        conn,
        [video(views=600, published=pub)],
        [channel()],
        observed_at=(now - timedelta(hours=2)).isoformat(),
    )
    save(conn, [video(views=1000, published=pub)], [channel()], observed_at=now.isoformat())
    save(conn, [video(views=1000, published=pub)], [channel()], observed_at=now.isoformat())
    assert conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM video_snapshots").fetchone()[0] == 2
    row = load_metrics(conn).iloc[0]
    assert row.avg_views_per_hour == pytest.approx(100)
    assert row.interval_views_per_hour == pytest.approx(200)
    assert row.views_to_subscriber_ratio == pytest.approx(10)
    assert row.engagement_pct == pytest.approx(6)


def test_missing_hidden_zero_and_future_stay_unavailable(conn):
    v = video(views=0, published=(datetime.now(timezone.utc) + timedelta(hours=2)).isoformat())
    v["statistics"].pop("likeCount")
    save(conn, [v], [channel(hidden=True)])
    row = load_metrics(conn).iloc[0]
    for field in (
        "subscriber_count",
        "engagement_pct",
        "views_to_subscriber_ratio",
        "avg_views_per_hour",
        "interval_views_per_hour",
        "channel_relative_performance",
    ):
        assert pd.isna(row[field])


def test_channel_comparison_excludes_target_and_requires_three_peers(conn):
    seed(conn)
    df = load_metrics(conn)
    target = df[df.id == "demo_video_0_0"].iloc[0]
    peers = df[df.id.isin(["demo_video_0_1", "demo_video_0_2", "demo_video_0_3"])]
    assert target.baseline_peer_count == 3
    assert target.channel_relative_performance == pytest.approx(
        target.avg_views_per_hour / peers.avg_views_per_hour.median()
    )
    with conn:
        conn.execute("DELETE FROM baseline_members WHERE video_id='demo_video_0_3'")
    assert pd.isna(
        load_metrics(conn).set_index("id").loc["demo_video_0_0", "channel_relative_performance"]
    )
    assert validate(df)["unique_videos"]


def test_retention_cascades_old_video_data(conn):
    now = datetime.now(timezone.utc)
    old = (now - timedelta(days=31)).isoformat()
    save(
        conn, [video()], [channel()], observed_at=old, discovery_ids=["v1"], baseline={"c1": ["v1"]}
    )
    prune(conn, now)
    for table in (
        "videos",
        "channels",
        "video_snapshots",
        "channel_snapshots",
        "discoveries",
        "baseline_members",
    ):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_negative_view_correction_is_not_growth(conn):
    now = datetime.now(timezone.utc)
    save(conn, [video(views=1000)], [channel()], observed_at=(now - timedelta(hours=1)).isoformat())
    save(conn, [video(views=900)], [channel()], observed_at=now.isoformat())
    assert pd.isna(load_metrics(conn).iloc[0].interval_views_per_hour)


def test_pagination_and_50_id_batching():
    session = Mock()
    session.get.side_effect = [
        response({"items": [{"id": 1}], "nextPageToken": "next"}),
        response({"items": [{"id": 2}]}),
        response({"items": []}),
        response({"items": []}),
    ]
    client = YouTubeClient("not-a-real-secret", session)
    assert len(list(client.pages("search", pages=4, part="snippet"))) == 2
    assert session.get.call_args_list[1].kwargs["params"]["pageToken"] == "next"
    client.videos([str(i) for i in range(51)] + ["0"])
    assert len(session.get.call_args_list[2].kwargs["params"]["id"].split(",")) == 50
    assert session.get.call_args_list[3].kwargs["params"]["id"] == "50"


def test_quota_error_not_retried_and_secret_not_exposed():
    session = Mock()
    session.get.return_value = response(
        {"error": {"message": "secret-value", "errors": [{"reason": "quotaExceeded"}]}}, 403
    )
    with pytest.raises(APIError) as exc:
        YouTubeClient("secret-value", session).get("videos")
    assert "secret-value" not in str(exc.value)
    assert session.get.call_count == 1


def test_transient_retry(monkeypatch):
    monkeypatch.setattr("yt_analytics.api.time.sleep", lambda _: None)
    session = Mock()
    session.get.side_effect = [response({}, 503), response({"items": []})]
    assert YouTubeClient("test", session).get("videos") == {"items": []}
    assert session.get.call_count == 2


def test_real_ingestion_path_with_simulated_api_and_refresh(conn):
    session = Mock()
    session.get.side_effect = [
        response({"items": [{"id": {"videoId": "v1"}}, {"id": {"videoId": "v1"}}]}),
        response({"items": [video()]}),
        response({"items": [channel()]}),
        response({"items": [{"contentDetails": {"videoId": f"peer{i}"}} for i in range(3)]}),
        response({"items": [video(f"peer{i}") for i in range(3)]}),
    ]
    client = YouTubeClient("test", session)
    found, total, warnings = discover(client, conn, category="28")
    assert (found, total, warnings) == (1, 4, [])
    assert conn.execute("SELECT COUNT(*) FROM discoveries").fetchone()[0] == 1
    assert load_metrics(conn).set_index("id").loc["v1", "baseline_peer_count"] == 3
    # v1 becomes unavailable; peers stay available.
    session.get.side_effect = [
        response({"items": [video(f"peer{i}") for i in range(3)]}),
        response({"items": [channel()]}),
    ]
    assert refresh(client, conn) == 3
    assert conn.execute("SELECT COUNT(*) FROM discoveries").fetchone()[0] == 0


def test_duration_days_hours_and_seconds():
    assert duration_seconds("P1DT2H3M4S") == 93784
    assert duration_seconds(None) is None
