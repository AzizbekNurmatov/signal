"""Niche Radar (V4) query, detail, history, pattern, and background analysis service."""

from __future__ import annotations

import json
import math
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from yt_analytics.analytics import load_metrics
from yt_analytics.clustering import rename_niche
from yt_analytics.config import (
    load_compliance_config,
    load_niche_analysis_config,
)
from yt_analytics.db import connect, get_active_lock
from yt_analytics.embeddings import blob_to_vector
from yt_analytics.niche_pipeline import NICHE_ANALYSIS_LOCK, run_niche_analysis

NICHE_SORT_COLUMNS = {
    "opportunity_score",
    "confidence_score",
    "sampled_videos",
    "unique_creators",
    "median_views",
    "total_views",
    "median_avg_vph",
    "median_interval_vph",
    "median_growth_pct_24h",
    "median_crp",
    "breakout_frequency",
    "breakout_count",
    "small_creator_breakout_rate",
    "small_creator_success_rate",
    "recent_uploads_7d",
    "name",
}


def _loads_json(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return default


def _compliance_dict(allow_derived_metrics: bool | None) -> dict[str, Any]:
    cfg = load_compliance_config()
    d = cfg.to_dict()
    if allow_derived_metrics is not None:
        d["allow_derived_metrics"] = bool(allow_derived_metrics)
    return d


def _clean_num(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            return None
        return round(val, 4)
    if pd.isna(val):
        return None
    if hasattr(val, "item"):
        return _clean_num(val.item())
    return val


def _format_niche_row(row: sqlite3.Row) -> dict[str, Any]:
    score_bd = _loads_json(row["score_breakdown_json"], {})
    conf_bd = _loads_json(row["confidence_breakdown_json"], {})
    keywords = _loads_json(row["keywords_json"], [])
    rep_titles = _loads_json(row["representative_titles_json"], [])
    comps = score_bd.get("components", {}) if isinstance(score_bd, dict) else {}

    display_label = row["custom_label"] or row["auto_label"]
    return {
        "id": str(row["id"]),
        "slug": str(row["slug"]),
        "name": str(display_label),
        "auto_label": str(row["auto_label"]),
        "custom_label": row["custom_label"],
        "description": row["description"] or "",
        "broad_category": row["broad_category"] or "unclassified",
        "content_type": str(row["content_type"]),
        "keywords": keywords,
        "representative_titles": rep_titles,
        "first_discovered_at": row["first_discovered_at"],
        "last_seen_at": row["last_seen_at"],
        "observed_at": row["observed_at"],
        "sampled_videos": int(row["sampled_videos"]),
        "unique_creators": int(row["unique_creators"]),
        "median_views": row["median_views"],
        "total_views": row["total_views"],
        "median_avg_vph": row["median_avg_vph"],
        "median_interval_vph": row["median_interval_vph"],
        "median_growth_pct_24h": row["median_growth_pct_24h"],
        "median_crp": row["median_crp"],
        "median_views_to_subs": row["median_views_to_subs"],
        "breakout_count": int(row["breakout_count"] or 0),
        "breakout_frequency": row["breakout_frequency"],
        "recent_uploads_7d": int(row["recent_uploads_7d"] or 0),
        "recent_uploads_30d": int(row["recent_uploads_30d"] or 0),
        "median_subscribers": row["median_subscribers"],
        "creator_concentration_hhi": row["creator_concentration_hhi"],
        "top_creator_share": row["top_creator_share"],
        "short_form_count": int(row["short_form_count"] or 0),
        "long_form_count": int(row["long_form_count"] or 0),
        "small_creator_video_count": int(row["small_creator_video_count"] or 0),
        "small_creator_unique_count": int(row["small_creator_unique_count"] or 0),
        "small_creator_breakout_count": int(row["small_creator_breakout_count"] or 0),
        "small_creator_breakout_rate": row["small_creator_breakout_rate"],
        "small_creator_success_rate": row["small_creator_success_rate"],
        "opportunity_score": row["opportunity_score"],
        "opportunity_rank_eligible": bool(row["opportunity_rank_eligible"]),
        "is_provisional": bool(row["is_provisional"]),
        "confidence_score": row["confidence_score"],
        "confidence_label": row["confidence_label"] or "insufficient",
        "scoring_version": row["scoring_version"],
        "data_freshness_hours": row["data_freshness_hours"],
        "metadata_completeness": row["metadata_completeness"],
        "component_scores": {
            "demand": comps.get("demand", {}).get("score"),
            "momentum": comps.get("momentum", {}).get("score"),
            "small_creator_success": comps.get("small_creator_success", {}).get("score"),
            "breakout_frequency": comps.get("breakout_frequency", {}).get("score"),
            "competitive_accessibility": comps.get("competitive_accessibility", {}).get("score"),
        },
        "missing_components": score_bd.get("missing_components", []),
        "score_explanation": score_bd.get("explanation", ""),
        "limitations": conf_bd.get("limitations", []),
    }


def _fetch_latest_active_niches(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT
            n.id, n.slug, n.auto_label, n.custom_label, n.description,
            n.broad_category, n.content_type, n.keywords_json,
            n.representative_titles_json, n.first_discovered_at, n.last_seen_at,
            s.observed_at, s.sampled_videos, s.unique_creators,
            s.median_views, s.total_views, s.median_avg_vph,
            s.median_interval_vph, s.median_growth_pct_24h, s.median_crp,
            s.median_views_to_subs, s.breakout_count, s.breakout_frequency,
            s.recent_uploads_7d, s.recent_uploads_30d, s.median_subscribers,
            s.creator_concentration_hhi, s.top_creator_share,
            s.short_form_count, s.long_form_count,
            s.small_creator_video_count, s.small_creator_unique_count,
            s.small_creator_breakout_count, s.small_creator_breakout_rate,
            s.small_creator_success_rate,
            s.opportunity_score, s.opportunity_rank_eligible, s.is_provisional,
            s.confidence_score, s.confidence_label, s.scoring_version,
            s.score_breakdown_json, s.confidence_breakdown_json,
            s.creator_segments_json, s.pattern_analysis_json,
            s.format_distribution_json, s.data_freshness_hours, s.metadata_completeness
        FROM niches n
        JOIN niche_metric_snapshots s ON s.niche_id = n.id
        WHERE n.is_active = 1
          AND s.id = (
              SELECT MAX(t.id) FROM niche_metric_snapshots t WHERE t.niche_id = n.id
          )
        ORDER BY
            CASE WHEN s.opportunity_score IS NULL THEN 1 ELSE 0 END ASC,
            s.opportunity_score DESC,
            s.sampled_videos DESC
        """
    ).fetchall()


def _format_run_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "id": int(row["id"]),
        "status": str(row["status"]),
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "duration_seconds": row["duration_seconds"],
        "trigger_source": row["trigger_source"],
        "embedding_model": row["embedding_model"],
        "embedding_backend": row["embedding_backend"],
        "clustering_algorithm": row["clustering_algorithm"],
        "scoring_version": row["scoring_version"],
        "videos_analyzed": int(row["videos_analyzed"] or 0),
        "embeddings_computed": int(row["embeddings_computed"] or 0),
        "embeddings_cached": int(row["embeddings_cached"] or 0),
        "niches_discovered": int(row["niches_discovered"] or 0),
        "unclassified_videos": int(row["unclassified_videos"] or 0),
        "message": row["message"],
        "warnings": _loads_json(row["warnings_json"], []),
    }


def get_niche_radar_overview(
    conn: sqlite3.Connection,
    db_path: Path,
    *,
    content_type: str = "all",
    allow_derived_metrics: bool | None = None,
) -> dict[str, Any]:
    cfg = load_niche_analysis_config()
    rows = _fetch_latest_active_niches(conn)
    items = [_format_niche_row(r) for r in rows]

    if content_type in ("long_form", "short_form"):
        filtered = [x for x in items if x["content_type"] == content_type]
    else:
        filtered = items

    total_videos = int(conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0])
    assigned_videos = int(
        conn.execute(
            "SELECT COUNT(*) FROM video_niche_assignments WHERE assignment_status = 'assigned'"
        ).fetchone()[0]
    )
    unclassified_videos = int(
        conn.execute(
            "SELECT COUNT(*) FROM video_niche_assignments WHERE assignment_status = 'unclassified'"
        ).fetchone()[0]
    )

    high_opp = sum(
        1
        for x in filtered
        if x["opportunity_score"] is not None
        and x["opportunity_score"] >= cfg.high_opportunity_threshold
    )
    strong_small = sum(
        1
        for x in filtered
        if (x["component_scores"].get("small_creator_success") or 0)
        >= cfg.strong_small_creator_threshold
    )
    pos_momentum = sum(
        1
        for x in filtered
        if (x["median_interval_vph"] is not None and x["median_interval_vph"] > 0)
        and (
            (x["median_growth_pct_24h"] is not None and x["median_growth_pct_24h"] > 0)
            or (x["component_scores"].get("momentum") or 0) >= 55.0
        )
    )

    latest_run = conn.execute(
        "SELECT * FROM niche_analysis_runs ORDER BY id DESC LIMIT 1"
    ).fetchone()
    last_success = conn.execute(
        "SELECT * FROM niche_analysis_runs WHERE status IN ('completed', 'insufficient_data') ORDER BY id DESC LIMIT 1"
    ).fetchone()

    broad_categories = sorted(
        {x["broad_category"] for x in items if x["broad_category"] and x["broad_category"] != "unclassified"}
    )

    landscape = [
        {
            "id": x["id"],
            "name": x["name"],
            "broad_category": x["broad_category"],
            "content_type": x["content_type"],
            "opportunity_score": x["opportunity_score"],
            "demand_score": x["component_scores"].get("demand"),
            "competitive_accessibility_score": x["component_scores"].get("competitive_accessibility"),
            "small_creator_success_score": x["component_scores"].get("small_creator_success"),
            "breakout_frequency": x["breakout_frequency"],
            "sampled_videos": x["sampled_videos"],
            "unique_creators": x["unique_creators"],
            "confidence_label": x["confidence_label"],
            "is_provisional": x["is_provisional"],
        }
        for x in filtered
        if x["component_scores"].get("demand") is not None
        and x["component_scores"].get("competitive_accessibility") is not None
    ]

    coverage_pct = round(100.0 * assigned_videos / total_videos, 1) if total_videos > 0 else 0.0

    return {
        "database": db_path.name,
        "is_demo": "demo" in db_path.stem.lower(),
        "kpis": {
            "discovered_niches": len(filtered),
            "total_discovered_niches": len(items),
            "high_opportunity_niches": high_opp,
            "strong_small_creator_niches": strong_small,
            "positive_momentum_niches": pos_momentum,
            "tracked_videos": total_videos,
            "assigned_videos": assigned_videos,
            "unclassified_videos": unclassified_videos,
            "sample_coverage_pct": coverage_pct,
        },
        "last_analysis": _format_run_row(last_success),
        "latest_run": _format_run_row(latest_run),
        "broad_categories": broad_categories,
        "landscape": landscape,
        "scoring_config": cfg.to_dict(),
        "compliance": _compliance_dict(allow_derived_metrics),
        "dataset_note": (
            "Niche Radar reflects only videos sampled in your local SQLite database — "
            "not platform-wide YouTube market volume. Shorts (<=180s) and long-form (>180s) "
            "are clustered and scored separately."
        ),
    }


def query_niche_radar_niches(
    conn: sqlite3.Connection,
    *,
    q: str | None = None,
    broad_category: str | None = None,
    content_type: str = "long_form",
    days: int | None = None,
    min_confidence: str | None = None,
    include_insufficient: bool = True,
    sort_by: str = "opportunity_score",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 25,
    allow_derived_metrics: bool | None = None,
) -> dict[str, Any]:
    rows = _fetch_latest_active_niches(conn)
    items = [_format_niche_row(r) for r in rows]

    if content_type in ("long_form", "short_form"):
        items = [x for x in items if x["content_type"] == content_type]

    if broad_category and broad_category != "all":
        items = [x for x in items if x["broad_category"].lower() == broad_category.lower()]

    if q and q.strip():
        needle = q.strip().lower()
        items = [
            x
            for x in items
            if needle in x["name"].lower()
            or needle in x["description"].lower()
            or needle in x["broad_category"].lower()
            or any(needle in kw.lower() for kw in x["keywords"])
        ]

    if not include_insufficient:
        items = [x for x in items if x["opportunity_rank_eligible"]]

    conf_rank = {"high": 3, "moderate": 2, "low": 1, "insufficient": 0}
    if min_confidence and min_confidence in conf_rank:
        min_r = conf_rank[min_confidence]
        items = [x for x in items if conf_rank.get(x["confidence_label"], 0) >= min_r]

    if days is not None and days > 0:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        # Keep niches that have at least one video published within `days` or seen recently
        recent_niche_ids = {
            str(r["niche_id"])
            for r in conn.execute(
                """
                SELECT DISTINCT a.niche_id
                FROM video_niche_assignments a
                JOIN videos v ON v.id = a.video_id
                WHERE a.niche_id IS NOT NULL AND v.published_at >= ?
                """,
                (cutoff,),
            ).fetchall()
        }
        items = [x for x in items if x["id"] in recent_niche_ids]

    effective_sort = sort_by if sort_by in NICHE_SORT_COLUMNS else "opportunity_score"
    reverse = sort_dir != "asc"

    def _sort_key(item: dict[str, Any]):
        val = item.get(effective_sort)
        if effective_sort == "name":
            return (0, str(val or "").lower())
        if val is None:
            return (1, 0.0)
        return (0, -float(val) if reverse else float(val))

    if effective_sort == "name":
        items.sort(key=lambda x: str(x["name"]).lower(), reverse=reverse)
    else:
        items.sort(key=_sort_key)

    total = len(items)
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    safe_page = min(max(1, page), total_pages)
    start = (safe_page - 1) * page_size
    page_items = items[start : start + page_size]

    last_run = conn.execute(
        "SELECT finished_at FROM niche_analysis_runs WHERE status IN ('completed', 'insufficient_data') ORDER BY id DESC LIMIT 1"
    ).fetchone()

    return {
        "items": page_items,
        "total": total,
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
        "effective_sort": effective_sort,
        "sort_dir": sort_dir,
        "last_analysis_at": last_run["finished_at"] if last_run else None,
        "compliance": _compliance_dict(allow_derived_metrics),
    }


def _compute_related_niches(
    conn: sqlite3.Connection, niche_id: str, limit: int = 5
) -> list[dict[str, Any]]:
    target = conn.execute(
        "SELECT id, centroid_blob, centroid_model, content_type FROM niches WHERE id = ?",
        (niche_id,),
    ).fetchone()
    if target is None or not target["centroid_blob"]:
        return []
    t_vec = blob_to_vector(target["centroid_blob"])
    others = conn.execute(
        """
        SELECT n.id, n.auto_label, n.custom_label, n.broad_category, n.content_type,
               n.centroid_blob, n.centroid_model,
               s.opportunity_score, s.sampled_videos, s.confidence_label
        FROM niches n
        JOIN niche_metric_snapshots s ON s.niche_id = n.id
        WHERE n.is_active = 1 AND n.id != ?
          AND s.id = (SELECT MAX(t.id) FROM niche_metric_snapshots t WHERE t.niche_id = n.id)
        """,
        (niche_id,),
    ).fetchall()

    scored: list[tuple[float, dict[str, Any]]] = []
    for o in others:
        if not o["centroid_blob"] or o["centroid_model"] != target["centroid_model"]:
            continue
        o_vec = blob_to_vector(o["centroid_blob"])
        if o_vec.shape != t_vec.shape:
            continue
        sim = float(np.dot(t_vec, o_vec))
        if sim > 0.15:
            scored.append(
                (
                    sim,
                    {
                        "id": str(o["id"]),
                        "name": str(o["custom_label"] or o["auto_label"]),
                        "broad_category": o["broad_category"] or "unclassified",
                        "content_type": str(o["content_type"]),
                        "similarity": round(sim, 3),
                        "opportunity_score": o["opportunity_score"],
                        "sampled_videos": int(o["sampled_videos"]),
                        "confidence_label": o["confidence_label"] or "insufficient",
                    },
                )
            )
    scored.sort(key=lambda x: -x[0])
    return [item for _, item in scored[:limit]]


def _load_niche_video_records(
    conn: sqlite3.Connection,
    niche_id: str,
    *,
    allow_derived_metrics: bool | None = None,
) -> list[dict[str, Any]]:
    cfg = load_niche_analysis_config()
    assign_rows = conn.execute(
        """
        SELECT video_id, similarity_score, cluster_probability
        FROM video_niche_assignments
        WHERE niche_id = ?
        """,
        (niche_id,),
    ).fetchall()
    if not assign_rows:
        return []
    sim_map = {str(r["video_id"]): r["similarity_score"] for r in assign_rows}
    vid_set = set(sim_map.keys())

    df = load_metrics(conn, allow_derived_metrics=allow_derived_metrics)
    if df.empty:
        return []
    sub = df[df["id"].astype(str).isin(vid_set)].copy()
    if sub.empty:
        return []

    cls_map = {
        str(r["video_id"]): (str(r["broad_category"]), str(r["content_format"]))
        for r in conn.execute(
            "SELECT video_id, broad_category, content_format FROM video_classifications"
        ).fetchall()
    }
    ch_hidden = {
        str(r["id"]): bool(r["hidden_subscribers"])
        for r in conn.execute("SELECT id, hidden_subscribers FROM channels").fetchall()
    }

    records: list[dict[str, Any]] = []
    for _, row in sub.iterrows():
        vid = str(row["id"])
        cid = str(row["channel_id"])
        subs = _clean_num(row.get("subscriber_count"))
        seg = cfg.segments.classify(subs, hidden=ch_hidden.get(cid, False))
        broad_cat, content_fmt = cls_map.get(vid, ("unclassified", "unclassified"))
        records.append(
            {
                "id": vid,
                "title": str(row["title"]),
                "channel_id": cid,
                "channel_title": str(row.get("channel_title") or "Unknown channel"),
                "subscriber_count": int(subs) if subs is not None else None,
                "creator_segment": seg,
                "is_small_creator": cfg.segments.is_small_creator(seg),
                "published_at": str(row["published_at"]),
                "observed_at": str(row["observed_at"]),
                "duration_seconds": _clean_num(row.get("duration_seconds")),
                "duration_bucket": str(row.get("duration_bucket") or "unknown"),
                "thumbnail_url": _clean_num(row.get("thumbnail_url")),
                "url": str(row.get("url") or f"https://www.youtube.com/watch?v={vid}"),
                "view_count": _clean_num(row.get("view_count")),
                "like_count": _clean_num(row.get("like_count")),
                "comment_count": _clean_num(row.get("comment_count")),
                "avg_views_per_hour": _clean_num(row.get("avg_views_per_hour")),
                "recent_velocity_vph": _clean_num(row.get("recent_velocity_vph")),
                "channel_relative_performance": _clean_num(row.get("channel_relative_performance")),
                "views_to_subscriber_ratio": _clean_num(row.get("views_to_subscriber_ratio")),
                "baseline_peer_count": int(row.get("baseline_peer_count") or 0),
                "is_small_channel_breakout": bool(row.get("is_small_channel_breakout")),
                "trend_classification": str(row.get("trend_classification") or "insufficient_data"),
                "trend_reason": str(row.get("trend_reason") or ""),
                "broad_category": broad_cat,
                "content_format": content_fmt,
                "similarity_score": sim_map.get(vid),
            }
        )
    return records


def get_niche_detail(
    conn: sqlite3.Connection,
    niche_id: str,
    *,
    allow_derived_metrics: bool | None = None,
) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT
            n.id, n.slug, n.auto_label, n.custom_label, n.description,
            n.broad_category, n.content_type, n.keywords_json,
            n.representative_titles_json, n.first_discovered_at, n.last_seen_at,
            s.observed_at, s.sampled_videos, s.unique_creators,
            s.median_views, s.total_views, s.median_avg_vph,
            s.median_interval_vph, s.median_growth_pct_24h, s.median_crp,
            s.median_views_to_subs, s.breakout_count, s.breakout_frequency,
            s.recent_uploads_7d, s.recent_uploads_30d, s.median_subscribers,
            s.creator_concentration_hhi, s.top_creator_share,
            s.short_form_count, s.long_form_count,
            s.small_creator_video_count, s.small_creator_unique_count,
            s.small_creator_breakout_count, s.small_creator_breakout_rate,
            s.small_creator_success_rate,
            s.opportunity_score, s.opportunity_rank_eligible, s.is_provisional,
            s.confidence_score, s.confidence_label, s.scoring_version,
            s.score_breakdown_json, s.confidence_breakdown_json,
            s.creator_segments_json, s.pattern_analysis_json,
            s.format_distribution_json, s.data_freshness_hours, s.metadata_completeness
        FROM niches n
        JOIN niche_metric_snapshots s ON s.niche_id = n.id
        WHERE n.id = ?
          AND s.id = (SELECT MAX(t.id) FROM niche_metric_snapshots t WHERE t.niche_id = n.id)
        """,
        (niche_id,),
    ).fetchone()
    if row is None:
        return None

    base = _format_niche_row(row)
    score_breakdown = _loads_json(row["score_breakdown_json"], {})
    confidence_breakdown = _loads_json(row["confidence_breakdown_json"], {})
    creator_segments = _loads_json(row["creator_segments_json"], {})
    pattern_analysis = _loads_json(row["pattern_analysis_json"], {})
    format_distribution = _loads_json(row["format_distribution_json"], [])

    videos = _load_niche_video_records(
        conn, niche_id, allow_derived_metrics=allow_derived_metrics
    )
    # Rank successful videos by breakout/CRP first, then views
    successful_videos = sorted(
        videos,
        key=lambda v: (
            1 if v["is_small_channel_breakout"] else 0,
            1 if v["trend_classification"] == "breakout" else 0,
            v["channel_relative_performance"] or 0.0,
            v["view_count"] or 0,
        ),
        reverse=True,
    )[:15]

    # Group successful smaller creators
    small_by_ch: dict[str, list[dict[str, Any]]] = {}
    for v in videos:
        if v["is_small_creator"]:
            small_by_ch.setdefault(v["channel_id"], []).append(v)

    successful_small_creators: list[dict[str, Any]] = []
    for cid, ch_vids in small_by_ch.items():
        ch_vids_sorted = sorted(
            ch_vids,
            key=lambda x: (x["channel_relative_performance"] or 0.0, x["view_count"] or 0),
            reverse=True,
        )
        top_v = ch_vids_sorted[0]
        views_list = [x["view_count"] for x in ch_vids if x["view_count"] is not None]
        crp_list = [
            x["channel_relative_performance"]
            for x in ch_vids
            if x["channel_relative_performance"] is not None
        ]
        brk_cnt = sum(
            1
            for x in ch_vids
            if x["is_small_channel_breakout"] or x["trend_classification"] == "breakout"
        )
        successful_small_creators.append(
            {
                "channel_id": cid,
                "channel_title": top_v["channel_title"],
                "subscriber_count": top_v["subscriber_count"],
                "creator_segment": top_v["creator_segment"],
                "video_count": len(ch_vids),
                "breakout_count": brk_cnt,
                "median_views": round(float(np.median(views_list)), 1) if views_list else None,
                "max_crp": round(max(crp_list), 2) if crp_list else None,
                "top_video": {
                    "id": top_v["id"],
                    "title": top_v["title"],
                    "view_count": top_v["view_count"],
                    "channel_relative_performance": top_v["channel_relative_performance"],
                },
            }
        )
    successful_small_creators.sort(
        key=lambda c: (c["breakout_count"], c["max_crp"] or 0.0, c["median_views"] or 0.0),
        reverse=True,
    )

    history_count = int(
        conn.execute(
            "SELECT COUNT(*) FROM niche_metric_snapshots WHERE niche_id = ?", (niche_id,)
        ).fetchone()[0]
    )

    return {
        "niche": base,
        "score_breakdown": score_breakdown,
        "confidence_breakdown": confidence_breakdown,
        "creator_segments": creator_segments,
        "pattern_analysis": pattern_analysis,
        "format_distribution": format_distribution,
        "successful_videos": successful_videos,
        "successful_small_creators": successful_small_creators[:10],
        "related_niches": _compute_related_niches(conn, niche_id, limit=5),
        "history_count": history_count,
        "compliance": _compliance_dict(allow_derived_metrics),
    }


def get_niche_history(conn: sqlite3.Connection, niche_id: str) -> dict[str, Any] | None:
    niche = conn.execute(
        "SELECT id, auto_label, custom_label, content_type FROM niches WHERE id = ?",
        (niche_id,),
    ).fetchone()
    if niche is None:
        return None
    rows = conn.execute(
        """
        SELECT observed_at, run_id, sampled_videos, unique_creators,
               median_views, total_views, median_avg_vph, median_interval_vph,
               median_growth_pct_24h, breakout_count, breakout_frequency,
               opportunity_score, confidence_score, confidence_label
        FROM niche_metric_snapshots
        WHERE niche_id = ?
        ORDER BY observed_at ASC, id ASC
        """,
        (niche_id,),
    ).fetchall()
    return {
        "niche_id": niche_id,
        "name": str(niche["custom_label"] or niche["auto_label"]),
        "content_type": str(niche["content_type"]),
        "points": [dict(r) for r in rows],
    }


def get_niche_videos(
    conn: sqlite3.Connection,
    niche_id: str,
    *,
    small_creators_only: bool = False,
    breakouts_only: bool = False,
    sort_by: str = "view_count",
    sort_dir: str = "desc",
    limit: int = 50,
    allow_derived_metrics: bool | None = None,
) -> dict[str, Any] | None:
    exists = conn.execute("SELECT 1 FROM niches WHERE id = ?", (niche_id,)).fetchone()
    if exists is None:
        return None
    videos = _load_niche_video_records(
        conn, niche_id, allow_derived_metrics=allow_derived_metrics
    )
    if small_creators_only:
        videos = [v for v in videos if v["is_small_creator"]]
    if breakouts_only:
        videos = [
            v
            for v in videos
            if v["is_small_channel_breakout"] or v["trend_classification"] == "breakout"
        ]
    valid_sorts = {
        "view_count",
        "avg_views_per_hour",
        "recent_velocity_vph",
        "channel_relative_performance",
        "views_to_subscriber_ratio",
        "published_at",
        "similarity_score",
    }
    col = sort_by if sort_by in valid_sorts else "view_count"
    reverse = sort_dir != "asc"
    videos.sort(
        key=lambda v: (
            v.get(col) is None,
            v.get(col) if col == "published_at" else -(v.get(col) or 0) if reverse else (v.get(col) or 0),
        )
    )
    if col == "published_at":
        videos.sort(key=lambda v: str(v.get("published_at") or ""), reverse=reverse)
    return {
        "niche_id": niche_id,
        "total": len(videos),
        "items": videos[:limit],
    }


def get_niche_patterns(conn: sqlite3.Connection, niche_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT n.id, n.auto_label, n.custom_label, n.content_type,
               s.sampled_videos, s.pattern_analysis_json, s.format_distribution_json
        FROM niches n
        JOIN niche_metric_snapshots s ON s.niche_id = n.id
        WHERE n.id = ?
          AND s.id = (SELECT MAX(t.id) FROM niche_metric_snapshots t WHERE t.niche_id = n.id)
        """,
        (niche_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "niche_id": niche_id,
        "name": str(row["custom_label"] or row["auto_label"]),
        "content_type": str(row["content_type"]),
        "sampled_videos": int(row["sampled_videos"]),
        "pattern_analysis": _loads_json(row["pattern_analysis_json"], {}),
        "format_distribution": _loads_json(row["format_distribution_json"], []),
    }


def update_niche_label(
    conn: sqlite3.Connection, niche_id: str, custom_label: str | None
) -> dict[str, Any] | None:
    return rename_niche(conn, niche_id, custom_label)


class NicheAnalysisManager:
    """Non-blocking background runner for V4 niche analysis so dashboard requests stay responsive."""

    def __init__(self, db_path: Path, *, allow_derived_metrics: bool | None = None):
        self.db_path = db_path
        self.allow_derived_metrics = allow_derived_metrics
        self._lock = threading.Lock()
        self._running = False
        self._stage = "Idle"
        self._progress = 0.0
        self._last_error: str | None = None

    def _run_worker(self, *, force_recompute: bool) -> None:
        conn = connect(self.db_path, prune_expired=False)
        try:
            def _cb(stage: str, pct: float) -> None:
                with self._lock:
                    self._stage = stage
                    self._progress = round(float(pct), 2)

            res = run_niche_analysis(
                conn,
                allow_derived_metrics=self.allow_derived_metrics,
                trigger_source="api",
                force_recompute=force_recompute,
                progress_callback=_cb,
            )
            if res.get("status") == "failed":
                with self._lock:
                    self._last_error = str(res.get("message") or "Niche analysis failed.")
            else:
                with self._lock:
                    self._last_error = None
        except Exception as exc:
            with self._lock:
                self._last_error = str(exc)
        finally:
            conn.close()
            with self._lock:
                self._running = False
                self._stage = "Idle"
                self._progress = 1.0

    def trigger(self, *, force_recompute: bool = False, synchronous: bool = False) -> dict[str, Any]:
        with self._lock:
            if self._running:
                return {
                    "accepted": False,
                    "status": "running",
                    "stage": self._stage,
                    "progress": self._progress,
                    "message": "Niche analysis is already running.",
                }
            self._running = True
            self._stage = "Starting niche analysis"
            self._progress = 0.05
            self._last_error = None

        if synchronous:
            self._run_worker(force_recompute=force_recompute)
            return {
                "accepted": True,
                "status": "completed" if not self._last_error else "failed",
                "message": self._last_error or "Niche analysis completed.",
            }

        thread = threading.Thread(
            target=self._run_worker,
            kwargs={"force_recompute": force_recompute},
            daemon=True,
        )
        thread.start()
        return {
            "accepted": True,
            "status": "running",
            "stage": self._stage,
            "progress": self._progress,
            "message": "Niche analysis started in background.",
        }

    def get_status(self, conn: sqlite3.Connection) -> dict[str, Any]:
        with self._lock:
            running = self._running
            stage = self._stage
            progress = self._progress
            last_error = self._last_error

        active_lock = get_active_lock(conn, NICHE_ANALYSIS_LOCK)
        latest = conn.execute(
            "SELECT * FROM niche_analysis_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        last_success = conn.execute(
            "SELECT * FROM niche_analysis_runs WHERE status = 'completed' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        recent = conn.execute(
            "SELECT * FROM niche_analysis_runs ORDER BY id DESC LIMIT 10"
        ).fetchall()

        return {
            "is_running": running or (active_lock is not None),
            "stage": stage if running else ("Running (external)" if active_lock else "Idle"),
            "progress": progress if running else (0.5 if active_lock else 0.0),
            "last_error": last_error,
            "active_lock": active_lock,
            "latest_run": _format_run_row(latest),
            "last_successful_run": _format_run_row(last_success),
            "recent_runs": [_format_run_row(r) for r in recent],
        }
