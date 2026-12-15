"""Local derived metrics, separate from YouTube-provided counts. See docs/METRICS.md."""

import pandas as pd


def load_metrics(conn):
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
    # Future/upcoming and sub-hour videos are not ranked by lifetime average rate.
    df["avg_views_per_hour"] = df.view_count / age.where(age >= 1)
    df["views_to_subscriber_ratio"] = df.view_count / df.subscriber_count.where(
        df.subscriber_count > 0
    )
    df["engagement_pct"] = (
        100 * (df.like_count + df.comment_count) / df.view_count.where(df.view_count > 0)
    )
    df["duration_bucket"] = df.duration_seconds.map(
        lambda x: "unknown" if pd.isna(x) else ("<=180s" if x <= 180 else ">180s")
    )
    history = pd.read_sql_query(
        "SELECT * FROM video_snapshots ORDER BY video_id, observed_at", conn
    )
    history["observed_at"] = pd.to_datetime(history.observed_at, utc=True)
    history["view_count"] = pd.to_numeric(history.view_count, errors="coerce")
    history["interval_hours"] = (
        history.groupby("video_id").observed_at.diff().dt.total_seconds() / 3600
    )
    history["delta_views"] = history.groupby("video_id").view_count.diff()
    history["interval_views_per_hour"] = history.delta_views.where(
        history.delta_views >= 0
    ) / history.interval_hours.where(history.interval_hours > 0)
    latest = history.groupby("video_id").tail(1)[
        ["video_id", "interval_hours", "interval_views_per_hour"]
    ]
    df = df.merge(latest, left_on="id", right_on="video_id", how="left").drop(columns="video_id")
    members = pd.read_sql_query("SELECT channel_id, video_id FROM baseline_members", conn)
    member_ids = set(members.video_id)
    counts, medians = [], []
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
        medians.append(peers.avg_views_per_hour.median() if len(peers) >= 3 else float("nan"))
    df["baseline_peer_count"] = counts
    df["baseline_median_avg_vph"] = medians
    df["channel_relative_performance"] = df.avg_views_per_hour / df.baseline_median_avg_vph.where(
        df.baseline_median_avg_vph > 0
    )
    df.loc[df.live_status != "none", ["avg_views_per_hour", "channel_relative_performance"]] = (
        float("nan")
    )
    df["url"] = "https://www.youtube.com/watch?v=" + df.id
    return df


def validate(df):
    if df.empty:
        return {"rows": 0, "unique_videos": True}
    return {
        "rows": len(df),
        "unique_videos": not df.id.duplicated().any(),
        "missing_views": int(df.view_count.isna().sum()),
        "missing_subscriber_counts": int(df.subscriber_count.isna().sum()),
        "missing_engagement": int(df.engagement_pct.isna().sum()),
        "videos_with_interval_rate": int(df.interval_views_per_hour.notna().sum()),
        "videos_with_channel_baseline": int(df.channel_relative_performance.notna().sum()),
        "future_publication_dates": int((df.age_hours < 0).sum()),
    }
