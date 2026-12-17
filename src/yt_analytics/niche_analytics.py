"""Niche-level analytics, small creator opportunity analysis, content pattern analysis,
and transparent V4 opportunity scoring & evidence confidence.

All metrics are derived from local sampled SQLite observations and never claim platform-wide
completeness. Shorts (<=180s) and long-form (>180s) are analyzed separately by default.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd

from .config import (
    CreatorSizeSegments,
    NicheAnalysisConfig,
    load_niche_analysis_config,
)

# Rule-based title pattern detectors (lightweight, deterministic, no LLM calls).
TITLE_PATTERN_RULES: dict[str, tuple[str, re.Pattern[str]]] = {
    "question": (
        "Question",
        re.compile(r"\?|^(how|why|what|can|is|are|did|does|who|where|when|will|could)\b", re.I),
    ),
    "numbered_list": (
        "Numbered List",
        re.compile(r"(^\s*\d+\s+\w+|\btop\s+\d+\b|\b\d+\s+(ways|reasons|facts|things|tips|mistakes|secrets|lessons|rules|steps|moments|tools)\b)", re.I),
    ),
    "curiosity_gap": (
        "Curiosity Gap",
        re.compile(
            r"\b(nobody talks about|you didn'?t know|secret|truth about|what happens|hidden|changed everything|never knew|actually|wrong about|they don'?t want)\b",
            re.I,
        ),
    ),
    "comparison": (
        "Comparison",
        re.compile(r"\b(vs\.?|versus|compared|better than|difference between|or)\b", re.I),
    ),
    "explanatory": (
        "Explanatory",
        re.compile(
            r"\b(explained|how .+ works?|why .+ (is|are|happens?|failed|works?|matters?)|guide|tutorial|science (of|behind)|breakdown|deep dive)\b",
            re.I,
        ),
    ),
    "mystery": (
        "Mystery-Oriented",
        re.compile(
            r"\b(mystery|mysteries|unsolved|disappeared|missing|unexplained|strange|bizarre|lost|forgotten|enigma|vanished)\b",
            re.I,
        ),
    ),
    "superlative": (
        "Superlative",
        re.compile(
            r"\b(best|worst|most|biggest|largest|fastest|deadliest|insane|ultimate|greatest|rarest|extreme|craziest|most dangerous)\b",
            re.I,
        ),
    ),
    "narrative_hook": (
        "Narrative / Storytelling Hook",
        re.compile(
            r"\b(i tried|i built|i spent|i survived|how i|the (true |untold |real )?story of|what happened to|100 days|24 hours|journey)\b",
            re.I,
        ),
    ),
}

SEGMENT_ORDER = ("micro", "small", "emerging", "established", "large", "unknown")


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return None
        return f
    except (TypeError, ValueError):
        return None


def _safe_median(series: pd.Series) -> float | None:
    clean = pd.to_numeric(series, errors="coerce").dropna()
    if clean.empty:
        return None
    return float(clean.median())


def _round_or_none(val: float | None, digits: int = 4) -> float | None:
    if val is None:
        return None
    return round(float(val), digits)


def _duration_range_label(seconds: float | None, content_type: str) -> str:
    if seconds is None or math.isnan(seconds):
        return "unknown"
    if content_type == "short_form":
        if seconds < 30:
            return "<30s"
        if seconds <= 60:
            return "30-60s"
        return "60-180s"
    # long_form
    if seconds < 480:
        return "3-8m"
    if seconds < 900:
        return "8-15m"
    if seconds < 1800:
        return "15-30m"
    return "30m+"


def _title_length_bucket(title: str) -> str:
    n = len((title or "").strip())
    if n < 45:
        return "short (<45 chars)"
    if n <= 70:
        return "medium (45-70 chars)"
    return "long (>70 chars)"


def _compute_creator_concentration(channel_ids: pd.Series) -> tuple[float | None, float | None]:
    """Return (HHI in [0, 1], top_creator_share in [0, 1])."""
    counts = channel_ids.dropna().value_counts()
    total = int(counts.sum())
    if total == 0:
        return None, None
    shares = counts.values.astype(np.float64) / float(total)
    hhi = float(np.sum(shares**2))
    top_share = float(shares[0])
    return round(hhi, 4), round(top_share, 4)


def _is_successful_video(row: pd.Series, niche_median_views: float | None, p75_views: float | None) -> bool:
    """Identify successful videos within a niche using channel-relative breakouts or top-quartile views.

    Never treats high views-to-subscriber ratio alone as proof of a breakout.
    """
    if bool(row.get("is_small_channel_breakout")):
        return True
    if str(row.get("trend_classification") or "") == "breakout":
        return True
    crp = _safe_float(row.get("channel_relative_performance"))
    peers = int(row.get("baseline_peer_count") or 0)
    if crp is not None and crp >= 2.0 and peers >= 3:
        return True
    views = _safe_float(row.get("view_count"))
    if views is not None and p75_views is not None and niche_median_views is not None:
        if views >= p75_views and views > niche_median_views:
            return True
    return False


def analyze_creator_segments(
    group: pd.DataFrame,
    *,
    segments: CreatorSizeSegments,
) -> dict[str, Any]:
    """Compute creator-size distribution and small-creator opportunity metrics for a niche."""
    if group.empty:
        return {
            "segments": [],
            "small_creator_video_count": 0,
            "small_creator_unique_count": 0,
            "small_creator_breakout_count": 0,
            "small_creator_breakout_rate": None,
            "small_creator_success_rate": None,
            "small_creator_median_crp": None,
            "small_creator_median_views_to_subs": None,
            "non_large_creator_share": None,
            "dominant_channel_warning": False,
        }

    hidden_col = (
        group["hidden_subscribers"].fillna(0).astype(bool)
        if "hidden_subscribers" in group.columns
        else pd.Series(False, index=group.index)
    )
    seg_labels = [
        segments.classify(subs, hidden=hid)
        for subs, hid in zip(group["subscriber_count"], hidden_col)
    ]
    work = group.copy()
    work["creator_segment"] = seg_labels

    med_views = _safe_median(work["view_count"])
    valid_views = pd.to_numeric(work["view_count"], errors="coerce").dropna()
    p75_views = float(valid_views.quantile(0.75)) if len(valid_views) >= 4 else med_views

    work["_is_successful"] = [
        _is_successful_video(row, med_views, p75_views) for _, row in work.iterrows()
    ]
    work["_is_breakout"] = (
        (work["trend_classification"].fillna("") == "breakout")
        | work["is_small_channel_breakout"].fillna(False).astype(bool)
    )

    segment_rows: list[dict[str, Any]] = []
    for seg in SEGMENT_ORDER:
        sub = work[work["creator_segment"] == seg]
        if sub.empty:
            continue
        vid_cnt = int(len(sub))
        ch_cnt = int(sub["channel_id"].nunique())
        brk_cnt = int(sub["_is_breakout"].sum())
        succ_cnt = int(sub["_is_successful"].sum())
        segment_rows.append(
            {
                "segment": seg,
                "label": seg.title(),
                "is_small_creator": segments.is_small_creator(seg),
                "video_count": vid_cnt,
                "unique_creators": ch_cnt,
                "median_views": _round_or_none(_safe_median(sub["view_count"]), 1),
                "median_avg_vph": _round_or_none(_safe_median(sub["avg_views_per_hour"]), 2),
                "median_crp": _round_or_none(_safe_median(sub["channel_relative_performance"]), 3),
                "median_views_to_subs": _round_or_none(
                    _safe_median(sub["views_to_subscriber_ratio"]), 3
                ),
                "breakout_count": brk_cnt,
                "breakout_rate": round(brk_cnt / vid_cnt, 4) if vid_cnt > 0 else None,
                "successful_video_count": succ_cnt,
            }
        )

    small_df = work[work["creator_segment"].isin(["micro", "small", "emerging"])]
    known_df = work[work["creator_segment"] != "unknown"]
    non_large_df = known_df[known_df["creator_segment"] != "large"]

    small_vid_cnt = int(len(small_df))
    small_ch_cnt = int(small_df["channel_id"].nunique()) if small_vid_cnt > 0 else 0
    small_brk_cnt = int(small_df["_is_breakout"].sum()) if small_vid_cnt > 0 else 0
    small_succ_cnt = int(small_df["_is_successful"].sum()) if small_vid_cnt > 0 else 0

    small_brk_rate = round(small_brk_cnt / small_vid_cnt, 4) if small_vid_cnt > 0 else None
    small_succ_rate = round(small_succ_cnt / small_vid_cnt, 4) if small_vid_cnt > 0 else None
    non_large_share = (
        round(len(non_large_df) / len(known_df), 4) if len(known_df) > 0 else None
    )

    _hhi, top_share = _compute_creator_concentration(work["channel_id"])
    dominant_warning = bool(top_share is not None and top_share >= 0.55)

    return {
        "segments": segment_rows,
        "small_creator_video_count": small_vid_cnt,
        "small_creator_unique_count": small_ch_cnt,
        "small_creator_breakout_count": small_brk_cnt,
        "small_creator_breakout_rate": small_brk_rate,
        "small_creator_success_rate": small_succ_rate,
        "small_creator_median_crp": _round_or_none(
            _safe_median(small_df["channel_relative_performance"]), 3
        )
        if small_vid_cnt > 0
        else None,
        "small_creator_median_views_to_subs": _round_or_none(
            _safe_median(small_df["views_to_subscriber_ratio"]), 3
        )
        if small_vid_cnt > 0
        else None,
        "non_large_creator_share": non_large_share,
        "dominant_channel_warning": dominant_warning,
    }


def analyze_content_patterns(
    group: pd.DataFrame,
    *,
    content_type: str,
) -> dict[str, Any]:
    """Rule-based title, duration, and content format pattern analysis within a single niche.

    Compares videos with each pattern against videos without it (and highlights successful vs typical),
    reporting sample sizes and median performance differences as correlations, not causes.
    """
    if group.empty:
        return {
            "title_patterns": [],
            "title_lengths": [],
            "duration_ranges": [],
            "format_distribution": [],
            "publishing_activity": {
                "uploads_7d": 0,
                "uploads_30d": 0,
                "median_videos_per_creator": None,
            },
            "caveat": (
                "Patterns reflect metadata correlations within this local sampled niche only, "
                "not proven causes of performance or visual/thumbnail traits."
            ),
        }

    med_views = _safe_median(group["view_count"])
    valid_views = pd.to_numeric(group["view_count"], errors="coerce").dropna()
    p75_views = float(valid_views.quantile(0.75)) if len(valid_views) >= 4 else med_views

    work = group.copy()
    work["_is_successful"] = [
        _is_successful_video(row, med_views, p75_views) for _, row in work.iterrows()
    ]
    total = len(work)
    successful_count = int(work["_is_successful"].sum())

    # 1. Title patterns
    title_patterns: list[dict[str, Any]] = []
    titles = work["title"].fillna("").astype(str)
    for key, (label, regex) in TITLE_PATTERN_RULES.items():
        mask = titles.apply(lambda t: bool(regex.search(t)))
        with_df = work[mask]
        without_df = work[~mask]
        n_with = int(len(with_df))
        if n_with == 0:
            continue
        n_without = int(len(without_df))
        with_med_views = _safe_median(with_df["view_count"])
        without_med_views = _safe_median(without_df["view_count"]) if n_without > 0 else None
        with_med_vph = _safe_median(with_df["avg_views_per_hour"])
        without_med_vph = _safe_median(without_df["avg_views_per_hour"]) if n_without > 0 else None
        lift_views = (
            round(with_med_views / without_med_views, 2)
            if (with_med_views is not None and without_med_views and without_med_views > 0)
            else None
        )
        succ_with = int(with_df["_is_successful"].sum())
        title_patterns.append(
            {
                "pattern": key,
                "label": label,
                "sample_count": n_with,
                "share_pct": round(100.0 * n_with / total, 1),
                "successful_count": succ_with,
                "successful_share_pct": round(100.0 * succ_with / successful_count, 1)
                if successful_count > 0
                else None,
                "median_views_with": _round_or_none(with_med_views, 1),
                "median_views_without": _round_or_none(without_med_views, 1),
                "views_lift_ratio": lift_views,
                "median_vph_with": _round_or_none(with_med_vph, 2),
                "median_vph_without": _round_or_none(without_med_vph, 2),
                "low_sample_warning": n_with < 3 or n_without < 2,
            }
        )
    title_patterns.sort(
        key=lambda x: (-(x["views_lift_ratio"] or 0.0), -x["sample_count"])
    )

    # 2. Title length buckets
    work["_title_len_bucket"] = titles.apply(_title_length_bucket)
    title_lengths: list[dict[str, Any]] = []
    for bucket in ("short (<45 chars)", "medium (45-70 chars)", "long (>70 chars)"):
        sub = work[work["_title_len_bucket"] == bucket]
        if sub.empty:
            continue
        title_lengths.append(
            {
                "bucket": bucket,
                "sample_count": int(len(sub)),
                "share_pct": round(100.0 * len(sub) / total, 1),
                "median_views": _round_or_none(_safe_median(sub["view_count"]), 1),
                "median_vph": _round_or_none(_safe_median(sub["avg_views_per_hour"]), 2),
                "successful_count": int(sub["_is_successful"].sum()),
            }
        )

    # 3. Duration range performance
    work["_dur_range"] = work["duration_seconds"].apply(
        lambda d: _duration_range_label(_safe_float(d), content_type)
    )
    dur_order = (
        ("<30s", "30-60s", "60-180s", "unknown")
        if content_type == "short_form"
        else ("3-8m", "8-15m", "15-30m", "30m+", "unknown")
    )
    duration_ranges: list[dict[str, Any]] = []
    for rng in dur_order:
        sub = work[work["_dur_range"] == rng]
        if sub.empty:
            continue
        duration_ranges.append(
            {
                "range": rng,
                "sample_count": int(len(sub)),
                "share_pct": round(100.0 * len(sub) / total, 1),
                "median_views": _round_or_none(_safe_median(sub["view_count"]), 1),
                "median_vph": _round_or_none(_safe_median(sub["avg_views_per_hour"]), 2),
                "median_crp": _round_or_none(_safe_median(sub["channel_relative_performance"]), 3),
                "successful_count": int(sub["_is_successful"].sum()),
            }
        )

    # 4. Content format distribution
    fmt_col = (
        work["content_format"].fillna("unclassified")
        if "content_format" in work.columns
        else pd.Series("unclassified", index=work.index)
    )
    format_distribution: list[dict[str, Any]] = []
    for fmt, sub in work.groupby(fmt_col):
        format_distribution.append(
            {
                "format": str(fmt),
                "sample_count": int(len(sub)),
                "share_pct": round(100.0 * len(sub) / total, 1),
                "median_views": _round_or_none(_safe_median(sub["view_count"]), 1),
                "median_vph": _round_or_none(_safe_median(sub["avg_views_per_hour"]), 2),
                "successful_count": int(sub["_is_successful"].sum()),
            }
        )
    format_distribution.sort(key=lambda x: (-x["sample_count"], -(x["median_views"] or 0)))

    # 5. Publishing activity
    now = datetime.now(timezone.utc)
    pub_dt = pd.to_datetime(work["published_at"], utc=True, errors="coerce")
    uploads_7d = int((pub_dt >= pd.Timestamp(now - timedelta(days=7))).sum())
    uploads_30d = int((pub_dt >= pd.Timestamp(now - timedelta(days=30))).sum())
    per_creator = work.groupby("channel_id").size()
    med_per_creator = float(per_creator.median()) if not per_creator.empty else None

    return {
        "title_patterns": title_patterns,
        "title_lengths": title_lengths,
        "duration_ranges": duration_ranges,
        "format_distribution": format_distribution,
        "publishing_activity": {
            "uploads_7d": uploads_7d,
            "uploads_30d": uploads_30d,
            "median_videos_per_creator": _round_or_none(med_per_creator, 2),
        },
        "caveat": (
            "Patterns reflect metadata correlations within this local sampled niche only, "
            "not proven causes of performance or visual/thumbnail traits."
        ),
    }


def compute_niche_raw_metrics(
    group: pd.DataFrame,
    *,
    niche_id: str,
    content_type: str,
    config: NicheAnalysisConfig,
    allow_derived_metrics: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Aggregate robust niche-level metrics, creator segmentation, and pattern analysis."""
    ref_now = now or datetime.now(timezone.utc)
    sampled_videos = int(len(group))
    unique_creators = int(group["channel_id"].nunique()) if sampled_videos > 0 else 0

    pub_dt = pd.to_datetime(group["published_at"], utc=True, errors="coerce")
    obs_dt = pd.to_datetime(group["observed_at"], utc=True, errors="coerce")
    recent_7d = int((pub_dt >= pd.Timestamp(ref_now - timedelta(days=7))).sum())
    recent_30d = int((pub_dt >= pd.Timestamp(ref_now - timedelta(days=30))).sum())

    latest_obs = obs_dt.max()
    freshness_hours = (
        round(max(0.0, (pd.Timestamp(ref_now) - latest_obs).total_seconds() / 3600.0), 2)
        if pd.notna(latest_obs)
        else None
    )

    # Metadata completeness: fraction of non-missing title, description, duration, subscriber_count
    has_desc = (group["description"].fillna("").astype(str).str.strip().str.len() > 10).mean()
    has_dur = group["duration_seconds"].notna().mean()
    has_subs = group["subscriber_count"].notna().mean()
    metadata_completeness = round(float((has_desc + has_dur + has_subs) / 3.0), 4) if sampled_videos else 0.0

    hhi, top_share = _compute_creator_concentration(group["channel_id"])
    short_cnt = int((group["duration_bucket"] == "<=180s").sum())
    long_cnt = int((group["duration_bucket"] == ">180s").sum())

    valid_views = pd.to_numeric(group["view_count"], errors="coerce").dropna()
    median_views = float(valid_views.median()) if not valid_views.empty else None
    total_views = int(valid_views.sum()) if not valid_views.empty else 0

    valid_subs = pd.to_numeric(group["subscriber_count"], errors="coerce")
    valid_subs = valid_subs[valid_subs > 0].dropna()
    median_subs = float(valid_subs.median()) if not valid_subs.empty else None

    with_history_frac = (
        float((group["snapshot_count"] >= 2).mean()) if sampled_videos > 0 else 0.0
    )
    with_baseline_frac = (
        float(group["channel_relative_performance"].notna().mean())
        if (sampled_videos > 0 and allow_derived_metrics)
        else 0.0
    )

    seg_analysis = analyze_creator_segments(group, segments=config.segments)
    patterns = analyze_content_patterns(group, content_type=content_type)

    if not allow_derived_metrics:
        median_avg_vph = None
        median_interval_vph = None
        median_growth_24h = None
        median_crp = None
        median_vts = None
        breakout_count = 0
        breakout_freq = None
    else:
        median_avg_vph = _safe_median(group["avg_views_per_hour"])
        median_interval_vph = _safe_median(group["recent_velocity_vph"])
        median_growth_24h = _safe_median(group["growth_pct_24h"])
        median_crp = _safe_median(group["channel_relative_performance"])
        median_vts = _safe_median(group["views_to_subscriber_ratio"])
        is_brk = (group["trend_classification"].fillna("") == "breakout") | (
            group["is_small_channel_breakout"].fillna(False).astype(bool)
        )
        breakout_count = int(is_brk.sum())
        # Breakout frequency is measured over videos with a valid channel baseline when available,
        # falling back to sampled_videos only if breakouts exist.
        baseline_n = int(group["channel_relative_performance"].notna().sum())
        if baseline_n > 0:
            breakout_freq = round(breakout_count / baseline_n, 4)
        else:
            breakout_freq = None

    return {
        "niche_id": niche_id,
        "content_type": content_type,
        "sampled_videos": sampled_videos,
        "unique_creators": unique_creators,
        "median_views": _round_or_none(median_views, 1),
        "total_views": total_views,
        "median_avg_vph": _round_or_none(median_avg_vph, 2),
        "median_interval_vph": _round_or_none(median_interval_vph, 2),
        "median_growth_pct_24h": _round_or_none(median_growth_24h, 2),
        "median_crp": _round_or_none(median_crp, 3),
        "median_views_to_subs": _round_or_none(median_vts, 3),
        "breakout_count": breakout_count,
        "breakout_frequency": breakout_freq,
        "recent_uploads_7d": recent_7d,
        "recent_uploads_30d": recent_30d,
        "median_subscribers": _round_or_none(median_subs, 1),
        "creator_concentration_hhi": hhi,
        "top_creator_share": top_share,
        "short_form_count": short_cnt,
        "long_form_count": long_cnt,
        "small_creator_video_count": seg_analysis["small_creator_video_count"],
        "small_creator_unique_count": seg_analysis["small_creator_unique_count"],
        "small_creator_breakout_count": seg_analysis["small_creator_breakout_count"],
        "small_creator_breakout_rate": seg_analysis["small_creator_breakout_rate"],
        "small_creator_success_rate": seg_analysis["small_creator_success_rate"],
        "small_creator_median_crp": seg_analysis["small_creator_median_crp"],
        "non_large_creator_share": seg_analysis["non_large_creator_share"],
        "data_freshness_hours": freshness_hours,
        "metadata_completeness": metadata_completeness,
        "with_history_fraction": round(with_history_frac, 4),
        "with_baseline_fraction": round(with_baseline_frac, 4),
        "creator_segments": seg_analysis,
        "pattern_analysis": patterns,
        "format_distribution": patterns["format_distribution"],
    }


def compute_evidence_confidence(
    raw: dict[str, Any],
    *,
    config: NicheAnalysisConfig,
) -> tuple[float, str, dict[str, Any]]:
    """Compute separate Evidence Confidence (0-100) reflecting data quality and sample depth."""
    n_vids = int(raw["sampled_videos"])
    n_creators = int(raw["unique_creators"])
    meta_comp = float(raw.get("metadata_completeness") or 0.0)
    hist_frac = float(raw.get("with_history_fraction") or 0.0)
    base_frac = float(raw.get("with_baseline_fraction") or 0.0)
    fresh_h = _safe_float(raw.get("data_freshness_hours"))

    # Smooth saturating curves in [0, 100]
    sample_score = 100.0 * min(1.0, math.log1p(n_vids) / math.log1p(15))
    creator_score = 100.0 * min(1.0, math.log1p(n_creators) / math.log1p(8))
    metadata_score = 100.0 * max(0.0, min(1.0, meta_comp))
    history_score = 100.0 * max(0.0, min(1.0, hist_frac))
    baseline_score = 100.0 * max(0.0, min(1.0, base_frac))
    if fresh_h is None:
        freshness_score = 0.0
    elif fresh_h <= 24.0:
        freshness_score = 100.0
    elif fresh_h <= 168.0:
        freshness_score = max(20.0, 100.0 - 80.0 * ((fresh_h - 24.0) / 144.0))
    else:
        freshness_score = 15.0

    total = (
        0.25 * sample_score
        + 0.20 * creator_score
        + 0.15 * metadata_score
        + 0.15 * history_score
        + 0.10 * freshness_score
        + 0.15 * baseline_score
    )
    score = round(max(0.0, min(100.0, total)), 1)

    limitations: list[str] = []
    if n_vids < config.min_videos_for_ranking:
        limitations.append(
            f"Only {n_vids} sampled videos (minimum {config.min_videos_for_ranking} for ranking)."
        )
    elif n_vids < 6:
        limitations.append(f"Small video sample ({n_vids} videos); metrics may shift with more data.")
    if n_creators < config.min_creators_for_ranking:
        limitations.append(
            f"Only {n_creators} unique creator(s) (minimum {config.min_creators_for_ranking} for ranking)."
        )
    if hist_frac < 0.35:
        limitations.append("Limited multi-snapshot history; observed interval momentum is sparse.")
    if base_frac < 0.35:
        limitations.append("Few videos have >=3 same-format channel baseline peers for breakout verification.")
    if fresh_h is not None and fresh_h > 72.0:
        limitations.append(f"Latest observation is {fresh_h:.0f}h old.")
    if raw.get("top_creator_share") is not None and raw["top_creator_share"] >= 0.55:
        limitations.append(
            f"High creator concentration: top creator accounts for {raw['top_creator_share']*100:.0f}% of sampled videos."
        )

    below_min = (
        n_vids < config.min_videos_for_ranking or n_creators < config.min_creators_for_ranking
    )
    if below_min or score < 25.0:
        label = "insufficient"
    elif score >= 75.0:
        label = "high"
    elif score >= 50.0:
        label = "moderate"
    else:
        label = "low"

    breakdown = {
        "score": score,
        "label": label,
        "components": {
            "sample_size": round(sample_score, 1),
            "unique_creators": round(creator_score, 1),
            "metadata_completeness": round(metadata_score, 1),
            "observation_history": round(history_score, 1),
            "data_freshness": round(freshness_score, 1),
            "baseline_availability": round(baseline_score, 1),
        },
        "limitations": limitations,
    }
    return score, label, breakdown


def _robust_normalize_series(values: dict[str, float | None]) -> dict[str, float | None]:
    """Normalize a dict of {niche_id: raw_value} into [0, 100] using robust rank + IQR scaling.

    Handles single-niche sets gracefully without collapsing to 0 or 100 artificially.
    """
    valid = [(k, v) for k, v in values.items() if v is not None and not math.isnan(v)]
    out: dict[str, float | None] = {k: None for k in values}
    if not valid:
        return out
    if len(valid) == 1:
        # Single comparable niche: assign neutral calibrated mid-high value based on positivity
        k, v = valid[0]
        out[k] = 55.0 if v > 0 else 25.0
        return out

    arr = np.array([v for _, v in valid], dtype=np.float64)
    q10, q90 = np.percentile(arr, [10, 90])
    # Rank percentile (handles outliers robustly)
    ranks = pd.Series(arr).rank(method="average", pct=True).to_numpy()
    rank_scores = 100.0 * (ranks - 0.5 / len(valid))

    if q90 > q10:
        clipped = np.clip((arr - q10) / (q90 - q10), 0.0, 1.0) * 100.0
        blended = 0.55 * rank_scores + 0.45 * clipped
    else:
        blended = np.full(len(valid), 50.0, dtype=np.float64)

    for (k, _), sc in zip(valid, blended):
        out[k] = round(float(np.clip(sc, 0.0, 100.0)), 1)
    return out


def score_niches_by_content_type(
    raw_metrics_list: list[dict[str, Any]],
    *,
    config: NicheAnalysisConfig | None = None,
    allow_derived_metrics: bool = True,
) -> list[dict[str, Any]]:
    """Compute deterministic V4 Opportunity Scores (0-100) and Evidence Confidence per niche.

    - Normalizes component metrics within each content_type (`long_form` vs `short_form`).
    - Redistributes weights when optional components are missing (never silently zeros them).
    - Marks niches with insufficient evidence as unranked (`opportunity_score=None`).
    """
    cfg = config or load_niche_analysis_config()
    weights = cfg.weights.as_map()

    # Group by content_type so Shorts and long-form are never normalized against each other.
    by_type: dict[str, list[dict[str, Any]]] = {}
    for item in raw_metrics_list:
        by_type.setdefault(item["content_type"], []).append(item)

    scored_results: list[dict[str, Any]] = []

    for ctype, items in by_type.items():
        # Compute raw composite inputs for each of the 5 opportunity components.
        demand_raw: dict[str, float | None] = {}
        momentum_raw: dict[str, float | None] = {}
        small_raw: dict[str, float | None] = {}
        breakout_raw: dict[str, float | None] = {}
        access_raw: dict[str, float | None] = {}

        for m in items:
            nid = m["niche_id"]

            # 1. Demand: log(median_views) + log(median_avg_vph)
            mv = _safe_float(m.get("median_views"))
            mvph = _safe_float(m.get("median_avg_vph"))
            if mv is not None and mvph is not None:
                demand_raw[nid] = 0.5 * math.log1p(max(0.0, mv)) + 0.5 * math.log1p(max(0.0, mvph))
            elif mv is not None:
                demand_raw[nid] = math.log1p(max(0.0, mv))
            else:
                demand_raw[nid] = None

            # 2. Observed growth & momentum (strictly requires observed interval metrics)
            ivph = _safe_float(m.get("median_interval_vph"))
            g24 = _safe_float(m.get("median_growth_pct_24h"))
            if allow_derived_metrics and (ivph is not None or g24 is not None):
                parts = []
                if ivph is not None:
                    parts.append(math.log1p(max(0.0, ivph)))
                if g24 is not None:
                    parts.append(math.log1p(max(0.0, g24)))
                momentum_raw[nid] = float(np.mean(parts))
            else:
                momentum_raw[nid] = None

            # 3. Small creator success (combines small creator breakout rate, success rate, and CRP)
            sc_vids = int(m.get("small_creator_video_count") or 0)
            sc_brk_rate = _safe_float(m.get("small_creator_breakout_rate"))
            sc_succ_rate = _safe_float(m.get("small_creator_success_rate"))
            sc_crp = _safe_float(m.get("small_creator_median_crp"))
            if allow_derived_metrics and sc_vids > 0:
                comp_vals = []
                if sc_brk_rate is not None:
                    comp_vals.append(sc_brk_rate * 2.5)
                if sc_succ_rate is not None:
                    comp_vals.append(sc_succ_rate * 1.5)
                if sc_crp is not None:
                    comp_vals.append(math.log1p(max(0.0, sc_crp)))
                small_raw[nid] = float(np.mean(comp_vals)) if comp_vals else None
            else:
                small_raw[nid] = None

            # 4. Breakout frequency (requires baseline-backed breakout frequency or median CRP)
            bfreq = _safe_float(m.get("breakout_frequency"))
            mcrp = _safe_float(m.get("median_crp"))
            if allow_derived_metrics and (bfreq is not None or mcrp is not None):
                bparts = []
                if bfreq is not None:
                    bparts.append(bfreq * 3.0)
                if mcrp is not None:
                    bparts.append(math.log1p(max(0.0, mcrp)))
                breakout_raw[nid] = float(np.mean(bparts))
            else:
                breakout_raw[nid] = None

            # 5. Sampled competitive accessibility:
            # Never equates low video count with low competition!
            # Uses creator dispersion (1 - HHI), inverse top-creator share, non-large share,
            # and small-creator presence.
            hhi = _safe_float(m.get("creator_concentration_hhi"))
            top_sh = _safe_float(m.get("top_creator_share"))
            non_large = _safe_float(m.get("non_large_creator_share"))
            if hhi is not None and top_sh is not None and m["unique_creators"] >= 2:
                dispersion = max(0.0, 1.0 - hhi)
                non_dom = max(0.0, 1.0 - top_sh)
                nl_factor = non_large if non_large is not None else 0.5
                small_presence = min(1.0, sc_vids / max(1, m["sampled_videos"]))
                access_raw[nid] = (
                    0.35 * dispersion
                    + 0.25 * non_dom
                    + 0.25 * nl_factor
                    + 0.15 * small_presence
                )
            else:
                access_raw[nid] = None

        # Normalize only across rank-eligible niches (or all if too few eligible)
        norm_demand = _robust_normalize_series(demand_raw)
        norm_momentum = _robust_normalize_series(momentum_raw)
        norm_small = _robust_normalize_series(small_raw)
        norm_breakout = _robust_normalize_series(breakout_raw)
        norm_access = _robust_normalize_series(access_raw)

        for m in items:
            nid = m["niche_id"]
            conf_score, conf_label, conf_breakdown = compute_evidence_confidence(m, config=cfg)

            eligible = (
                m["sampled_videos"] >= cfg.min_videos_for_ranking
                and m["unique_creators"] >= cfg.min_creators_for_ranking
                and allow_derived_metrics
            )

            comp_scores: dict[str, float | None] = {
                "demand": norm_demand[nid],
                "momentum": norm_momentum[nid],
                "small_creator_success": norm_small[nid],
                "breakout_frequency": norm_breakout[nid],
                "competitive_accessibility": norm_access[nid],
            }

            available = {k: v for k, v in comp_scores.items() if v is not None}
            missing = [k for k, v in comp_scores.items() if v is None]

            if not eligible or len(available) < 2:
                opp_score = None
                is_provisional = True
                effective_weights = {k: 0.0 for k in weights}
                if not allow_derived_metrics:
                    explanation = (
                        "Opportunity scoring disabled by compliance gate "
                        "(YT_ALLOW_DERIVED_METRICS=false)."
                    )
                elif not eligible:
                    explanation = (
                        f"Unranked (insufficient evidence): requires >= {cfg.min_videos_for_ranking} "
                        f"sampled videos and >= {cfg.min_creators_for_ranking} unique creators."
                    )
                else:
                    explanation = "Unranked: fewer than 2 scoring components available."
            else:
                avail_weight_sum = sum(weights[k] for k in available)
                effective_weights = {
                    k: round(weights[k] / avail_weight_sum, 4) if k in available else 0.0
                    for k in weights
                }
                weighted_sum = sum(
                    effective_weights[k] * float(available[k]) for k in available
                )
                opp_score = round(float(np.clip(weighted_sum, 0.0, 100.0)), 1)
                is_provisional = len(missing) > 0 or conf_label in ("low", "insufficient")

                # Transparent human-readable score explanation
                top_drivers = sorted(available.items(), key=lambda kv: -float(kv[1]))[:2]
                driver_txt = ", ".join(
                    f"{k.replace('_', ' ')} ({v:.0f}/100)" for k, v in top_drivers
                )
                if missing:
                    miss_txt = ", ".join(k.replace("_", " ") for k in missing)
                    explanation = (
                        f"Provisional score {opp_score:.1f}/100 driven by {driver_txt}. "
                        f"Weights redistributed because {miss_txt} data is unavailable."
                    )
                else:
                    explanation = f"Score {opp_score:.1f}/100 driven primarily by {driver_txt}."

            score_breakdown = {
                "scoring_version": cfg.scoring_version,
                "opportunity_score": opp_score,
                "rank_eligible": bool(eligible and opp_score is not None),
                "is_provisional": is_provisional,
                "base_weights": weights,
                "effective_weights": effective_weights,
                "components": {
                    k: {
                        "score": comp_scores[k],
                        "base_weight": weights[k],
                        "effective_weight": effective_weights[k],
                        "available": comp_scores[k] is not None,
                    }
                    for k in weights
                },
                "missing_components": missing,
                "explanation": explanation,
            }

            scored_results.append(
                {
                    **m,
                    "opportunity_score": opp_score,
                    "opportunity_rank_eligible": bool(eligible and opp_score is not None),
                    "is_provisional": is_provisional,
                    "confidence_score": conf_score,
                    "confidence_label": conf_label,
                    "scoring_version": cfg.scoring_version,
                    "score_breakdown": score_breakdown,
                    "confidence_breakdown": conf_breakdown,
                }
            )

    return scored_results
