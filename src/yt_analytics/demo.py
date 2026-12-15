"""Synthetic API-shaped fixtures. No API requests; never mixed with your real DB."""

from datetime import datetime, timedelta, timezone

from .db import save


def seed(conn):
    now = datetime.now(timezone.utc)
    channels, videos, baselines = [], [], {}
    for c in range(3):
        cid = f"demo_channel_{c}"
        channels.append(
            {
                "id": cid,
                "snippet": {"title": f"SYNTHETIC channel {c + 1}"},
                "statistics": {
                    "subscriberCount": str(10000 * (c + 1)),
                    "viewCount": "900000",
                    "videoCount": "8",
                },
            }
        )
        baselines[cid] = []
        for v in range(8):
            vid = f"demo_video_{c}_{v}"
            baselines[cid].append(vid)
            videos.append(
                {
                    "id": vid,
                    "snippet": {
                        "channelId": cid,
                        "title": f"SYNTHETIC {'Space' if c == 0 else 'Tech'} story {v + 1}",
                        "publishedAt": (now - timedelta(hours=48 + 24 * v)).isoformat(),
                        "categoryId": "28",
                        "liveBroadcastContent": "none",
                    },
                    "contentDetails": {"duration": "PT8M30S" if v < 4 else "PT45S"},
                    "statistics": {
                        "viewCount": str((1000 + v * 200) * (c + 1) * (12 if v == 0 else 1)),
                        "likeCount": str(100 + v * 10),
                        "commentCount": str(10 + v),
                    },
                }
            )
    prior = [
        {
            **v,
            "statistics": {
                **v["statistics"],
                "viewCount": str(int(v["statistics"]["viewCount"]) - 500),
            },
        }
        for v in videos
    ]
    save(conn, prior, channels, observed_at=(now - timedelta(hours=6)).isoformat())
    save(
        conn,
        videos,
        channels,
        observed_at=now.isoformat(),
        discovery_ids=[v["id"] for v in videos],
        source="SYNTHETIC_DEMO",
        baseline=baselines,
    )
    return len(videos)
