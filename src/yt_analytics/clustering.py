"""Semantic niche clustering, descriptive label generation, and stable niche identity matching.

- Clusters strictly by semantic embeddings (never by views, likes, or engagement).
- Separates Shorts (`<=180s` -> `short_form`) and long-form (`>180s` -> `long_form`) by default.
- Uses HDBSCAN (no predetermined number of niches) so noise/unrelated videos remain unclassified.
- Preserves stable niche IDs and custom manual labels across repeated runs via centroid cosine matching.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from typing import Any

import numpy as np
from sklearn.cluster import HDBSCAN
from sklearn.feature_extraction.text import TfidfVectorizer

from .config import NicheAnalysisConfig, load_niche_analysis_config
from .db import utcnow
from .embeddings import blob_to_vector, normalize_vectors, vector_to_blob

_STOPWORDS = {
    "the",
    "and",
    "for",
    "that",
    "this",
    "with",
    "from",
    "your",
    "into",
    "about",
    "what",
    "when",
    "where",
    "which",
    "while",
    "their",
    "there",
    "these",
    "those",
    "have",
    "will",
    "just",
    "more",
    "most",
    "some",
    "very",
    "really",
    "every",
    "ever",
    "video",
    "youtube",
    "synthetic",
    "episode",
    "part",
    "full",
    "new",
    "2024",
    "2025",
    "2026",
}

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_SYNTHETIC_PREFIX_RE = re.compile(r"^\s*SYNTHETIC\s+", re.IGNORECASE)


def _slugify(text: str) -> str:
    slug = _SLUG_RE.sub("-", text.lower()).strip("-")
    return slug[:60] or "niche"


def content_type_from_duration(duration_seconds: int | float | None) -> str:
    if duration_seconds is None or duration_seconds != duration_seconds:
        return "long_form"
    return "short_form" if float(duration_seconds) <= 180.0 else "long_form"


@dataclass
class DiscoveredCluster:
    content_type: str
    video_ids: list[str]
    probabilities: list[float]
    similarities: list[float]
    centroid: np.ndarray
    auto_label: str
    keywords: list[str]
    representative_titles: list[str]
    broad_category: str
    description: str


def _extract_cluster_keywords(
    cluster_texts: list[str],
    all_texts: list[str],
    top_k: int = 6,
) -> list[str]:
    """Extract distinctive keywords/bigrams for a cluster using TF-IDF contrast against corpus."""
    cleaned_cluster = [_SYNTHETIC_PREFIX_RE.sub("", t or "") for t in cluster_texts]
    cleaned_all = [_SYNTHETIC_PREFIX_RE.sub("", t or "") for t in all_texts]
    if not any(t.strip() for t in cleaned_cluster):
        return []

    try:
        vec = TfidfVectorizer(
            ngram_range=(1, 2),
            stop_words="english",
            min_df=1,
            max_features=500,
            token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z0-9-]{2,}\b",
        )
        corpus_mat = vec.fit_transform(cleaned_all)
        cluster_mat = vec.transform(cleaned_cluster)
        terms = vec.get_feature_names_out()
        cluster_mean = np.asarray(cluster_mat.mean(axis=0)).ravel()
        corpus_mean = np.asarray(corpus_mat.mean(axis=0)).ravel()
        # Contrastive score: high in cluster, distinctive vs overall corpus
        contrast = cluster_mean * 1.4 - corpus_mean * 0.4
        order = np.argsort(-contrast)
        keywords: list[str] = []
        seen_tokens: set[str] = set()
        for idx in order:
            if contrast[idx] <= 0:
                break
            term = str(terms[idx]).strip()
            parts = term.split()
            if any(p in _STOPWORDS for p in parts):
                continue
            # Avoid redundant single words already covered by a selected bigram
            if len(parts) == 1 and term in seen_tokens:
                continue
            keywords.append(term)
            seen_tokens.update(parts)
            if len(keywords) >= top_k:
                break
        return keywords
    except ValueError:
        return []


def _build_niche_label(keywords: list[str], broad_category: str) -> str:
    if not keywords:
        return f"{broad_category} Cluster" if broad_category != "unclassified" else "Emerging Topic"
    # Prefer top 1-2 distinctive phrases, title-cased cleanly
    selected: list[str] = []
    used_words: set[str] = set()
    for kw in keywords:
        words = kw.split()
        if any(w in used_words for w in words):
            continue
        selected.append(kw)
        used_words.update(words)
        if len(selected) >= 2 or len(used_words) >= 3:
            break
    label = " & ".join(w.title() for w in selected) if len(selected) == 2 else selected[0].title()
    # Fix common acronyms
    for acr in ("Ai", "Llm", "Diy", "Nasa", "Gpu", "Cpu", "Smp", "Etf", "Vfx", "F1", "Ww2"):
        label = re.sub(rf"\b{acr}\b", acr.upper(), label)
    return label[:80]


def cluster_content_group(
    *,
    video_ids: list[str],
    vectors: np.ndarray,
    titles_by_id: dict[str, str],
    texts_by_id: dict[str, str],
    broad_cat_by_id: dict[str, str],
    content_type: str,
    config: NicheAnalysisConfig,
) -> tuple[list[DiscoveredCluster], list[str], str]:
    """Run semantic HDBSCAN clustering on one content_type group (long_form or short_form).

    Returns (clusters, unclassified_video_ids, algorithm_label).
    """
    n = len(video_ids)
    min_cluster = max(2, config.min_cluster_size)
    if n < min_cluster:
        return [], list(video_ids), "hdbscan_insufficient_samples"

    norm_vecs = normalize_vectors(vectors)
    min_samples = min(max(1, config.min_samples), min_cluster)

    # Cosine distance matrix for HDBSCAN (bounded in [0, 2], deterministic)
    sim_matrix = np.clip(norm_vecs @ norm_vecs.T, -1.0, 1.0)
    dist_matrix = np.maximum(0.0, 1.0 - sim_matrix).astype(np.float64)
    np.fill_diagonal(dist_matrix, 0.0)

    clusterer = HDBSCAN(
        min_cluster_size=min_cluster,
        min_samples=min_samples,
        metric="precomputed",
        cluster_selection_epsilon=config.cluster_selection_epsilon,
        cluster_selection_method="eom",
        allow_single_cluster=False,
        copy=True,
    )
    labels = clusterer.fit_predict(dist_matrix)
    probs = getattr(clusterer, "probabilities_", np.ones(n, dtype=np.float64))

    # Group indices by cluster label (-1 is noise / unclassified)
    grouped: dict[int, list[int]] = {}
    unclassified_ids: list[str] = []
    for idx, lbl in enumerate(labels):
        if int(lbl) < 0:
            unclassified_ids.append(video_ids[idx])
        else:
            grouped.setdefault(int(lbl), []).append(idx)

    # Filter out any cluster with weak internal semantic cohesion (prevents junk catch-all clusters)
    all_texts = [texts_by_id.get(vid, titles_by_id.get(vid, "")) for vid in video_ids]
    clusters: list[DiscoveredCluster] = []
    for _lbl, idxs in sorted(grouped.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(idxs) < min_cluster:
            unclassified_ids.extend(video_ids[i] for i in idxs)
            continue
        sub_vecs = norm_vecs[idxs]
        centroid = normalize_vectors(sub_vecs.mean(axis=0, keepdims=True))[0]
        sims = np.clip(sub_vecs @ centroid, -1.0, 1.0)
        mean_sim = float(sims.mean())
        if mean_sim < 0.28:
            # Cohesion too weak — leave explicitly unclassified
            unclassified_ids.extend(video_ids[i] for i in idxs)
            continue

        c_vids = [video_ids[i] for i in idxs]
        c_probs = [round(float(probs[i]), 4) for i in idxs]
        c_sims = [round(float(sims[j]), 4) for j in range(len(idxs))]

        # Order representative titles by highest centroid similarity
        rep_order = np.argsort(-sims)[:5]
        rep_titles = [
            _SYNTHETIC_PREFIX_RE.sub("", titles_by_id.get(c_vids[j], "")).strip()
            for j in rep_order
            if titles_by_id.get(c_vids[j], "").strip()
        ]

        # Dominant broad category (ignoring 'unclassified' unless all are unclassified)
        cats = [broad_cat_by_id.get(vid, "unclassified") for vid in c_vids]
        known_cats = [c for c in cats if c != "unclassified"]
        broad_cat = Counter(known_cats).most_common(1)[0][0] if known_cats else "unclassified"

        c_texts = [texts_by_id.get(vid, titles_by_id.get(vid, "")) for vid in c_vids]
        keywords = _extract_cluster_keywords(c_texts, all_texts, top_k=6)
        auto_label = _build_niche_label(keywords, broad_cat)

        kw_str = ", ".join(keywords[:4]) if keywords else "related topics"
        fmt_label = "short-form" if content_type == "short_form" else "long-form"
        description = (
            f"Semantic {fmt_label} niche centered on {kw_str} "
            f"({len(c_vids)} sampled videos, avg similarity {mean_sim:.2f})."
        )

        clusters.append(
            DiscoveredCluster(
                content_type=content_type,
                video_ids=c_vids,
                probabilities=c_probs,
                similarities=c_sims,
                centroid=centroid,
                auto_label=auto_label,
                keywords=keywords,
                representative_titles=rep_titles,
                broad_category=broad_cat,
                description=description,
            )
        )

    return clusters, unclassified_ids, "hdbscan_cosine"


def _stable_niche_id(content_type: str, slug: str, seed_video_ids: list[str]) -> str:
    seed = "|".join(sorted(seed_video_ids)[:5])
    digest = hashlib.sha256(f"{content_type}:{slug}:{seed}".encode("utf-8")).hexdigest()[:10]
    return f"niche_{digest}"


def persist_clusters_with_stable_identities(
    conn: sqlite3.Connection,
    *,
    clusters: list[DiscoveredCluster],
    unclassified_by_type: dict[str, list[str]],
    embedding_model: str,
    run_id: int,
    config: NicheAnalysisConfig | None = None,
) -> dict[str, str]:
    """Match discovered clusters to existing niches (preserving IDs & custom_labels) and persist.

    Matching strategy:
    1. Centroid cosine similarity >= config.centroid_match_threshold (same content_type & model).
    2. Fallback: video membership Jaccard overlap >= 0.45 (handles model switches gracefully).
    Returns mapping {niche_id: display_label}.
    """
    cfg = config or load_niche_analysis_config()
    now_iso = utcnow()

    existing_niches = conn.execute(
        """
        SELECT id, slug, auto_label, custom_label, content_type, centroid_blob, centroid_model
        FROM niches
        """
    ).fetchall()

    existing_members: dict[str, set[str]] = {}
    for row in conn.execute(
        "SELECT niche_id, video_id FROM video_niche_assignments WHERE niche_id IS NOT NULL"
    ).fetchall():
        existing_members.setdefault(str(row["niche_id"]), set()).add(str(row["video_id"]))

    matched_existing_ids: set[str] = set()
    active_niche_labels: dict[str, str] = {}

    with conn:
        # Mark all existing niches inactive initially; matched/new ones are activated below.
        conn.execute("UPDATE niches SET is_active = 0")

        for cluster in clusters:
            best_niche_id: str | None = None
            best_score = -1.0
            c_set = set(cluster.video_ids)

            for ex in existing_niches:
                ex_id = str(ex["id"])
                if ex_id in matched_existing_ids:
                    continue
                if ex["content_type"] != cluster.content_type:
                    continue

                score = -1.0
                if (
                    ex["centroid_blob"]
                    and ex["centroid_model"] == embedding_model
                ):
                    ex_vec = blob_to_vector(ex["centroid_blob"])
                    if ex_vec.shape == cluster.centroid.shape:
                        sim = float(np.dot(ex_vec, cluster.centroid))
                        if sim >= cfg.centroid_match_threshold:
                            score = sim

                # Secondary check: membership Jaccard overlap
                ex_vids = existing_members.get(ex_id, set())
                if ex_vids and c_set:
                    jaccard = len(ex_vids & c_set) / len(ex_vids | c_set)
                    if jaccard >= 0.45 and jaccard > score:
                        score = jaccard

                if score > best_score:
                    best_score = score
                    best_niche_id = ex_id

            slug = _slugify(cluster.auto_label)
            if best_niche_id is not None:
                niche_id = best_niche_id
                matched_existing_ids.add(niche_id)
                ex_row = next(r for r in existing_niches if str(r["id"]) == niche_id)
                display_label = ex_row["custom_label"] or cluster.auto_label
                conn.execute(
                    """
                    UPDATE niches SET
                        slug = ?,
                        auto_label = ?,
                        description = ?,
                        broad_category = ?,
                        keywords_json = ?,
                        representative_titles_json = ?,
                        centroid_blob = ?,
                        centroid_model = ?,
                        is_active = 1,
                        last_seen_at = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        slug,
                        cluster.auto_label,
                        cluster.description,
                        cluster.broad_category,
                        json.dumps(cluster.keywords),
                        json.dumps(cluster.representative_titles),
                        vector_to_blob(cluster.centroid),
                        embedding_model,
                        now_iso,
                        now_iso,
                        niche_id,
                    ),
                )
            else:
                niche_id = _stable_niche_id(cluster.content_type, slug, cluster.video_ids)
                # Guard against rare hash collision
                while conn.execute("SELECT 1 FROM niches WHERE id = ?", (niche_id,)).fetchone():
                    niche_id = f"{niche_id}_{len(active_niche_labels) + 1}"
                display_label = cluster.auto_label
                conn.execute(
                    """
                    INSERT INTO niches (
                        id, slug, auto_label, custom_label, description, broad_category,
                        content_type, keywords_json, representative_titles_json,
                        centroid_blob, centroid_model, is_active,
                        first_discovered_at, last_seen_at, updated_at
                    ) VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                    """,
                    (
                        niche_id,
                        slug,
                        cluster.auto_label,
                        cluster.description,
                        cluster.broad_category,
                        cluster.content_type,
                        json.dumps(cluster.keywords),
                        json.dumps(cluster.representative_titles),
                        vector_to_blob(cluster.centroid),
                        embedding_model,
                        now_iso,
                        now_iso,
                        now_iso,
                    ),
                )

            active_niche_labels[niche_id] = display_label

            for vid, sim, prob in zip(
                cluster.video_ids, cluster.similarities, cluster.probabilities
            ):
                conn.execute(
                    """
                    INSERT INTO video_niche_assignments (
                        video_id, niche_id, content_type, assignment_status,
                        similarity_score, cluster_probability, run_id, assigned_at
                    ) VALUES (?, ?, ?, 'assigned', ?, ?, ?, ?)
                    ON CONFLICT(video_id) DO UPDATE SET
                        niche_id=excluded.niche_id,
                        content_type=excluded.content_type,
                        assignment_status='assigned',
                        similarity_score=excluded.similarity_score,
                        cluster_probability=excluded.cluster_probability,
                        run_id=excluded.run_id,
                        assigned_at=excluded.assigned_at
                    """,
                    (vid, niche_id, cluster.content_type, sim, prob, run_id, now_iso),
                )

        # Persist unclassified assignments explicitly
        for ctype, vids in unclassified_by_type.items():
            for vid in vids:
                conn.execute(
                    """
                    INSERT INTO video_niche_assignments (
                        video_id, niche_id, content_type, assignment_status,
                        similarity_score, cluster_probability, run_id, assigned_at
                    ) VALUES (?, NULL, ?, 'unclassified', NULL, NULL, ?, ?)
                    ON CONFLICT(video_id) DO UPDATE SET
                        niche_id=NULL,
                        content_type=excluded.content_type,
                        assignment_status='unclassified',
                        similarity_score=NULL,
                        cluster_probability=NULL,
                        run_id=excluded.run_id,
                        assigned_at=excluded.assigned_at
                    """,
                    (vid, ctype, run_id, now_iso),
                )

    return active_niche_labels


def rename_niche(conn: sqlite3.Connection, niche_id: str, custom_label: str | None) -> dict[str, Any] | None:
    """Manually rename a niche (or clear custom_label when empty/None to restore auto_label)."""
    row = conn.execute(
        "SELECT id, auto_label, custom_label FROM niches WHERE id = ?", (niche_id,)
    ).fetchone()
    if row is None:
        return None
    cleaned = custom_label.strip() if custom_label else None
    if cleaned == "":
        cleaned = None
    now_iso = utcnow()
    with conn:
        conn.execute(
            "UPDATE niches SET custom_label = ?, updated_at = ? WHERE id = ?",
            (cleaned, now_iso, niche_id),
        )
    return {
        "id": niche_id,
        "auto_label": row["auto_label"],
        "custom_label": cleaned,
        "display_label": cleaned or row["auto_label"],
        "updated_at": now_iso,
    }
