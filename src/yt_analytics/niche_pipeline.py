"""End-to-end V4 Niche Analysis Pipeline orchestrator.

Keeps semantic analysis cleanly separated from YouTube ingestion so collecting data never
blocks on embeddings or clustering, and supports idempotent re-runs with SQLite locking.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from typing import Any, Callable

from .analytics import load_metrics
from .categorization import classify_and_persist_videos, parse_tags
from .clustering import (
    cluster_content_group,
    content_type_from_duration,
    persist_clusters_with_stable_identities,
)
from .config import (
    NicheAnalysisConfig,
    load_compliance_config,
    load_niche_analysis_config,
)
from .db import acquire_lock, release_lock, utcnow
from .embeddings import (
    EmbeddingProvider,
    ensure_video_embeddings,
    prepare_semantic_text,
)
from .niche_analytics import compute_niche_raw_metrics, score_niches_by_content_type

logger = logging.getLogger(__name__)

NICHE_ANALYSIS_LOCK = "niche_analysis"


def _persist_niche_snapshots(
    conn: sqlite3.Connection,
    scored_niches: list[dict[str, Any]],
    *,
    run_id: int,
    observed_at: str,
) -> int:
    count = 0
    with conn:
        for item in scored_niches:
            conn.execute(
                """
                INSERT INTO niche_metric_snapshots (
                    niche_id, run_id, observed_at, content_type,
                    sampled_videos, unique_creators,
                    median_views, total_views,
                    median_avg_vph, median_interval_vph, median_growth_pct_24h,
                    median_crp, median_views_to_subs,
                    breakout_count, breakout_frequency,
                    recent_uploads_7d, recent_uploads_30d,
                    median_subscribers, creator_concentration_hhi, top_creator_share,
                    short_form_count, long_form_count,
                    small_creator_video_count, small_creator_unique_count,
                    small_creator_breakout_count, small_creator_breakout_rate,
                    small_creator_success_rate,
                    opportunity_score, opportunity_rank_eligible, is_provisional,
                    confidence_score, confidence_label, scoring_version,
                    score_breakdown_json, confidence_breakdown_json,
                    creator_segments_json, pattern_analysis_json, format_distribution_json,
                    data_freshness_hours, metadata_completeness
                ) VALUES (
                    ?, ?, ?, ?,
                    ?, ?,
                    ?, ?,
                    ?, ?, ?,
                    ?, ?,
                    ?, ?,
                    ?, ?,
                    ?, ?, ?,
                    ?, ?,
                    ?, ?,
                    ?, ?,
                    ?,
                    ?, ?, ?,
                    ?, ?, ?,
                    ?, ?,
                    ?, ?, ?,
                    ?, ?
                )
                ON CONFLICT(niche_id, run_id, content_type) DO UPDATE SET
                    observed_at=excluded.observed_at,
                    sampled_videos=excluded.sampled_videos,
                    unique_creators=excluded.unique_creators,
                    opportunity_score=excluded.opportunity_score,
                    confidence_score=excluded.confidence_score
                """,
                (
                    item["niche_id"],
                    run_id,
                    observed_at,
                    item["content_type"],
                    item["sampled_videos"],
                    item["unique_creators"],
                    item["median_views"],
                    item["total_views"],
                    item["median_avg_vph"],
                    item["median_interval_vph"],
                    item["median_growth_pct_24h"],
                    item["median_crp"],
                    item["median_views_to_subs"],
                    item["breakout_count"],
                    item["breakout_frequency"],
                    item["recent_uploads_7d"],
                    item["recent_uploads_30d"],
                    item["median_subscribers"],
                    item["creator_concentration_hhi"],
                    item["top_creator_share"],
                    item["short_form_count"],
                    item["long_form_count"],
                    item["small_creator_video_count"],
                    item["small_creator_unique_count"],
                    item["small_creator_breakout_count"],
                    item["small_creator_breakout_rate"],
                    item["small_creator_success_rate"],
                    item["opportunity_score"],
                    int(bool(item["opportunity_rank_eligible"])),
                    int(bool(item["is_provisional"])),
                    item["confidence_score"],
                    item["confidence_label"],
                    item["scoring_version"],
                    json.dumps(item["score_breakdown"]),
                    json.dumps(item["confidence_breakdown"]),
                    json.dumps(item["creator_segments"]),
                    json.dumps(item["pattern_analysis"]),
                    json.dumps(item["format_distribution"]),
                    item["data_freshness_hours"],
                    item["metadata_completeness"],
                ),
            )
            count += 1
    return count


def run_niche_analysis(
    conn: sqlite3.Connection,
    *,
    config: NicheAnalysisConfig | None = None,
    provider: EmbeddingProvider | None = None,
    allow_derived_metrics: bool | None = None,
    trigger_source: str = "manual",
    force_recompute: bool = False,
    progress_callback: Callable[[str, float], None] | None = None,
) -> dict[str, Any]:
    """Execute the complete V4 niche discovery & market intelligence pipeline.

    Steps:
    1. Acquire SQLite lock to prevent overlapping analysis runs.
    2. Categorize videos (broad category + content format) with content-hash caching.
    3. Compute/load L2-normalized semantic embeddings with SQLite caching.
    4. Cluster long-form and short-form videos separately using HDBSCAN.
    5. Preserve stable niche IDs and manual labels across runs.
    6. Aggregate niche metrics, small creator segments, content patterns, opportunity scores,
       and evidence confidence, persisting a new `niche_metric_snapshots` point.
    """
    cfg = config or load_niche_analysis_config()
    derived_allowed = (
        allow_derived_metrics
        if allow_derived_metrics is not None
        else load_compliance_config().allow_derived_metrics
    )
    if not derived_allowed:
        return {
            "status": "disabled_by_compliance",
            "videos_analyzed": 0,
            "niches_discovered": 0,
            "unclassified_videos": 0,
            "message": (
                "V4 semantic embeddings, clustering, cross-channel aggregation, and niche scoring "
                "are disabled by default for live YouTube data under conservative API policy compliance "
                "(YT_ALLOW_DERIVED_METRICS=false). Use isolated demo mode (`yt dev --demo` / `yt demo --v4`) "
                "for synthetic experimentation, or enable only after documenting explicit YouTube approval."
            ),
            "warnings": [],
        }
    owner = f"{trigger_source}:{int(time.time())}"
    if not acquire_lock(conn, NICHE_ANALYSIS_LOCK, owner, ttl_seconds=1800):
        return {
            "status": "locked",
            "message": "Another niche analysis run is already in progress.",
        }

    started_at = utcnow()
    t0 = time.monotonic()
    warnings: list[str] = []

    def _progress(stage: str, pct: float) -> None:
        if progress_callback:
            try:
                progress_callback(stage, pct)
            except Exception:
                pass

    with conn:
        cur = conn.execute(
            """
            INSERT INTO niche_analysis_runs (
                status, started_at, trigger_source, embedding_model,
                scoring_version, config_json
            ) VALUES ('running', ?, ?, ?, ?, ?)
            """,
            (
                started_at,
                trigger_source,
                provider.model_name if provider else cfg.embedding_model,
                cfg.scoring_version,
                json.dumps(cfg.to_dict()),
            ),
        )
        run_id = int(cur.lastrowid)

    try:
        _progress("Loading tracked videos and metrics", 0.1)
        df = load_metrics(conn, allow_derived_metrics=derived_allowed)
        if df.empty:
            finished_at = utcnow()
            duration = round(time.monotonic() - t0, 3)
            msg = "No tracked videos found. Collect or seed data before running niche analysis."
            with conn:
                conn.execute(
                    """
                    UPDATE niche_analysis_runs SET
                        status='insufficient_data', finished_at=?, duration_seconds=?,
                        videos_analyzed=0, niches_discovered=0, unclassified_videos=0,
                        message=?, warnings_json=?
                    WHERE id=?
                    """,
                    (finished_at, duration, msg, json.dumps(warnings), run_id),
                )
            return {
                "run_id": run_id,
                "status": "insufficient_data",
                "videos_analyzed": 0,
                "niches_discovered": 0,
                "unclassified_videos": 0,
                "message": msg,
                "warnings": warnings,
            }

        # Attach hidden_subscribers from channels table if not already present
        ch_hidden = {
            str(r["id"]): int(r["hidden_subscribers"])
            for r in conn.execute("SELECT id, hidden_subscribers FROM channels").fetchall()
        }
        df["hidden_subscribers"] = df["channel_id"].map(lambda c: ch_hidden.get(str(c), 0))

        # Step 1: Automatic categorization
        _progress("Categorizing videos (broad category & content format)", 0.25)
        cat_stats = classify_and_persist_videos(conn, force_recompute=force_recompute)
        cls_map = {
            str(r["video_id"]): (str(r["broad_category"]), str(r["content_format"]))
            for r in conn.execute(
                "SELECT video_id, broad_category, content_format FROM video_classifications"
            ).fetchall()
        }
        df["broad_category"] = df["id"].map(lambda vid: cls_map.get(str(vid), ("unclassified", "unclassified"))[0])
        df["content_format"] = df["id"].map(lambda vid: cls_map.get(str(vid), ("unclassified", "unclassified"))[1])

        # Step 2: Semantic embeddings (cached)
        _progress("Generating and caching semantic embeddings", 0.45)
        emb_result = ensure_video_embeddings(
            conn,
            video_ids=df["id"].astype(str).tolist(),
            model_name=cfg.embedding_model,
            provider=provider,
            force_recompute=force_recompute,
        )
        if emb_result.warning:
            warnings.append(emb_result.warning)

        # Build lookup maps for clustering
        vec_by_id = {
            vid: emb_result.vectors[i] for i, vid in enumerate(emb_result.video_ids)
        }
        titles_by_id = {str(r["id"]): str(r["title"] or "") for _, r in df.iterrows()}
        broad_cat_by_id = {str(r["id"]): str(r["broad_category"]) for _, r in df.iterrows()}
        tags_rows = {
            str(r["id"]): parse_tags(r["tags_json"])
            for r in conn.execute("SELECT id, tags_json FROM videos").fetchall()
        }
        texts_by_id = {
            str(r["id"]): prepare_semantic_text(
                str(r["title"] or ""),
                str(r["description"] or ""),
                tags_rows.get(str(r["id"]), []),
            )
            for _, r in df.iterrows()
        }

        # Step 3: Cluster long-form and short-form separately
        _progress("Clustering videos into semantic niches (HDBSCAN)", 0.65)
        df["content_type"] = df["duration_seconds"].apply(content_type_from_duration)
        all_clusters = []
        unclassified_by_type: dict[str, list[str]] = {"long_form": [], "short_form": []}
        algos_used: set[str] = set()

        for ctype in ("long_form", "short_form"):
            sub_df = df[df["content_type"] == ctype]
            sub_vids = [str(v) for v in sub_df["id"].tolist() if str(v) in vec_by_id]
            missing_emb_vids = [str(v) for v in sub_df["id"].tolist() if str(v) not in vec_by_id]
            unclassified_by_type[ctype].extend(missing_emb_vids)

            if not sub_vids:
                continue
            import numpy as np

            sub_vecs = np.vstack([vec_by_id[v] for v in sub_vids]).astype(np.float32)
            clusters, unclass_ids, algo = cluster_content_group(
                video_ids=sub_vids,
                vectors=sub_vecs,
                titles_by_id=titles_by_id,
                texts_by_id=texts_by_id,
                broad_cat_by_id=broad_cat_by_id,
                content_type=ctype,
                config=cfg,
            )
            all_clusters.extend(clusters)
            unclassified_by_type[ctype].extend(unclass_ids)
            algos_used.add(algo)

        # Step 4: Persist niches & assignments with stable IDs
        _progress("Persisting niches with stable identities", 0.78)
        active_labels = persist_clusters_with_stable_identities(
            conn,
            clusters=all_clusters,
            unclassified_by_type=unclassified_by_type,
            embedding_model=emb_result.model_name,
            run_id=run_id,
            config=cfg,
        )

        # Step 5: Compute niche-level analytics, content patterns, and opportunity scores
        _progress("Scoring niches and computing pattern intelligence", 0.9)
        assign_rows = conn.execute(
            "SELECT video_id, niche_id, content_type FROM video_niche_assignments WHERE niche_id IS NOT NULL"
        ).fetchall()
        vids_by_niche: dict[tuple[str, str], list[str]] = {}
        for r in assign_rows:
            vids_by_niche.setdefault((str(r["niche_id"]), str(r["content_type"])), []).append(
                str(r["video_id"])
            )

        raw_metrics: list[dict[str, Any]] = []
        for (niche_id, ctype), vids in vids_by_niche.items():
            sub_df = df[df["id"].isin(vids)]
            if sub_df.empty:
                continue
            raw_metrics.append(
                compute_niche_raw_metrics(
                    sub_df,
                    niche_id=niche_id,
                    content_type=ctype,
                    config=cfg,
                    allow_derived_metrics=derived_allowed,
                )
            )

        scored = score_niches_by_content_type(
            raw_metrics,
            config=cfg,
            allow_derived_metrics=derived_allowed,
        )

        observed_at = utcnow()
        snapshots_saved = _persist_niche_snapshots(
            conn, scored, run_id=run_id, observed_at=observed_at
        )

        total_unclassified = sum(len(v) for v in unclassified_by_type.values())
        finished_at = utcnow()
        duration = round(time.monotonic() - t0, 3)
        status = "completed" if len(active_labels) > 0 else "insufficient_data"
        if status == "insufficient_data":
            msg = (
                f"Analyzed {len(df)} videos, but no semantic clusters met minimum support "
                f"(min_cluster_size={cfg.min_cluster_size}). Collect more videos to discover niches."
            )
        else:
            msg = (
                f"Discovered {len(active_labels)} niches across {len(df)} videos "
                f"({total_unclassified} unclassified, {emb_result.computed_count} new / "
                f"{emb_result.cached_count} cached embeddings)."
            )

        with conn:
            conn.execute(
                """
                UPDATE niche_analysis_runs SET
                    status=?, finished_at=?, duration_seconds=?,
                    embedding_model=?, embedding_backend=?, clustering_algorithm=?,
                    videos_analyzed=?, embeddings_computed=?, embeddings_cached=?,
                    niches_discovered=?, unclassified_videos=?,
                    message=?, warnings_json=?
                WHERE id=?
                """,
                (
                    status,
                    finished_at,
                    duration,
                    emb_result.model_name,
                    emb_result.backend,
                    ",".join(sorted(algos_used)) or "hdbscan_cosine",
                    int(len(df)),
                    emb_result.computed_count,
                    emb_result.cached_count,
                    len(active_labels),
                    total_unclassified,
                    msg,
                    json.dumps(warnings),
                    run_id,
                ),
            )

        _progress("Completed", 1.0)
        return {
            "run_id": run_id,
            "status": status,
            "started_at": started_at,
            "finished_at": finished_at,
            "duration_seconds": duration,
            "embedding_model": emb_result.model_name,
            "embedding_backend": emb_result.backend,
            "clustering_algorithm": ",".join(sorted(algos_used)) or "hdbscan_cosine",
            "scoring_version": cfg.scoring_version,
            "videos_analyzed": int(len(df)),
            "categorization": cat_stats,
            "embeddings_computed": emb_result.computed_count,
            "embeddings_cached": emb_result.cached_count,
            "niches_discovered": len(active_labels),
            "snapshots_saved": snapshots_saved,
            "unclassified_videos": total_unclassified,
            "message": msg,
            "warnings": warnings,
        }
    except Exception as exc:
        finished_at = utcnow()
        duration = round(time.monotonic() - t0, 3)
        logger.exception("Niche analysis run %s failed", run_id)
        with conn:
            conn.execute(
                """
                UPDATE niche_analysis_runs SET
                    status='failed', finished_at=?, duration_seconds=?,
                    message=?, warnings_json=?
                WHERE id=?
                """,
                (finished_at, duration, str(exc), json.dumps(warnings), run_id),
            )
        return {
            "run_id": run_id,
            "status": "failed",
            "duration_seconds": duration,
            "message": str(exc),
            "warnings": warnings,
        }
    finally:
        release_lock(conn, NICHE_ANALYSIS_LOCK, owner=owner)
