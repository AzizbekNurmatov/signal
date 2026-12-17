"""Lightweight local semantic embedding pipeline with SQLite caching for Signal V4.

- Uses a locally executable sentence-transformer model (`all-MiniLM-L6-v2` by default) when
  `sentence-transformers` is installed and the model is loadable.
- Gracefully falls back to a deterministic local hashed n-gram + TF-IDF embedding backend
  (`local-tfidf-hash-v1`) when `sentence-transformers` or the local model is unavailable.
- Normalizes all embeddings (L2 unit vectors) before persistence and similarity analysis.
- Caches embeddings by `(video_id, model_name)` with `(content_hash, model_version)` invalidation.
"""

from __future__ import annotations

import hashlib
import logging
import re
import sqlite3
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer

from .categorization import parse_tags
from .config import DEFAULT_EMBEDDING_MODEL
from .db import utcnow

logger = logging.getLogger(__name__)

_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_SPACE_RE = re.compile(r"\s+")
_BOILERPLATE_RE = re.compile(
    r"(subscribe|like and subscribe|follow me on|patreon|merch|sponsor|business inquiries).*",
    re.IGNORECASE,
)

# Synthetic demo prefix stripped from semantic text so demo clustering reflects real topic text.
_SYNTHETIC_PREFIX_RE = re.compile(r"^\s*SYNTHETIC\s+", re.IGNORECASE)


class EmbeddingProvider(Protocol):
    model_name: str
    model_version: str
    backend: str

    def encode(self, texts: list[str]) -> np.ndarray:
        """Encode a list of texts into L2-normalized float32 vectors of shape (N, D)."""
        ...


def normalize_vectors(vectors: np.ndarray) -> np.ndarray:
    """L2-normalize rows to unit length (float32). Zero vectors remain zero."""
    arr = np.asarray(vectors, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    if arr.size == 0:
        return arr
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    safe_norms = np.where(norms > 1e-12, norms, 1.0)
    return (arr / safe_norms).astype(np.float32)


def prepare_semantic_text(
    title: str | None,
    description: str | None = None,
    tags: list[str] | None = None,
) -> str:
    """Build normalized semantic text from title, cleaned description excerpt, and relevant tags."""
    clean_title = _SYNTHETIC_PREFIX_RE.sub("", (title or "").strip())
    clean_title = _SPACE_RE.sub(" ", clean_title).strip()

    desc_raw = (description or "").strip()
    desc_lines: list[str] = []
    for line in desc_raw.splitlines():
        line = _URL_RE.sub(" ", line)
        line = _BOILERPLATE_RE.sub(" ", line)
        line = _SPACE_RE.sub(" ", line).strip()
        if line:
            desc_lines.append(line)
        if sum(len(x) for x in desc_lines) >= 320:
            break
    clean_desc = " ".join(desc_lines)[:320].strip()

    clean_tags = [
        _SPACE_RE.sub(" ", t.strip())
        for t in (tags or [])[:15]
        if t and len(t.strip()) >= 2
    ]

    parts: list[str] = []
    if clean_title:
        # Repeat title lightly so topic weight stays anchored on title semantics
        parts.append(clean_title)
    if clean_tags:
        parts.append("Topics: " + ", ".join(clean_tags))
    if clean_desc:
        parts.append(clean_desc)
    return " | ".join(parts).strip()


def compute_content_hash(semantic_text: str, model_version: str) -> str:
    """Deterministic SHA-256 content hash incorporating semantic text and model version."""
    payload = f"{model_version}||{semantic_text.lower()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


class LocalHashedTfidfProvider:
    """Deterministic, zero-download local embedding fallback using hashed word+char n-grams.

    Produces fixed-dimension (256-dim) L2-normalized float32 embeddings so single-video
    caching and incremental updates remain strictly consistent across runs.
    """

    def __init__(self, *, n_features: int = 256, model_name: str = "local-tfidf-hash-v1"):
        self.model_name = model_name
        self.model_version = f"{model_name}:d{n_features}"
        self.backend = "tfidf_hash_fallback"
        self._word_vec = HashingVectorizer(
            n_features=n_features,
            ngram_range=(1, 2),
            stop_words="english",
            alternate_sign=True,
            norm=None,
            lowercase=True,
        )
        self._char_vec = HashingVectorizer(
            n_features=n_features,
            analyzer="char_wb",
            ngram_range=(3, 5),
            alternate_sign=True,
            norm=None,
            lowercase=True,
        )

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 256), dtype=np.float32)
        word_mat = self._word_vec.transform(texts).toarray().astype(np.float32)
        char_mat = self._char_vec.transform(texts).toarray().astype(np.float32)
        # Weight lexical word n-grams higher than character n-grams for clean semantic separation
        combined = 0.78 * normalize_vectors(word_mat) + 0.22 * normalize_vectors(char_mat)
        return normalize_vectors(combined)


class SentenceTransformerProvider:
    """Locally executable sentence-transformers provider (e.g., all-MiniLM-L6-v2)."""

    def __init__(self, model_name: str = DEFAULT_EMBEDDING_MODEL):
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self.model_version = f"st:{model_name}:v1"
        self.backend = "sentence_transformers"
        self._model = SentenceTransformer(model_name)

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 384), dtype=np.float32)
        vecs = self._model.encode(
            texts,
            batch_size=32,
            show_progress_bar=False,
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        return normalize_vectors(vecs)


_PROVIDER_CACHE: dict[str, tuple[EmbeddingProvider, str | None]] = {}


def resolve_embedding_provider(
    model_name: str = DEFAULT_EMBEDDING_MODEL,
    *,
    allow_fallback: bool = True,
) -> tuple[EmbeddingProvider, str | None]:
    """Load the configured sentence-transformer model, or gracefully fall back if unavailable.

    Returns (provider, warning_message_or_None).
    """
    if model_name in _PROVIDER_CACHE:
        return _PROVIDER_CACHE[model_name]

    if model_name.startswith("local-tfidf"):
        provider = LocalHashedTfidfProvider(model_name=model_name)
        _PROVIDER_CACHE[model_name] = (provider, None)
        return provider, None

    try:
        provider = SentenceTransformerProvider(model_name=model_name)
        _PROVIDER_CACHE[model_name] = (provider, None)
        return provider, None
    except Exception as exc:
        if not allow_fallback:
            raise
        warning = (
            f"SentenceTransformer model '{model_name}' unavailable ({exc.__class__.__name__}: {exc}). "
            "Falling back to deterministic local TF-IDF hash embeddings (`local-tfidf-hash-v1`). "
            'Install optional semantic extras with `pip install -e ".[semantic]"` for transformer embeddings.'
        )
        logger.warning(warning)
        fallback = LocalHashedTfidfProvider()
        _PROVIDER_CACHE[model_name] = (fallback, warning)
        return fallback, warning


@dataclass
class EmbeddingBatchResult:
    video_ids: list[str]
    vectors: np.ndarray
    model_name: str
    model_version: str
    backend: str
    computed_count: int
    cached_count: int
    skipped_empty: int
    warning: str | None = None


def vector_to_blob(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def blob_to_vector(blob: bytes, dimensions: int | None = None) -> np.ndarray:
    arr = np.frombuffer(blob, dtype=np.float32).copy()
    if dimensions is not None and arr.size != dimensions:
        raise ValueError(f"Expected {dimensions} dimensions, got {arr.size}")
    return arr


def ensure_video_embeddings(
    conn: sqlite3.Connection,
    *,
    video_ids: list[str] | None = None,
    model_name: str = DEFAULT_EMBEDDING_MODEL,
    provider: EmbeddingProvider | None = None,
    force_recompute: bool = False,
) -> EmbeddingBatchResult:
    """Compute and persist normalized embeddings for videos, reusing valid cached rows."""
    warning: str | None = None
    if provider is None:
        provider, warning = resolve_embedding_provider(model_name=model_name)

    effective_model = provider.model_name
    effective_version = provider.model_version

    if video_ids is not None:
        if not video_ids:
            return EmbeddingBatchResult(
                video_ids=[],
                vectors=np.zeros((0, 0), dtype=np.float32),
                model_name=effective_model,
                model_version=effective_version,
                backend=provider.backend,
                computed_count=0,
                cached_count=0,
                skipped_empty=0,
                warning=warning,
            )
        placeholders = ",".join("?" for _ in video_ids)
        rows = conn.execute(
            f"SELECT id, title, description, tags_json FROM videos WHERE id IN ({placeholders}) ORDER BY id",
            video_ids,
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, title, description, tags_json FROM videos ORDER BY id"
        ).fetchall()

    cached_rows = {
        r["video_id"]: r
        for r in conn.execute(
            """
            SELECT video_id, model_version, content_hash, dimensions, embedding_blob
            FROM video_embeddings
            WHERE model_name = ?
            """,
            (effective_model,),
        ).fetchall()
    }

    to_compute_ids: list[str] = []
    to_compute_texts: list[str] = []
    to_compute_hashes: list[str] = []
    vectors_by_id: dict[str, np.ndarray] = {}
    cached_count = 0
    skipped_empty = 0

    for row in rows:
        vid = str(row["id"])
        tags = parse_tags(row["tags_json"])
        text = prepare_semantic_text(row["title"], row["description"], tags)
        if not text:
            skipped_empty += 1
            continue
        c_hash = compute_content_hash(text, effective_version)
        existing = cached_rows.get(vid)
        if (
            not force_recompute
            and existing is not None
            and existing["content_hash"] == c_hash
            and existing["model_version"] == effective_version
            and existing["embedding_blob"]
        ):
            vec = blob_to_vector(existing["embedding_blob"], existing["dimensions"])
            vectors_by_id[vid] = vec
            cached_count += 1
        else:
            to_compute_ids.append(vid)
            to_compute_texts.append(text)
            to_compute_hashes.append(c_hash)

    computed_count = 0
    if to_compute_texts:
        encoded = normalize_vectors(provider.encode(to_compute_texts))
        now_iso = utcnow()
        dims = int(encoded.shape[1]) if encoded.ndim == 2 and encoded.size > 0 else 0
        with conn:
            for vid, vec, c_hash in zip(to_compute_ids, encoded, to_compute_hashes):
                vectors_by_id[vid] = vec
                conn.execute(
                    """
                    INSERT INTO video_embeddings (
                        video_id, model_name, model_version, content_hash,
                        dimensions, embedding_blob, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(video_id, model_name) DO UPDATE SET
                        model_version=excluded.model_version,
                        content_hash=excluded.content_hash,
                        dimensions=excluded.dimensions,
                        embedding_blob=excluded.embedding_blob,
                        created_at=excluded.created_at
                    """,
                    (
                        vid,
                        effective_model,
                        effective_version,
                        c_hash,
                        dims,
                        vector_to_blob(vec),
                        now_iso,
                    ),
                )
                computed_count += 1

    ordered_ids = [str(r["id"]) for r in rows if str(r["id"]) in vectors_by_id]
    if ordered_ids:
        matrix = np.vstack([vectors_by_id[vid] for vid in ordered_ids]).astype(np.float32)
    else:
        matrix = np.zeros((0, 0), dtype=np.float32)

    return EmbeddingBatchResult(
        video_ids=ordered_ids,
        vectors=matrix,
        model_name=effective_model,
        model_version=effective_version,
        backend=provider.backend,
        computed_count=computed_count,
        cached_count=cached_count,
        skipped_empty=skipped_empty,
        warning=warning,
    )
