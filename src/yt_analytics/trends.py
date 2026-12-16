"""Deterministic trend classification and niche/topic trend intelligence for Signal V3."""

from __future__ import annotations

import math
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd

from .config import TrendThresholds, load_trend_thresholds

VALID_TREND_CLASSES = (
    "breakout",
    "accelerating",
    "emerging",
    "sustained",
    "declining",
    "stable",
    "insufficient_data",
    "disabled_by_compliance",
)


def _is_valid_num(val: Any) -> bool:
    if val is None:
        return False
    try:
        return not (math.isnan(float(val)) or math.isinf(float(val)))
    except (TypeError, ValueError):
        return False


def classify_trend(
    row: dict[str, Any],
    *,
    thresholds: TrendThresholds | None = None,
    allow_derived_metrics: bool = True,
) -> tuple[str, str]:
    """Deterministically classify a video's trend state from observed snapshots and channel baseline.

    Returns (classification, human_readable_reason).
    Never fabricates observations or labels low-volume noise as a trend.
    """
    if not allow_derived_metrics:
        return (
            "disabled_by_compliance",
            "Derived metrics are disabled until YT_ALLOW_DERIVED_METRICS=true is configured.",
        )

    th = thresholds or load_trend_thresholds()

    snap_count = int(row.get("snapshot_count") or 0)
    view_count = row.get("view_count")
    age_hours = row.get("age_hours")
    avg_vph = row.get("avg_views_per_hour")
    recent_vph = row.get("recent_velocity_vph")
    prev_vph = row.get("previous_velocity_vph")
    vel_ratio = row.get("velocity_ratio")
    accel = row.get("view_acceleration")
    views_gained = row.get("views_gained_latest")
    interval_hours = row.get("interval_hours")
    span_hours = row.get("observation_span_hours")
    crp = row.get("channel_relative_performance")
    peer_count = int(row.get("baseline_peer_count") or 0)
    is_small_breakout = bool(row.get("is_small_channel_breakout"))

    has_valid_views = _is_valid_num(view_count) and float(view_count) >= th.breakout_min_views

    # 1. Breakout: significantly outperforming same-channel, same-format peer baseline.
    if (
        _is_valid_num(crp)
        and float(crp) >= th.breakout_min_crp
        and peer_count >= th.breakout_min_peers
        and has_valid_views
    ):
        prefix = "Small-channel breakout" if is_small_breakout else "Channel breakout"
        if snap_count >= th.min_snapshots_for_trend and _is_valid_num(recent_vph):
            return (
                "breakout",
                f"{prefix}: {float(crp):.2f}x median of {peer_count} channel peers "
                f"({float(recent_vph):.1f} observed VPH).",
            )
        return (
            "breakout",
            f"{prefix}: {float(crp):.2f}x median of {peer_count} channel peers "
            f"(lifetime baseline; {snap_count} snapshot).",
        )

    # For velocity-based classifications, require minimum snapshots, elapsed time, and valid velocity.
    if (
        snap_count < th.min_snapshots_for_trend
        or not _is_valid_num(interval_hours)
        or float(interval_hours) < th.min_elapsed_hours
        or not _is_valid_num(recent_vph)
    ):
        if snap_count < th.min_snapshots_for_trend:
            return (
                "insufficient_data",
                f"Needs >= {th.min_snapshots_for_trend} snapshots (currently {snap_count}).",
            )
        if not _is_valid_num(interval_hours) or float(interval_hours) < th.min_elapsed_hours:
            return (
                "insufficient_data",
                f"Observation interval under {th.min_elapsed_hours:g}h minimum.",
            )
        return (
            "insufficient_data",
            "Observed velocity unavailable (missing stats or negative view correction).",
        )

    r_vph = float(recent_vph)
    gained = float(views_gained) if _is_valid_num(views_gained) else 0.0
    has_volume = gained >= th.min_views_gained and r_vph >= th.min_recent_vph

    # 2. Accelerating: sustained velocity increase with positive acceleration over >= 3 snapshots.
    if (
        snap_count >= th.min_snapshots_for_acceleration
        and has_volume
        and _is_valid_num(vel_ratio)
        and _is_valid_num(accel)
        and float(vel_ratio) >= th.accelerating_velocity_ratio
        and float(accel) >= th.accelerating_min_accel
    ):
        return (
            "accelerating",
            f"Velocity up {float(vel_ratio):.2f}x ({r_vph:.1f} vs {float(prev_vph):.1f} VPH; "
            f"+{float(accel):.1f} VPH/hr).",
        )

    # 3. Emerging: increasing velocity with meaningful absolute view gain.
    if has_volume:
        if _is_valid_num(vel_ratio) and float(vel_ratio) >= th.emerging_velocity_ratio:
            return (
                "emerging",
                f"Observed velocity rose {float(vel_ratio):.2f}x (+{int(gained):,} views, {r_vph:.1f} VPH).",
            )
        if (
            not _is_valid_num(vel_ratio)
            and _is_valid_num(avg_vph)
            and float(avg_vph) > 0
            and r_vph >= float(avg_vph) * th.emerging_velocity_ratio
        ):
            ratio_vs_life = r_vph / float(avg_vph)
            return (
                "emerging",
                f"Recent velocity ({r_vph:.1f} VPH) is {ratio_vs_life:.2f}x lifetime avg (+{int(gained):,} views).",
            )

    # 4. Declining: decreasing velocity across comparable observation periods.
    if (
        _is_valid_num(vel_ratio)
        and _is_valid_num(prev_vph)
        and float(prev_vph) >= th.min_recent_vph
        and float(vel_ratio) <= th.declining_velocity_ratio
    ):
        return (
            "declining",
            f"Velocity fell to {float(vel_ratio):.2f}x of prior interval ({r_vph:.1f} vs {float(prev_vph):.1f} VPH).",
        )
    if (
        not _is_valid_num(vel_ratio)
        and _is_valid_num(age_hours)
        and float(age_hours) >= 24.0
        and _is_valid_num(avg_vph)
        and float(avg_vph) >= th.min_recent_vph
        and r_vph <= float(avg_vph) * th.declining_velocity_ratio
    ):
        ratio_vs_life = r_vph / float(avg_vph)
        return (
            "declining",
            f"Observed velocity ({r_vph:.1f} VPH) is {ratio_vs_life:.2f}x lifetime avg.",
        )

    # 5. Sustained: consistently strong velocity over a meaningful observation span.
    if (
        _is_valid_num(span_hours)
        and float(span_hours) >= th.sustained_min_span_hours
        and r_vph >= th.sustained_min_vph
        and gained >= th.min_views_gained
    ):
        return (
            "sustained",
            f"Sustained {r_vph:.1f} VPH across {float(span_hours):.1f}h span (+{int(gained):,} views).",
        )

    # 6. Stable: enough observations, no strong directional move or low absolute gain.
    if not has_volume:
        return (
            "stable",
            f"Low-volume activity (+{int(gained):,} views, {r_vph:.1f} VPH; below {th.min_views_gained} gain threshold).",
        )
    return (
        "stable",
        f"Steady observed velocity ({r_vph:.1f} VPH over {float(interval_hours):.1f}h).",
    )


def parse_discovery_topic(source: str) -> str:
    """Extract a readable topic label from a discoveries.source string."""
    if not source:
        return "Unknown source"
    if source == "SYNTHETIC_DEMO":
        return "Synthetic Demo"
    if source.startswith("mostPopular:"):
        parts = dict(p.split("=", 1) for p in source.split(":")[1:] if "=" in p)
        return f"Most Popular ({parts.get('region', 'US')})"
    if source.startswith("search:"):
        segments = source.split(":")
        query = segments[1] if len(segments) > 1 else "*"
        meta = dict(p.split("=", 1) for p in segments[2:] if "=" in p)
        if query and query != "*":
            return query
        cat = meta.get("category", "*")
        if cat and cat != "*":
            return f"Category {cat}"
        return f"Search ({meta.get('region', 'US')})"
    return source


def _summarize_niche_group(
    group: pd.DataFrame,
    *,
    niche_id: str,
    niche_name: str,
    niche_type: str,
    newly_discovered_24h: int,
    newly_discovered_7d: int,
    min_sample: int,
    allow_derived_metrics: bool,
) -> dict[str, Any]:
    tracked = int(len(group))
    discovered = int((group["discovered"] == 1).sum())
    with_history = int((group["snapshot_count"] >= 2).sum())

    if not allow_derived_metrics:
        return {
            "id": niche_id,
            "name": niche_name,
            "niche_type": niche_type,
            "tracked_videos": tracked,
            "discovered_videos": discovered,
            "videos_with_history": with_history,
            "newly_discovered_24h": newly_discovered_24h,
            "newly_discovered_7d": newly_discovered_7d,
            "breakout_count": 0,
            "emerging_count": 0,
            "accelerating_count": 0,
            "sustained_count": 0,
            "declining_count": 0,
            "breakout_rate_pct": None,
            "median_recent_vph": None,
            "median_lifetime_vph": None,
            "median_velocity_ratio": None,
            "total_views_gained_24h": None,
            "sample_size_warning": with_history < min_sample,
        }

    cls_series = group["trend_classification"].fillna("insufficient_data")
    breakout_cnt = int((cls_series == "breakout").sum())
    emerging_cnt = int((cls_series == "emerging").sum())
    accel_cnt = int((cls_series == "accelerating").sum())
    sustained_cnt = int((cls_series == "sustained").sum())
    declining_cnt = int((cls_series == "declining").sum())

    valid_recent = group["recent_velocity_vph"].dropna()
    valid_life = group["avg_views_per_hour"].dropna()
    valid_ratio = group["velocity_ratio"].dropna()
    valid_24h = group["views_gained_24h"].dropna()

    return {
        "id": niche_id,
        "name": niche_name,
        "niche_type": niche_type,
        "tracked_videos": tracked,
        "discovered_videos": discovered,
        "videos_with_history": with_history,
        "newly_discovered_24h": newly_discovered_24h,
        "newly_discovered_7d": newly_discovered_7d,
        "breakout_count": breakout_cnt,
        "emerging_count": emerging_cnt,
        "accelerating_count": accel_cnt,
        "sustained_count": sustained_cnt,
        "declining_count": declining_cnt,
        "breakout_rate_pct": round(100.0 * breakout_cnt / tracked, 1) if tracked > 0 else None,
        "median_recent_vph": round(float(valid_recent.median()), 2)
        if not valid_recent.empty
        else None,
        "median_lifetime_vph": round(float(valid_life.median()), 2)
        if not valid_life.empty
        else None,
        "median_velocity_ratio": round(float(valid_ratio.median()), 3)
        if not valid_ratio.empty
        else None,
        "total_views_gained_24h": int(valid_24h.sum()) if not valid_24h.empty else None,
        "sample_size_warning": with_history < min_sample,
    }


def compute_niche_trends(
    conn: sqlite3.Connection,
    df: pd.DataFrame,
    *,
    category_resolver,
    thresholds: TrendThresholds | None = None,
    allow_derived_metrics: bool = True,
) -> dict[str, Any]:
    """Compute category-level and discovery-topic niche performance with sample-size context."""
    th = thresholds or load_trend_thresholds()
    now = datetime.now(timezone.utc)
    cutoff_24h = (now - timedelta(hours=24)).isoformat()
    cutoff_7d = (now - timedelta(days=7)).isoformat()

    if df.empty:
        return {
            "categories": [],
            "topics": [],
            "dataset_context": {
                "tracked_videos": 0,
                "videos_with_history": 0,
                "newly_discovered_24h": 0,
                "newly_discovered_7d": 0,
                "note": (
                    "Metrics reflect only videos tracked in this local SQLite dataset, "
                    "not the entirety of YouTube."
                ),
            },
        }

    disc_rows = conn.execute(
        "SELECT video_id, source, first_seen_at, last_seen_at FROM discoveries"
    ).fetchall()
    first_seen_by_vid: dict[str, str] = {}
    vids_by_topic: dict[str, set[str]] = {}
    new_24h_by_topic: dict[str, int] = {}
    new_7d_by_topic: dict[str, int] = {}
    for r in disc_rows:
        vid = r["video_id"]
        fs = r["first_seen_at"]
        if vid not in first_seen_by_vid or fs < first_seen_by_vid[vid]:
            first_seen_by_vid[vid] = fs
        topic = parse_discovery_topic(r["source"])
        vids_by_topic.setdefault(topic, set()).add(vid)
        if fs >= cutoff_24h:
            new_24h_by_topic[topic] = new_24h_by_topic.get(topic, 0) + 1
        if fs >= cutoff_7d:
            new_7d_by_topic[topic] = new_7d_by_topic.get(topic, 0) + 1

    categories: list[dict[str, Any]] = []
    for cat_id, group in df.groupby("category_id", dropna=False):
        cid = None if pd.isna(cat_id) else str(cat_id)
        vids = set(group["id"])
        n24 = sum(1 for v in vids if first_seen_by_vid.get(v, "") >= cutoff_24h)
        n7d = sum(1 for v in vids if first_seen_by_vid.get(v, "") >= cutoff_7d)
        categories.append(
            _summarize_niche_group(
                group,
                niche_id=cid or "uncategorized",
                niche_name=category_resolver(cid),
                niche_type="category",
                newly_discovered_24h=n24,
                newly_discovered_7d=n7d,
                min_sample=th.min_niche_sample_size,
                allow_derived_metrics=allow_derived_metrics,
            )
        )
    categories.sort(
        key=lambda x: (
            -(x["emerging_count"] + x["accelerating_count"] + x["breakout_count"]),
            -(x["median_recent_vph"] or -1),
            -x["tracked_videos"],
        )
    )

    topics: list[dict[str, Any]] = []
    for topic, vids in vids_by_topic.items():
        group = df[df["id"].isin(vids)]
        if group.empty:
            continue
        topics.append(
            _summarize_niche_group(
                group,
                niche_id=topic,
                niche_name=topic,
                niche_type="topic",
                newly_discovered_24h=new_24h_by_topic.get(topic, 0),
                newly_discovered_7d=new_7d_by_topic.get(topic, 0),
                min_sample=th.min_niche_sample_size,
                allow_derived_metrics=allow_derived_metrics,
            )
        )
    topics.sort(
        key=lambda x: (
            -(x["emerging_count"] + x["accelerating_count"] + x["breakout_count"]),
            -(x["median_recent_vph"] or -1),
            -x["tracked_videos"],
        )
    )

    total_new_24h = sum(1 for fs in first_seen_by_vid.values() if fs >= cutoff_24h)
    total_new_7d = sum(1 for fs in first_seen_by_vid.values() if fs >= cutoff_7d)

    return {
        "categories": categories,
        "topics": topics,
        "dataset_context": {
            "tracked_videos": int(len(df)),
            "videos_with_history": int((df["snapshot_count"] >= 2).sum()),
            "newly_discovered_24h": total_new_24h,
            "newly_discovered_7d": total_new_7d,
            "min_niche_sample_size": th.min_niche_sample_size,
            "note": (
                "Niche metrics reflect only videos tracked in this local SQLite dataset, not all of "
                "YouTube. Compare newly discovered counts separately from observed velocity changes."
            ),
        },
    }
