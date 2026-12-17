"""Automatic V4 content categorization: broad category & content format (separate from niche).

Uses available video metadata (title, description, tags, YouTube category ID, channel title)
without modifying original YouTube metadata. Unknown or ambiguous items remain explicitly
'unclassified' rather than being assigned misleading labels.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass

from .db import utcnow

CLASSIFIER_VERSION = "v4.0"

# Mapping from YouTube numeric categoryId to Signal V4 broad categories.
YOUTUBE_CATEGORY_TO_BROAD: dict[str, str] = {
    "1": "Film & Animation",
    "2": "Autos & Vehicles",
    "10": "Music",
    "15": "Pets & Animals",
    "17": "Sports",
    "19": "Travel & Outdoors",
    "20": "Gaming",
    "22": "Lifestyle",
    "23": "Entertainment",
    "24": "Entertainment",
    "25": "News & Politics",
    "26": "DIY & Maker",
    "27": "Education",
    "28": "Science & Technology",  # refined below into Science vs Technology when lexical cues exist
}

# Lexical cues for broad categories (weighted: title/tags > description/channel).
BROAD_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Science": (
        "space",
        "universe",
        "galaxy",
        "black hole",
        "planet",
        "nasa",
        "astronomy",
        "physics",
        "quantum",
        "biology",
        "chemistry",
        "evolution",
        "cosmos",
        "orbital",
        "fusion",
        "neuroscience",
        "science",
        "exoplanet",
        "astrophysics",
        "ocean",
        "deep sea",
        "geology",
    ),
    "Technology": (
        "ai",
        "llm",
        "machine learning",
        "python",
        "javascript",
        "coding",
        "programming",
        "software",
        "hardware",
        "robot",
        "robotics",
        "microcontroller",
        "arduino",
        "gpu",
        "cpu",
        "linux",
        "cybersecurity",
        "cloud",
        "startup",
        "tech",
        "smartphone",
        "neural network",
        "automation",
        "engineering",
    ),
    "History": (
        "history",
        "historical",
        "ancient",
        "empire",
        "medieval",
        "ww2",
        "world war",
        "disaster",
        "sinking",
        "titanic",
        "chernobyl",
        "civilization",
        "dynasty",
        "archaeology",
        "century",
        "forgotten",
        "expedition",
        "shipwreck",
        "rome",
        "egypt",
    ),
    "Gaming": (
        "minecraft",
        "gaming",
        "gameplay",
        "playthrough",
        "speedrun",
        "esports",
        "valorant",
        "fortnite",
        "roblox",
        "elden ring",
        "steam",
        "nintendo",
        "playstation",
        "xbox",
        "modpack",
        "hardcore",
        "smp",
        "boss fight",
        "game dev",
    ),
    "Finance": (
        "investing",
        "stocks",
        "stock market",
        "personal finance",
        "etf",
        "dividend",
        "crypto",
        "bitcoin",
        "real estate",
        "economy",
        "inflation",
        "wealth",
        "budgeting",
        "retirement",
        "financial",
        "trading",
        "index fund",
    ),
    "Education": (
        "course",
        "lecture",
        "lesson",
        "study",
        "math",
        "calculus",
        "statistics",
        "language learning",
        "exam",
        "curriculum",
        "academy",
        "textbook",
        "explained simply",
    ),
    "DIY & Maker": (
        "woodworking",
        "3d printing",
        "3d print",
        "restoration",
        "diy",
        "homemade",
        "workshop",
        "build",
        "craft",
        "soldering",
        "cnc",
        "metalworking",
        "leathercraft",
    ),
    "Health & Fitness": (
        "workout",
        "fitness",
        "nutrition",
        "hypertrophy",
        "marathon",
        "running",
        "calisthenics",
        "sleep",
        "longevity",
        "diet",
        "protein",
        "strength training",
    ),
    "Entertainment": (
        "comedy",
        "sketch",
        "prank",
        "challenge",
        "reaction",
        "drama",
        "celebrity",
        "movie",
        "anime",
        "show",
        "vlog",
    ),
    "News & Politics": (
        "breaking news",
        "election",
        "geopolitics",
        "policy",
        "senate",
        "parliament",
        "war",
        "diplomacy",
        "economy report",
        "news",
    ),
    "Sports": (
        "football",
        "soccer",
        "nba",
        "nfl",
        "f1",
        "formula 1",
        "tennis",
        "ufc",
        "boxing",
        "cricket",
        "highlights",
        "championship",
    ),
    "Music": (
        "music",
        "song",
        "album",
        "guitar",
        "piano",
        "beat",
        "synthesizer",
        "concert",
        "vocals",
        "cover",
        "music theory",
    ),
    "Film & Animation": (
        "short film",
        "animation",
        "blender",
        "vfx",
        "cinematography",
        "filmmaking",
        "director",
        "screenplay",
    ),
    "Lifestyle": (
        "minimalism",
        "productivity",
        "morning routine",
        "cooking",
        "recipe",
        "travel",
        "vanlife",
        "home tour",
        "fashion",
    ),
}

# Rule-based content format detectors (how the content is presented, separate from topic/niche).
CONTENT_FORMAT_RULES: dict[str, tuple[tuple[str, float], ...]] = {
    "tutorial": (
        (r"\bhow to\b", 2.5),
        (r"\btutorial\b", 3.0),
        (r"\bstep[- ]by[- ]step\b", 2.5),
        (r"\bguide\b", 1.8),
        (r"\bfor beginners\b", 2.2),
        (r"\bwalkthrough\b", 2.0),
        (r"\bcourse\b", 1.8),
        (r"\bbuild (a|your)\b", 1.6),
        (r"\blearn\b", 1.2),
    ),
    "explainer": (
        (r"\bexplained\b", 3.0),
        (r"\bhow .+ works?\b", 2.5),
        (r"\bwhy .+ (is|are|happens?|matters?|failed|works?)\b", 2.2),
        (r"\bwhat is\b", 1.8),
        (r"\bthe science (of|behind)\b", 2.5),
        (r"\bbreakdown\b", 1.8),
        (r"\bin \d+ minutes?\b", 1.8),
        (r"\bdeep dive\b", 2.0),
    ),
    "documentary": (
        (r"\bdocumentary\b", 3.2),
        (r"\bthe (true |untold |real )?story of\b", 2.5),
        (r"\bhistory of\b", 2.2),
        (r"\binside the\b", 1.8),
        (r"\bdisaster\b", 1.5),
        (r"\bfull story\b", 2.2),
        (r"\bmini[- ]?doc\b", 3.0),
        (r"\bchronicle\b", 2.0),
    ),
    "storytelling": (
        (r"\bi survived\b", 3.0),
        (r"\b100 days\b", 3.0),
        (r"\bi tried\b", 2.2),
        (r"\bi spent\b", 2.2),
        (r"\bstorytime\b", 2.8),
        (r"\bstory\b", 1.4),
        (r"\bjourney\b", 1.4),
        (r"\bhow i (built|made|survived|escaped|turned)\b", 2.4),
        (r"\bmystery of\b", 2.0),
        (r"\bwhat happened to\b", 2.2),
    ),
    "commentary": (
        (r"\bcommentary\b", 3.0),
        (r"\bessay\b", 2.6),
        (r"\bvideo essay\b", 3.2),
        (r"\bopinion\b", 2.0),
        (r"\bthoughts on\b", 2.2),
        (r"\bwhy i (quit|stopped|switched|left)\b", 2.2),
        (r"\bproblem with\b", 2.2),
        (r"\bwe need to talk about\b", 2.5),
        (r"\brent|rant\b", 1.6),
        (r"\breacts? to\b", 2.0),
    ),
    "compilation": (
        (r"\bcompilation\b", 3.2),
        (r"\btop \d+\b", 2.4),
        (r"\b\d+ (best|worst|insane|crazy|unsolved|amazing|moments)\b", 2.2),
        (r"\bhighlights\b", 2.2),
        (r"\bbest of\b", 2.2),
        (r"\bevery .+ ranked\b", 2.4),
        (r"\btier list\b", 2.6),
    ),
    "review": (
        (r"\breview\b", 3.0),
        (r"\bvs\.?\b", 2.0),
        (r"\bcompared\b", 2.2),
        (r"\bcomparison\b", 2.2),
        (r"\bworth it\b", 2.2),
        (r"\bhonest\b", 1.4),
        (r"\btested\b", 2.0),
        (r"\bbenchmark\b", 2.2),
    ),
    "interview": (
        (r"\binterview\b", 3.0),
        (r"\bpodcast\b", 3.0),
        (r"\bq&a\b", 2.5),
        (r"\bconversation with\b", 2.5),
        (r"\bft\.?\b", 1.2),
    ),
    "news": (
        (r"\brecap\b", 2.5),
        (r"\bupdate\b", 1.6),
        (r"\bweekly\b", 1.6),
        (r"\bbreaking\b", 2.2),
        (r"\bnews\b", 2.2),
        (r"\bannounced\b", 1.8),
        (r"\bjust dropped\b", 1.8),
    ),
    "challenge": (
        (r"\bchallenge\b", 3.0),
        (r"\bexperiment\b", 1.8),
        (r"\bcan you\b", 1.6),
        (r"\bversus\b", 1.5),
        (r"\b24 hours\b", 2.4),
    ),
}

_COMPILED_FORMAT_RULES: dict[str, list[tuple[re.Pattern[str], float]]] = {
    fmt: [(re.compile(pattern, re.IGNORECASE), weight) for pattern, weight in rules]
    for fmt, rules in CONTENT_FORMAT_RULES.items()
}


@dataclass(frozen=True)
class VideoClassification:
    video_id: str
    broad_category: str
    broad_category_confidence: float
    content_format: str
    content_format_confidence: float
    format_signals: list[str]
    content_hash: str


def parse_tags(tags_json: str | None) -> list[str]:
    if not tags_json:
        return []
    try:
        parsed = json.loads(tags_json)
        if isinstance(parsed, list):
            return [str(t).strip() for t in parsed if str(t).strip()]
    except (ValueError, TypeError):
        pass
    return []


def compute_classification_hash(
    title: str,
    description: str,
    tags: list[str],
    category_id: str | None,
    channel_title: str,
    duration_seconds: int | None,
) -> str:
    payload = "|".join(
        [
            CLASSIFIER_VERSION,
            (title or "").strip().lower(),
            (description or "")[:600].strip().lower(),
            ",".join(sorted(t.lower() for t in tags[:20])),
            str(category_id or ""),
            (channel_title or "").strip().lower(),
            str(duration_seconds if duration_seconds is not None else ""),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def _keyword_score(text: str, keywords: tuple[str, ...]) -> float:
    if not text:
        return 0.0
    score = 0.0
    for kw in keywords:
        if " " in kw:
            if kw in text:
                score += 1.5
        else:
            if re.search(rf"\b{re.escape(kw)}\b", text):
                score += 1.0
    return score


def classify_video_metadata(
    *,
    video_id: str,
    title: str,
    description: str = "",
    tags: list[str] | None = None,
    category_id: str | None = None,
    channel_title: str = "",
    duration_seconds: int | None = None,
) -> VideoClassification:
    """Classify a video into a broad category and a content format independently.

    Ambiguous or metadata-poor videos remain 'unclassified'.
    """
    tag_list = tags or []
    title_l = (title or "").lower()
    desc_l = (description or "")[:800].lower()
    tags_l = " ".join(tag_list).lower()
    ch_l = (channel_title or "").lower()

    # 1. Broad category scoring
    cat_scores: dict[str, float] = {}
    for cat, keywords in BROAD_CATEGORY_KEYWORDS.items():
        score = (
            2.2 * _keyword_score(title_l, keywords)
            + 1.6 * _keyword_score(tags_l, keywords)
            + 0.7 * _keyword_score(desc_l, keywords)
            + 1.0 * _keyword_score(ch_l, keywords)
        )
        if score > 0:
            cat_scores[cat] = score

    # Incorporate YouTube official categoryId as a prior (never overrides strong lexical signals)
    yt_cat = str(category_id) if category_id is not None else None
    yt_prior = YOUTUBE_CATEGORY_TO_BROAD.get(yt_cat or "")
    if yt_prior == "Science & Technology":
        # Prefer Science vs Technology if lexical cues distinguish them; otherwise give light prior.
        sci = cat_scores.get("Science", 0.0)
        tech = cat_scores.get("Technology", 0.0)
        if sci > tech:
            cat_scores["Science"] = sci + 1.5
        elif tech > sci:
            cat_scores["Technology"] = tech + 1.5
        elif max(cat_scores.values(), default=0.0) < 2.0:
            cat_scores["Science & Technology"] = 1.6
    elif yt_prior:
        cat_scores[yt_prior] = cat_scores.get(yt_prior, 0.0) + 1.6

    if cat_scores:
        ranked_cats = sorted(cat_scores.items(), key=lambda kv: (-kv[1], kv[0]))
        best_cat, best_score = ranked_cats[0]
        second_score = ranked_cats[1][1] if len(ranked_cats) > 1 else 0.0
        if best_score < 1.5:
            broad_category = "unclassified"
            broad_conf = 0.0
        else:
            margin = (best_score - second_score) / max(best_score, 1.0)
            broad_conf = round(min(0.98, 0.45 + 0.35 * min(1.0, best_score / 6.0) + 0.2 * margin), 3)
            broad_category = best_cat
    else:
        broad_category = "unclassified"
        broad_conf = 0.0

    # 2. Content format scoring (strictly separate from topic/niche)
    fmt_scores: dict[str, float] = {}
    fmt_signals: dict[str, list[str]] = {}
    for fmt, rules in _COMPILED_FORMAT_RULES.items():
        score = 0.0
        matched: list[str] = []
        for pattern, weight in rules:
            if pattern.search(title_l):
                score += weight * 1.4
                matched.append(f"title:{pattern.pattern}")
            elif tags_l and pattern.search(tags_l):
                score += weight * 0.9
                matched.append(f"tags:{pattern.pattern}")
            elif desc_l and pattern.search(desc_l):
                score += weight * 0.45
                matched.append(f"desc:{pattern.pattern}")
        # Duration prior for documentary (longer videos >= 15m)
        if fmt == "documentary" and score > 0 and duration_seconds and duration_seconds >= 900:
            score += 0.8
            matched.append("duration:>=15m")
        if score > 0:
            fmt_scores[fmt] = score
            fmt_signals[fmt] = matched[:5]

    if fmt_scores:
        ranked_fmts = sorted(fmt_scores.items(), key=lambda kv: (-kv[1], kv[0]))
        best_fmt, best_fscore = ranked_fmts[0]
        second_fscore = ranked_fmts[1][1] if len(ranked_fmts) > 1 else 0.0
        # Require minimum signal strength and avoid pure ties on weak cues
        if best_fscore < 1.8 or (best_fscore < 2.5 and abs(best_fscore - second_fscore) < 0.2):
            content_format = "unclassified"
            format_conf = 0.0
            signals: list[str] = []
        else:
            margin = (best_fscore - second_fscore) / max(best_fscore, 1.0)
            format_conf = round(
                min(0.98, 0.45 + 0.35 * min(1.0, best_fscore / 6.0) + 0.2 * margin), 3
            )
            content_format = best_fmt
            signals = fmt_signals[best_fmt]
    else:
        content_format = "unclassified"
        format_conf = 0.0
        signals = []

    c_hash = compute_classification_hash(
        title=title,
        description=description,
        tags=tag_list,
        category_id=yt_cat,
        channel_title=channel_title,
        duration_seconds=duration_seconds,
    )
    return VideoClassification(
        video_id=video_id,
        broad_category=broad_category,
        broad_category_confidence=broad_conf,
        content_format=content_format,
        content_format_confidence=format_conf,
        format_signals=signals,
        content_hash=c_hash,
    )


def classify_and_persist_videos(
    conn: sqlite3.Connection,
    *,
    force_recompute: bool = False,
) -> dict[str, int]:
    """Categorize all tracked videos and persist results in video_classifications.

    Skips unchanged videos using content_hash + classifier_version unless force_recompute=True.
    Never modifies the original `videos` table.
    """
    rows = conn.execute(
        """
        SELECT v.id, v.title, v.description, v.category_id, v.duration_seconds, v.tags_json,
               COALESCE(c.title, '') AS channel_title
        FROM videos v
        LEFT JOIN channels c ON c.id = v.channel_id
        """
    ).fetchall()

    existing = {
        r["video_id"]: (r["content_hash"], r["classifier_version"])
        for r in conn.execute(
            "SELECT video_id, content_hash, classifier_version FROM video_classifications"
        ).fetchall()
    }

    now_iso = utcnow()
    updated = 0
    cached = 0
    unclassified_cat = 0
    unclassified_fmt = 0

    with conn:
        for row in rows:
            vid = str(row["id"])
            tags = parse_tags(row["tags_json"])
            c_hash = compute_classification_hash(
                title=row["title"] or "",
                description=row["description"] or "",
                tags=tags,
                category_id=row["category_id"],
                channel_title=row["channel_title"] or "",
                duration_seconds=row["duration_seconds"],
            )
            prev = existing.get(vid)
            if not force_recompute and prev == (c_hash, CLASSIFIER_VERSION):
                cached += 1
                continue

            result = classify_video_metadata(
                video_id=vid,
                title=row["title"] or "",
                description=row["description"] or "",
                tags=tags,
                category_id=row["category_id"],
                channel_title=row["channel_title"] or "",
                duration_seconds=row["duration_seconds"],
            )
            if result.broad_category == "unclassified":
                unclassified_cat += 1
            if result.content_format == "unclassified":
                unclassified_fmt += 1

            conn.execute(
                """
                INSERT INTO video_classifications (
                    video_id, broad_category, broad_category_confidence,
                    content_format, content_format_confidence, format_signals_json,
                    classifier_version, content_hash, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(video_id) DO UPDATE SET
                    broad_category=excluded.broad_category,
                    broad_category_confidence=excluded.broad_category_confidence,
                    content_format=excluded.content_format,
                    content_format_confidence=excluded.content_format_confidence,
                    format_signals_json=excluded.format_signals_json,
                    classifier_version=excluded.classifier_version,
                    content_hash=excluded.content_hash,
                    updated_at=excluded.updated_at
                """,
                (
                    vid,
                    result.broad_category,
                    result.broad_category_confidence,
                    result.content_format,
                    result.content_format_confidence,
                    json.dumps(result.format_signals),
                    CLASSIFIER_VERSION,
                    result.content_hash,
                    now_iso,
                ),
            )
            updated += 1

    return {
        "total": len(rows),
        "updated": updated,
        "cached": cached,
        "unclassified_category": unclassified_cat,
        "unclassified_format": unclassified_fmt,
    }
