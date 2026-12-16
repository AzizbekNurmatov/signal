"""Local derived metrics & V3 historical analytics, separate from YouTube-provided counts.

See docs/METRICS.md for formulas, thresholds, caveats, and YouTube API compliance rules.
"""

from __future__ import annotations

import math
import sqlite3
from datetime import datetime
from typing import Any

import pandas as pd

from .config import TrendThresholds, load_compliance_config, load_trend_thresholds
from .trends import classify_trend

DERIVED_NUMERIC_COLUMNS = (
    "avg_views_per_hour",
    "views_to_subscriber_ratio",
    "engagement_pct",
    "interval_views_per_hour",
    "recent_velocity_vph",
    "previous_velocity_vph",
    "velocity_ratio",
    "view_acceleration",
    "views_gained_latest",
    "views_gained_24h",
    "views_gained_7d",
    "growth_pct_latest",
    "growth_pct_24h",
    "growth_pct_7d",
    "baseline_median_avg_vph",
    "channel_relative_performance",
    "age_adjusted_crp",
)


def _find_window_anchor(
    snaps: list[tuple[datetime, float | None]],
    *,
    target_hours: float,
    min_hours: float,
    max_hours: float,
) -> tuple[datetime, float] | None:
    """Find the observed snapshot closest to target_hours before the latest snapshot within [min, max].

    Returns None if no valid observed snapshot exists in the comparable window (never fabricates).
    """
    if len(snaps) < 2:
        return None
    latest_dt, latest_views = snaps[-1]
    if latest_views is None or math.isnan(latest_views):
        return None

    best: tuple[float, datetime, float] | None = None
    for obs_dt, views in snaps[:-1]:
        if views is None or math.isnan(views):
            continue
        elapsed_h = (latest_dt - obs_dt).total_seconds() / 3600.0
        if min_hours <= elapsed_h <= max_hours:
            dist = abs(elapsed_h - target_hours)
            if best is None or dist < best[0]:
                best = (dist, obs_dt, views)
    return (best[1], best[2]) if best is not None else None


def _compute_history_features(history: pd.DataFrame) -> pd.DataFrame:
    """Compute observed interval velocity, acceleration, and 24h/7d gains per video."""
    records: list[dict[str, Any]] = []
    if history.empty:
        return pd.DataFrame(
            columns=[
                "video_id",
                "snapshot_count",
                "first_observed_at",
                "observation_span_hours",
                "interval_hours",
                "interval_views_per_hour",
                "recent_velocity_vph",
                "previous_velocity_vph",
                "velocity_ratio",
                "view_acceleration",
                "views_gained_latest",
                "views_gained_24h",
                "views_gained_7d",
                "growth_pct_latest",
                "growth_pct_24h",
                "growth_pct_7d",
            ]
        )

    for vid, grp in history.groupby("video_id", sort=False):
        grp = grp.sort_values("observed_at")
        times = grp["observed_at"].tolist()
        views_raw = grp["view_count"].tolist()
        snaps: list[tuple[datetime, float | None]] = [
            (
                t.to_pydatetime(),
                None if pd.isna(v) else float(v),
            )
            for t, v in zip(times, views_raw)
        ]
        n = len(snaps)
        first_obs_iso = times[0].isoformat()
        span_hours = (
            (snaps[-1][0] - snaps[0][0]).total_seconds() / 3600.0 if n >= 2 else 0.0
        )

        # Build consecutive interval tuples: (elapsed_h, delta_v, vph, base_v)
        intervals: list[tuple[float | None, float | None, float | None, float | None]] = []
        for idx in range(1, n):
            t_prev, v_prev = snaps[idx - 1]
            t_curr, v_curr = snaps[idx]
            hrs = (t_curr - t_prev).total_seconds() / 3600.0
            if hrs <= 0:
                intervals.append((None, None, None, v_prev))
                continue
            if v_curr is None or v_prev is None:
                intervals.append((hrs, None, None, v_prev))
                continue
            diff = v_curr - v_prev
            if diff < 0:
                # Negative count correction is never treated as growth.
                intervals.append((hrs, None, None, v_prev))
            else:
                intervals.append((hrs, diff, diff / hrs, v_prev))

        interval_hours = float("nan")
        views_gained_latest = float("nan")
        recent_vph = float("nan")
        growth_pct_latest = float("nan")
        previous_vph = float("nan")
        velocity_ratio = float("nan")
        view_acceleration = float("nan")

        if intervals:
            hrs_l, diff_l, vph_l, base_l = intervals[-1]
            if hrs_l is not None:
                interval_hours = hrs_l
            if diff_l is not None:
                views_gained_latest = diff_l
            if vph_l is not None:
                recent_vph = vph_l
            if diff_l is not None and base_l is not None and base_l > 0:
                growth_pct_latest = 100.0 * diff_l / base_l

        if len(intervals) >= 2:
            hrs_p, _diff_p, vph_p, _base_p = intervals[-2]
            hrs_l, _diff_l, vph_l, _base_l = intervals[-1]
            if vph_p is not None:
                previous_vph = vph_p
            if vph_l is not None and vph_p is not None:
                if vph_p > 0:
                    velocity_ratio = vph_l / vph_p
                if hrs_l is not None and hrs_p is not None:
                    mid_hours = (hrs_l + hrs_p) / 2.0
                    if mid_hours > 0:
                        view_acceleration = (vph_l - vph_p) / mid_hours

        # Windowed 24h gain (anchor snapshot within 12h..30h before latest)
        views_gained_24h = float("nan")
        growth_pct_24h = float("nan")
        latest_views = snaps[-1][1]
        anchor_24h = _find_window_anchor(snaps, target_hours=24.0, min_hours=12.0, max_hours=30.0)
        if anchor_24h is not None and latest_views is not None:
            gain_24 = latest_views - anchor_24h[1]
            if gain_24 >= 0:
                views_gained_24h = gain_24
                if anchor_24h[1] > 0:
                    growth_pct_24h = 100.0 * gain_24 / anchor_24h[1]

        # Windowed 7d gain (anchor snapshot within 5.5d..8.5d before latest)
        views_gained_7d = float("nan")
        growth_pct_7d = float("nan")
        anchor_7d = _find_window_anchor(
            snaps, target_hours=168.0, min_hours=132.0, max_hours=204.0
        )
        if anchor_7d is not None and latest_views is not None:
            gain_7d = latest_views - anchor_7d[1]
            if gain_7d >= 0:
                views_gained_7d = gain_7d
                if anchor_7d[1] > 0:
                    growth_pct_7d = 100.0 * gain_7d / anchor_7d[1]

        records.append(
            {
                "video_id": vid,
                "snapshot_count": n,
                "first_observed_at": first_obs_iso,
                "observation_span_hours": span_hours,
                "interval_hours": interval_hours,
                "interval_views_per_hour": recent_vph,
                "recent_velocity_vph": recent_vph,
                "previous_velocity_vph": previous_vph,
                "velocity_ratio": velocity_ratio,
                "view_acceleration": view_acceleration,
                "views_gained_latest": views_gained_latest,
                "views_gained_24h": views_gained_24h,
                "views_gained_7d": views_gained_7d,
                "growth_pct_latest": growth_pct_latest,
                "growth_pct_24h": growth_pct_24h,
                "growth_pct_7d": growth_pct_7d,
            }
        )

    return pd.DataFrame(records)


def compute_video_snapshot_series(
    snap_rows: list[Any], *, allow_derived_metrics: bool = True
) -> list[dict[str, Any]]:
    """Convert ordered video_snapshots rows into a time-series with observed deltas & velocity."""
    snapshots: list[dict[str, Any]] = []
    prev_dt: datetime | None = None
    prev_views: int | None = None
    prev_vph: float | None = None
    prev_interval_hrs: float | None = None

    for row in snap_rows:
        obs_str = row["observed_at"]
        obs_dt = pd.to_datetime(obs_str, utc=True).to_pydatetime()
        views = row["view_count"]
        delta_views: int | None = None
        interval_hours: float | None = None
        interval_vph: float | None = None
        acceleration: float | None = None

        if prev_dt is not None:
            hrs = (obs_dt - prev_dt).total_seconds() / 3600.0
            if hrs > 0:
                interval_hours = round(hrs, 4)
                if allow_derived_metrics and views is not None and prev_views is not None:
                    diff = views - prev_views
                    delta_views = diff
                    if diff >= 0:
                        interval_vph = round(diff / hrs, 4)
                        if prev_vph is not None and prev_interval_hrs is not None:
                            mid_hrs = (hrs + prev_interval_hrs) / 2.0
                            if mid_hrs > 0:
                                acceleration = round((interval_vph - prev_vph) / mid_hrs, 4)

        snapshots.append(
            {
                "observed_at": obs_str,
                "view_count": views,
                "like_count": row["like_count"],
                "comment_count": row["comment_count"],
                "delta_views": delta_views,
                "interval_hours": interval_hours,
                "interval_views_per_hour": interval_vph,
                "acceleration": acceleration,
            }
        )
        prev_dt = obs_dt
        prev_views = views
        prev_vph = interval_vph
        prev_interval_hrs = interval_hours

    return snapshots


def load_metrics(
    conn: sqlite3.Connection,
    *,
    allow_derived_metrics: bool | None = None,
    thresholds: TrendThresholds | None = None,
) -> pd.DataFrame:
    """Load latest video observations and compute V1/V2/V3 local analytics.

    Respects YT_ALLOW_DERIVED_METRICS compliance gate by default unless explicitly overridden.
    """
    derived_allowed = (
        allow_derived_metrics
        if allow_derived_metrics is not None
        else load_compliance_config().allow_derived_metrics
    )
    th = thresholds or load_trend_thresholds()

    df = pd.read_sql_query(
        """
      SELECT v.*, s.observed_at, s.view_count, s.like_count, s.comment_count,
             c.title AS channel_title, c.subscriber_count, c.fetched_at AS channel_fetched_at,
             EXISTS(SELECT 1 FROM discoveries d WHERE d.video_id=v.id) AS discovered
      FROM videos v JOIN video_snapshots s ON s.video_id=v.id
      LEFT JOIN channels c ON c.id=v.channel_id
      WHERE s.observed_at=(SELECT MAX(t.observed_at) FROM video_snapshots t WHERE t.video_id=v.id)
    """,
        conn,
    )
    if df.empty:
        return df

    for col in (
        "view_count",
        "like_count",
        "comment_count",
        "subscriber_count",
        "duration_seconds",
    ):
        df[col] = pd.to_numeric(df[col], errors="coerce")

    age = (
        pd.to_datetime(df.observed_at, utc=True) - pd.to_datetime(df.published_at, utc=True)
    ).dt.total_seconds() / 3600
    df["age_hours"] = age
    df["duration_bucket"] = df.duration_seconds.map(
        lambda x: "unknown" if pd.isna(x) else ("<=180s" if x <= 180 else ">180s")
    )
    df["url"] = "https://www.youtube.com/watch?v=" + df.id

    history = pd.read_sql_query(
        "SELECT video_id, observed_at, view_count FROM video_snapshots ORDER BY video_id, observed_at",
        conn,
    )
    history["observed_at"] = pd.to_datetime(history.observed_at, utc=True)
    history["view_count"] = pd.to_numeric(history.view_count, errors="coerce")

    hist_features = _compute_history_features(history)
    df = df.merge(hist_features, left_on="id", right_on="video_id", how="left").drop(
        columns="video_id"
    )
    df["snapshot_count"] = df["snapshot_count"].fillna(1).astype(int)

    if not derived_allowed:
        for col in DERIVED_NUMERIC_COLUMNS:
            df[col] = float("nan")
        df["baseline_peer_count"] = 0
        df["age_adjusted_peer_count"] = 0
        df["is_small_channel_breakout"] = False
        df["trend_classification"] = "disabled_by_compliance"
        df["trend_reason"] = (
            "Derived metrics are disabled until YT_ALLOW_DERIVED_METRICS=true is configured."
        )
        return df

    # Future/upcoming and sub-hour videos are not ranked by lifetime average rate.
    df["avg_views_per_hour"] = df.view_count / age.where(age >= 1)
    df["views_to_subscriber_ratio"] = df.view_count / df.subscriber_count.where(
        df.subscriber_count > 0
    )
    df["engagement_pct"] = (
        100 * (df.like_count + df.comment_count) / df.view_count.where(df.view_count > 0)
    )

    members = pd.read_sql_query("SELECT channel_id, video_id FROM baseline_members", conn)
    member_ids = set(members.video_id)
    counts, medians = [], []
    age_peer_counts, age_medians = [], []
    for row in df.itertuples():
        peers = df[
            (df.channel_id == row.channel_id)
            & (df.id != row.id)
            & df.id.isin(member_ids)
            & (df.duration_bucket == row.duration_bucket)
            & (df.live_status == "none")
            & (df.avg_views_per_hour.notna())
        ]
        counts.append(len(peers))
        medians.append(
            peers.avg_views_per_hour.median() if len(peers) >= th.breakout_min_peers else float("nan")
        )

        # Age-comparable peer subset (peers within 3x age band or within 7 days for recent videos).
        if pd.notna(row.age_hours) and row.age_hours >= 1:
            low_age = max(1.0, row.age_hours / 3.0)
            high_age = max(row.age_hours * 3.0, row.age_hours + 168.0 if row.age_hours < 72 else row.age_hours * 3.0)
            age_peers = peers[(peers.age_hours >= low_age) & (peers.age_hours <= high_age)]
            age_peer_counts.append(len(age_peers))
            age_medians.append(
                age_peers.avg_views_per_hour.median()
                if len(age_peers) >= th.breakout_min_peers
                else float("nan")
            )
        else:
            age_peer_counts.append(0)
            age_medians.append(float("nan"))

    df["baseline_peer_count"] = counts
    df["baseline_median_avg_vph"] = medians
    df["channel_relative_performance"] = df.avg_views_per_hour / df.baseline_median_avg_vph.where(
        df.baseline_median_avg_vph > 0
    )
    df["age_adjusted_peer_count"] = age_peer_counts
    age_med_series = pd.Series(age_medians, index=df.index)
    df["age_adjusted_crp"] = df.avg_views_per_hour / age_med_series.where(age_med_series > 0)

    df.loc[
        df.live_status != "none",
        ["avg_views_per_hour", "channel_relative_performance", "age_adjusted_crp"],
    ] = float("nan")

    df["is_small_channel_breakout"] = (
        df["subscriber_count"].notna()
        & (df["subscriber_count"] > 0)
        & (df["subscriber_count"] <= th.breakout_small_channel_max_subs)
        & df["channel_relative_performance"].notna()
        & (df["channel_relative_performance"] >= th.breakout_min_crp)
        & (df["baseline_peer_count"] >= th.breakout_min_peers)
        & df["view_count"].notna()
        & (df["view_count"] >= th.breakout_min_views)
    )

    classifications: list[str] = []
    reasons: list[str] = []
    for rec in df.to_dict(orient="records"):
        cls, reason = classify_trend(rec, thresholds=th, allow_derived_metrics=True)
        classifications.append(cls)
        reasons.append(reason)
    df["trend_classification"] = classifications
    df["trend_reason"] = reasons
    return df


def validate(df: pd.DataFrame) -> dict[str, Any]:
    if df.empty:
        return {"rows": 0, "unique_videos": True}
    trend_counts = (
        df["trend_classification"].value_counts().to_dict()
        if "trend_classification" in df.columns
        else {}
    )
    return {
        "rows": len(df),
        "unique_videos": not df.id.duplicated().any(),
        "missing_views": int(df.view_count.isna().sum()),
        "missing_subscriber_counts": int(df.subscriber_count.isna().sum()),
        "missing_engagement": int(df.engagement_pct.isna().sum()),
        "videos_with_interval_rate": int(df.interval_views_per_hour.notna().sum()),
        "videos_with_acceleration": int(df.view_acceleration.notna().sum())
        if "view_acceleration" in df.columns
        else 0,
        "videos_with_channel_baseline": int(df.channel_relative_performance.notna().sum()),
        "future_publication_dates": int((df.age_hours < 0).sum()),
        "trend_counts": {str(k): int(v) for k, v in trend_counts.items()},
    }
