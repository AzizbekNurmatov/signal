"""Synthetic API-shaped fixtures. No API requests; never mixed with your real DB."""

from __future__ import annotations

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


def seed_v3_trajectories(conn, *, now: datetime | None = None) -> int:
    """Seed isolated synthetic multi-snapshot trajectories covering all V3 trend classes:
    - breakout (small channel outperforming >=3 peers)
    - accelerating (3+ snapshots with sharp velocity & acceleration increase)
    - emerging (increasing velocity with meaningful absolute gain)
    - sustained (consistently high velocity across >=12h span)
    - declining (dropping velocity across comparable intervals)
    - insufficient_data (single snapshot)
    """
    ref = now or datetime.now(timezone.utc)
    channels = [
        {
            "id": "syn_ch_small",
            "snippet": {"title": "SYNTHETIC Indie Robotics"},
            "statistics": {"subscriberCount": "18000", "viewCount": "350000", "videoCount": "25"},
        },
        {
            "id": "syn_ch_mid",
            "snippet": {"title": "SYNTHETIC Science Deep Dive"},
            "statistics": {"subscriberCount": "250000", "viewCount": "4500000", "videoCount": "90"},
        },
    ]

    def _vid(vid, cid, title, cat, dur, pub_hours_ago, views, likes=120, comments=20):
        return {
            "id": vid,
            "snippet": {
                "channelId": cid,
                "title": title,
                "publishedAt": (ref - timedelta(hours=pub_hours_ago)).isoformat(),
                "categoryId": cat,
                "liveBroadcastContent": "none",
            },
            "contentDetails": {"duration": dur},
            "statistics": {
                "viewCount": str(views),
                "likeCount": str(likes),
                "commentCount": str(comments),
            },
        }

    # Timestamps: -24h, -12h, -6h, 0h
    t24 = (ref - timedelta(hours=24)).isoformat()
    t12 = (ref - timedelta(hours=12)).isoformat()
    t6 = (ref - timedelta(hours=6)).isoformat()
    t0 = ref.isoformat()

    # Baseline peers for syn_ch_small (4 long-form peers with modest ~20 VPH)
    peer_defs = [
        ("syn_peer_1", "syn_ch_small", "SYNTHETIC Peer Build 1", "28", "PT10M", 120, 2400),
        ("syn_peer_2", "syn_ch_small", "SYNTHETIC Peer Build 2", "28", "PT11M", 140, 2800),
        ("syn_peer_3", "syn_ch_small", "SYNTHETIC Peer Build 3", "28", "PT9M", 160, 3200),
        ("syn_peer_4", "syn_ch_small", "SYNTHETIC Peer Build 4", "28", "PT12M", 180, 3600),
    ]

    # Snapshot trajectories: (vid, cid, title, cat, dur, pub_h, [v_24, v_12, v_6, v_0], source)
    trajectories = [
        # Small-channel breakout: 15,000 views in 30h -> 500 VPH vs ~20 VPH peer median (~25x)
        (
            "syn_breakout",
            "syn_ch_small",
            "SYNTHETIC Homemade Quadruped Robot",
            "28",
            "PT10M30S",
            30,
            [3000, 7000, 10500, 15000],
            "search:robotics:category=28:region=US",
        ),
        # Accelerating: vph jumps 100 -> 200 -> 600 VPH (+66.7 VPH/hr accel)
        (
            "syn_accelerating",
            "syn_ch_mid",
            "SYNTHETIC Quantum Battery Breakthrough",
            "28",
            "PT12M",
            48,
            [4000, 5200, 6400, 10000],
            "search:quantum computing:category=28:region=US",
        ),
        # Emerging: vph rises 80 -> 108 VPH (ratio 1.35x, +648 views)
        (
            "syn_emerging",
            "syn_ch_mid",
            "SYNTHETIC Fusion Reactor Update",
            "28",
            "PT8M",
            72,
            [5000, 5960, 6440, 7088],
            "search:fusion energy:category=28:region=US",
        ),
        # Sustained: steady 200 VPH across 24h span
        (
            "syn_sustained",
            "syn_ch_mid",
            "SYNTHETIC Orbital Mechanics Explained",
            "27",
            "PT15M",
            96,
            [10000, 12400, 13600, 14800],
            "search:orbital mechanics:category=27:region=US",
        ),
        # Declining: vph drops 300 -> 100 -> 40 VPH (ratio 0.40x)
        (
            "syn_declining",
            "syn_ch_mid",
            "SYNTHETIC Weekly Tech Recap",
            "28",
            "PT2M",
            60,
            [20000, 23600, 24200, 24440],
            "search:tech news:category=28:region=US",
        ),
    ]

    for idx, stamp in enumerate((t24, t12, t6, t0)):
        snap_videos = []
        for pid, cid, title, cat, dur, pub_h, base_v in peer_defs:
            snap_videos.append(_vid(pid, cid, title, cat, dur, pub_h, base_v + idx * 30))
        for vid, cid, title, cat, dur, pub_h, series, _src in trajectories:
            snap_videos.append(_vid(vid, cid, title, cat, dur, pub_h, series[idx]))
        save(
            conn,
            snap_videos,
            channels,
            observed_at=stamp,
            baseline=(
                {"syn_ch_small": [p[0] for p in peer_defs] + ["syn_breakout"]}
                if idx == 3
                else None
            ),
        )

    # Single-snapshot video for insufficient_data testing
    insufficient = _vid(
        "syn_insufficient",
        "syn_ch_mid",
        "SYNTHETIC Brand New Upload",
        "27",
        "PT6M",
        4,
        400,
    )
    save(
        conn,
        [insufficient],
        channels,
        observed_at=t0,
        discovery_ids=["syn_insufficient"],
        source="search:orbital mechanics:category=27:region=US",
    )

    # Record discovery sources per trajectory
    with conn:
        for vid, _cid, _t, _cat, _d, _ph, _s, src in trajectories:
            conn.execute(
                """
                INSERT INTO discoveries (video_id, source, first_seen_at, last_seen_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(video_id, source) DO UPDATE SET last_seen_at = excluded.last_seen_at
                """,
                (vid, src, t24, t0),
            )
    return len(peer_defs) + len(trajectories) + 1
