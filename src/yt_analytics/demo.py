"""Synthetic API-shaped fixtures. No API requests; never mixed with your real DB."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .db import assert_db_mode, save


def seed(conn):
    assert_db_mode(conn, "demo")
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
    assert_db_mode(conn, "demo")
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


def seed_v4_niches(conn, *, now: datetime | None = None) -> int:
    """Seed deterministic synthetic V4 multi-niche dataset for Niche Radar.

    Includes distinct semantic niches with varying demand, breakout frequency,
    creator-size distributions (micro/small/emerging/established/large/hidden),
    both long-form and short-form content, multi-snapshot history, and isolated
    outliers that should remain unclassified.
    """
    assert_db_mode(conn, "demo")
    ref = now or datetime.now(timezone.utc)
    t24 = (ref - timedelta(hours=24)).isoformat()
    t12 = (ref - timedelta(hours=12)).isoformat()
    t0 = ref.isoformat()

    channels = [
        # Space Mysteries creators (micro, small, emerging)
        {
            "id": "v4_ch_space_micro",
            "snippet": {"title": "SYNTHETIC Void Astronomy"},
            "statistics": {"subscriberCount": "780", "viewCount": "45000", "videoCount": "14"},
        },
        {
            "id": "v4_ch_space_small",
            "snippet": {"title": "SYNTHETIC Cosmos Unsolved"},
            "statistics": {"subscriberCount": "6400", "viewCount": "310000", "videoCount": "28"},
        },
        {
            "id": "v4_ch_space_emg",
            "snippet": {"title": "SYNTHETIC Deep Space Files"},
            "statistics": {"subscriberCount": "42000", "viewCount": "1900000", "videoCount": "52"},
        },
        # Historical Disasters creators (small, emerging, established)
        {
            "id": "v4_ch_hist_small",
            "snippet": {"title": "SYNTHETIC Maritime Chronicles"},
            "statistics": {"subscriberCount": "4800", "viewCount": "220000", "videoCount": "19"},
        },
        {
            "id": "v4_ch_hist_emg",
            "snippet": {"title": "SYNTHETIC Archive Disasters"},
            "statistics": {"subscriberCount": "55000", "viewCount": "2800000", "videoCount": "64"},
        },
        {
            "id": "v4_ch_hist_est",
            "snippet": {"title": "SYNTHETIC History Documented"},
            "statistics": {"subscriberCount": "320000", "viewCount": "18000000", "videoCount": "140"},
        },
        # Local AI & Python Agents creators (micro, small, emerging, hidden)
        {
            "id": "v4_ch_ai_small",
            "snippet": {"title": "SYNTHETIC Indie AI Lab"},
            "statistics": {"subscriberCount": "8200", "viewCount": "410000", "videoCount": "33"},
        },
        {
            "id": "v4_ch_ai_emg",
            "snippet": {"title": "SYNTHETIC Python Agent Forge"},
            "statistics": {"subscriberCount": "36000", "viewCount": "1650000", "videoCount": "48"},
        },
        {
            "id": "v4_ch_ai_hidden",
            "snippet": {"title": "SYNTHETIC Stealth Dev"},
            "statistics": {
                "hiddenSubscriberCount": True,
                "viewCount": "190000",
                "videoCount": "15",
            },
        },
        # Minecraft Storytelling (dominated by large established creators -> lower accessibility)
        {
            "id": "v4_ch_mc_large1",
            "snippet": {"title": "SYNTHETIC MegaBlock SMP"},
            "statistics": {"subscriberCount": "2400000", "viewCount": "320000000", "videoCount": "420"},
        },
        {
            "id": "v4_ch_mc_large2",
            "snippet": {"title": "SYNTHETIC Hardcore Legends"},
            "statistics": {"subscriberCount": "1650000", "viewCount": "190000000", "videoCount": "290"},
        },
        # Short-form Deep Sea Creatures creators
        {
            "id": "v4_ch_sea_small",
            "snippet": {"title": "SYNTHETIC Abyssal Shorts"},
            "statistics": {"subscriberCount": "5200", "viewCount": "950000", "videoCount": "60"},
        },
        {
            "id": "v4_ch_sea_emg",
            "snippet": {"title": "SYNTHETIC Ocean Trench Facts"},
            "statistics": {"subscriberCount": "68000", "viewCount": "8400000", "videoCount": "110"},
        },
    ]

    def _mk_vid(
        vid: str,
        cid: str,
        title: str,
        desc: str,
        tags: list[str],
        cat: str,
        dur: str,
        pub_h: int,
        views: int,
        likes: int,
        comments: int,
    ) -> dict:
        return {
            "id": vid,
            "snippet": {
                "channelId": cid,
                "title": title,
                "description": desc,
                "tags": tags,
                "publishedAt": (ref - timedelta(hours=pub_h)).isoformat(),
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

    # (vid, cid, title, desc, tags, cat, dur, pub_h, [v24, v12, v0])
    niche_videos = [
        # --- Niche 1: Space Mysteries & Black Holes (High opportunity, strong small creator breakouts) ---
        (
            "v4_sp_1",
            "v4_ch_space_micro",
            "SYNTHETIC Why Does This Rogue Black Hole Defy Physics?",
            "Unsolved black hole mystery and rogue exoplanet anomalies observed in deep space astronomy.",
            ["black hole", "space mystery", "astronomy", "universe"],
            "28",
            "PT14M20S",
            60,
            [18000, 31000, 52000],
        ),
        (
            "v4_sp_2",
            "v4_ch_space_small",
            "SYNTHETIC The Strangest Space Mystery Nobody Talks About",
            "Deep space anomaly near a supermassive black hole explained with astrophysics evidence.",
            ["space mystery", "black hole", "deep space", "astrophysics"],
            "28",
            "PT16M10S",
            72,
            [32000, 48000, 74000],
        ),
        (
            "v4_sp_3",
            "v4_ch_space_emg",
            "SYNTHETIC What Happens Inside a Spinning Black Hole? Explained",
            "Space mystery documentary exploring event horizons, hawking radiation, and deep space physics.",
            ["black hole", "space mystery", "explained", "astronomy"],
            "28",
            "PT18M45S",
            96,
            [64000, 79000, 98000],
        ),
        (
            "v4_sp_4",
            "v4_ch_space_small",
            "SYNTHETIC 5 Unsolved Deep Space Mysteries Astronomers Cannot Explain",
            "Exploring five unexplained space mysteries, dark matter voids, and rogue black holes.",
            ["space mystery", "unsolved", "astronomy", "black hole"],
            "28",
            "PT12M30S",
            110,
            [24000, 33000, 46000],
        ),
        (
            "v4_sp_5",
            "v4_ch_space_emg",
            "SYNTHETIC The Hidden Planet Mystery at the Edge of Our Solar System",
            "Deep space astronomy investigation into Planet Nine and strange orbital anomalies.",
            ["space mystery", "planet nine", "astronomy", "deep space"],
            "28",
            "PT15M00S",
            130,
            [41000, 49000, 61000],
        ),
        # --- Niche 2: Historical Disasters & Shipwrecks ---
        (
            "v4_hi_1",
            "v4_ch_hist_small",
            "SYNTHETIC The Untold Story of the Deadliest Shipwreck Disaster in History",
            "Historical disaster documentary reconstructing the forgotten maritime shipwreck expedition.",
            ["historical disaster", "shipwreck", "maritime history", "documentary"],
            "27",
            "PT22M15S",
            80,
            [26000, 39000, 58000],
        ),
        (
            "v4_hi_2",
            "v4_ch_hist_emg",
            "SYNTHETIC What Happened to the Lost Arctic Shipwreck Expedition?",
            "Documentary investigation into a tragic historical disaster and vanished maritime crew.",
            ["shipwreck", "historical disaster", "documentary", "history"],
            "27",
            "PT26M40S",
            100,
            [45000, 56000, 71000],
        ),
        (
            "v4_hi_3",
            "v4_ch_hist_est",
            "SYNTHETIC Inside the Worst Maritime Shipwreck Disaster of the 19th Century",
            "Full historical disaster chronicle of the doomed ocean liner shipwreck and rescue.",
            ["shipwreck", "maritime disaster", "history", "documentary"],
            "27",
            "PT28M00S",
            120,
            [82000, 91000, 104000],
        ),
        (
            "v4_hi_4",
            "v4_ch_hist_small",
            "SYNTHETIC Why This Forgotten Shipwreck Changed Maritime Safety Forever",
            "How a catastrophic historical shipwreck disaster reshaped modern ocean navigation.",
            ["shipwreck", "historical disaster", "maritime history"],
            "27",
            "PT19M10S",
            140,
            [15000, 21000, 29000],
        ),
        # --- Niche 3: Local AI & Python Agents ---
        (
            "v4_ai_1",
            "v4_ch_ai_small",
            "SYNTHETIC How to Build Local AI Agents in Python Step-by-Step Tutorial",
            "Complete tutorial building local LLM AI agents with Python, SQLite, and tool calling.",
            ["local ai", "python agents", "llm tutorial", "ai coding"],
            "28",
            "PT14M50S",
            54,
            [19000, 34000, 56000],
        ),
        (
            "v4_ai_2",
            "v4_ch_ai_emg",
            "SYNTHETIC Local AI Agents vs Cloud LLMs Compared in Python",
            "Benchmark comparison of local LLM AI agents running on consumer GPUs with Python.",
            ["local ai", "python agents", "llm", "benchmark"],
            "28",
            "PT13M20S",
            70,
            [28000, 40000, 59000],
        ),
        (
            "v4_ai_3",
            "v4_ch_ai_hidden",
            "SYNTHETIC 7 Python Local AI Agent Patterns You Didn't Know",
            "Practical local AI agent architecture patterns in Python for offline LLM workflows.",
            ["local ai", "python agents", "llm", "tutorial"],
            "28",
            "PT11M40S",
            88,
            [14000, 21000, 31000],
        ),
        (
            "v4_ai_4",
            "v4_ch_ai_small",
            "SYNTHETIC Build a Local Python AI Research Agent From Scratch",
            "Step-by-step Python tutorial for local AI agents with semantic embeddings and SQLite.",
            ["python agents", "local ai", "tutorial", "llm"],
            "28",
            "PT17M10S",
            105,
            [22000, 30000, 42000],
        ),
        # --- Niche 4: Minecraft Hardcore Storytelling (Large-creator dominated) ---
        (
            "v4_mc_1",
            "v4_ch_mc_large1",
            "SYNTHETIC I Survived 100 Days in Minecraft Hardcore Apocalypse",
            "Minecraft hardcore 100 days survival storytelling challenge building an underground empire.",
            ["minecraft", "100 days", "hardcore", "storytelling"],
            "20",
            "PT34M00S",
            90,
            [380000, 410000, 445000],
        ),
        (
            "v4_mc_2",
            "v4_ch_mc_large1",
            "SYNTHETIC I Survived 100 Days in Minecraft Hardcore Frozen Ocean",
            "Minecraft hardcore 100 days survival story across frozen ocean biomes and boss fights.",
            ["minecraft", "100 days", "hardcore", "minecraft story"],
            "20",
            "PT38M15S",
            120,
            [420000, 440000, 462000],
        ),
        (
            "v4_mc_3",
            "v4_ch_mc_large2",
            "SYNTHETIC How I Survived 100 Days in Minecraft Hardcore Desert",
            "Hardcore Minecraft 100 days storytelling episode surviving extreme desert challenges.",
            ["minecraft", "hardcore", "100 days", "gameplay"],
            "20",
            "PT31M45S",
            150,
            [310000, 322000, 335000],
        ),
        (
            "v4_mc_4",
            "v4_ch_mc_large1",
            "SYNTHETIC 100 Days in Minecraft Hardcore Skyblock Challenge",
            "Minecraft hardcore skyblock 100 days survival story from a single floating island.",
            ["minecraft", "100 days", "hardcore", "skyblock"],
            "20",
            "PT36M20S",
            180,
            [390000, 398000, 408000],
        ),
        # --- Niche 5: Short-Form Deep Sea Creatures (<=180s Shorts) ---
        (
            "v4_sea_1",
            "v4_ch_sea_small",
            "SYNTHETIC The Strangest Deep Sea Creature Ever Filmed #shorts",
            "Bizarre bioluminescent deep sea creature discovered in the Mariana Trench.",
            ["deep sea", "ocean creatures", "mariana trench", "marine biology"],
            "28",
            "PT48S",
            36,
            [45000, 78000, 125000],
        ),
        (
            "v4_sea_2",
            "v4_ch_sea_emg",
            "SYNTHETIC Why Deep Sea Creatures Look So Terrifying",
            "Deep sea marine biology explained in 55 seconds: pressure, darkness, and abyssal creatures.",
            ["deep sea", "ocean creatures", "marine biology", "abyss"],
            "28",
            "PT55S",
            48,
            [62000, 94000, 138000],
        ),
        (
            "v4_sea_3",
            "v4_ch_sea_small",
            "SYNTHETIC 3 Deep Sea Trench Creatures Scientists Barely Understand",
            "Mysterious deep sea creatures surviving miles beneath the ocean surface.",
            ["deep sea", "mariana trench", "ocean creatures"],
            "28",
            "PT52S",
            64,
            [38000, 61000, 92000],
        ),
        (
            "v4_sea_4",
            "v4_ch_sea_emg",
            "SYNTHETIC What Lives at the Bottom of the Deep Sea Trench?",
            "Exploring extreme deep sea creatures and hydrothermal vent ecosystems in the ocean trench.",
            ["deep sea", "ocean trench", "ocean creatures", "marine biology"],
            "28",
            "PT59S",
            82,
            [51000, 72000, 98000],
        ),
        # --- Isolated Outliers (should remain unclassified) ---
        (
            "v4_out_1",
            "v4_ch_ai_hidden",
            "SYNTHETIC Sourdough Bread Fermentation Crumb Texture Notes",
            "Artisan baking notes on hydration ratios and cast iron oven spring.",
            ["sourdough", "baking", "bread"],
            "22",
            "PT9M30S",
            95,
            [1200, 1250, 1310],
        ),
        (
            "v4_out_2",
            "v4_ch_hist_est",
            "SYNTHETIC Vintage Mechanical Watch Balance Wheel Lubrication",
            "Horology workbench restoration of a 1962 Swiss mechanical wristwatch caliber.",
            ["watchmaking", "horology", "vintage watch"],
            "26",
            "PT16M00S",
            115,
            [4100, 4250, 4400],
        ),
    ]

    # Baseline peer videos for small creators so channel-relative breakouts are genuine (CRP >= 3x)
    baseline_peers: list[tuple[str, str, str, str, list[str], str, str, int, int]] = []
    peer_specs = [
        ("v4_ch_space_micro", "Space Telemetry Log", "28", "PT12M", 850),
        ("v4_ch_space_small", "Weekly Astronomy Q&A", "28", "PT14M", 3200),
        ("v4_ch_hist_small", "Maritime Map Review", "27", "PT18M", 2900),
        ("v4_ch_ai_small", "Python CLI Tip", "28", "PT13M", 3100),
        ("v4_ch_sea_small", "Ocean Fact Clip", "28", "PT45S", 6500),
    ]
    baselines: dict[str, list[str]] = {}
    for cid, base_title, cat, dur, base_views in peer_specs:
        baselines[cid] = []
        for idx in range(4):
            pid = f"v4_peer_{cid}_{idx}"
            baselines[cid].append(pid)
            baseline_peers.append(
                (
                    pid,
                    cid,
                    f"SYNTHETIC {base_title} #{idx + 1}",
                    f"Routine channel upload for {base_title} baseline.",
                    [],
                    cat,
                    dur,
                    200 + idx * 36,
                    base_views + idx * 180,
                )
            )
    # Include main videos in channel baselines too
    for vid, cid, *_ in niche_videos:
        if cid in baselines:
            baselines[cid].append(vid)

    for snap_idx, stamp in enumerate((t24, t12, t0)):
        snap_batch = []
        for vid, cid, title, desc, tags, cat, dur, pub_h, series in niche_videos:
            v_cnt = series[snap_idx]
            snap_batch.append(
                _mk_vid(
                    vid,
                    cid,
                    title,
                    desc,
                    tags,
                    cat,
                    dur,
                    pub_h,
                    v_cnt,
                    max(20, int(v_cnt * 0.045)),
                    max(5, int(v_cnt * 0.004)),
                )
            )
        for pid, cid, title, desc, tags, cat, dur, pub_h, base_v in baseline_peers:
            v_cnt = base_v + snap_idx * 40
            snap_batch.append(
                _mk_vid(pid, cid, title, desc, tags, cat, dur, pub_h, v_cnt, 60, 8)
            )
        save(
            conn,
            snap_batch,
            channels,
            observed_at=stamp,
            discovery_ids=[x[0] for x in niche_videos] if snap_idx == 2 else (),
            source="SYNTHETIC_V4_NICHE_DEMO",
            baseline=baselines if snap_idx == 2 else None,
        )

    return len(niche_videos) + len(baseline_peers)
