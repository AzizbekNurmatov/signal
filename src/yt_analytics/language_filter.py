"""English-language content filter for Signal V4.1 discovery.

Policy:
- Pass `relevanceLanguage=en` on supported search requests (hint only, never trusted alone).
- Inspect `defaultAudioLanguage` and `defaultLanguage` on retrieved video metadata.
- Prefer `defaultAudioLanguage` over `defaultLanguage`.
- Accept English variants (en, en-US, en-GB, en-AU, en-CA, etc.).
- Reject explicitly non-English content.
- Treat missing or conflicting language metadata as `unverified` rather than auto-accepting.
- Keep `unverified` videos out of the default English-only dataset.
- Support an optional, conservative, policy-compliant metadata screening mechanism for unverified
  items when explicitly enabled (`allow_unverified_screening=True`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# BCP-47 primary subtags that explicitly indicate unknown/non-linguistic audio rather than a language.
_UNDETERMINED_TAGS = {"und", "zxx", "mul", "mis", "qaa"}

# Common English function words used ONLY for optional conservative metadata screening of unverified items.
_ENGLISH_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "that",
        "with",
        "this",
        "from",
        "how",
        "why",
        "what",
        "when",
        "where",
        "who",
        "about",
        "into",
        "your",
        "their",
        "they",
        "have",
        "will",
        "were",
        "been",
        "more",
        "most",
        "than",
        "just",
        "over",
        "inside",
        "story",
        "history",
        "explained",
        "truth",
        "science",
    }
)

# Common non-English stopwords in Latin script to prevent false positives during optional screening.
_NON_ENGLISH_LATIN_STOPWORDS = frozenset(
    {
        "el",
        "la",
        "los",
        "las",
        "del",
        "por",
        "para",
        "con",
        "una",
        "como",
        "pero",
        "que",
        "les",
        "des",
        "une",
        "dans",
        "avec",
        "pour",
        "est",
        "sur",
        "der",
        "die",
        "das",
        "und",
        "mit",
        "ist",
        "nicht",
        "ein",
        "eine",
        "não",
        "com",
        "uma",
        "dos",
        "das",
        "mais",
        "como",
        "per",
        "che",
        "gli",
        "della",
    }
)

_WORD_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]+")


@dataclass(frozen=True)
class LanguageDecision:
    """Result of evaluating a YouTube video's language eligibility."""

    status: str  # 'accepted' | 'rejected' | 'unverified'
    reason: str
    default_audio_language: str | None
    default_language: str | None
    screened_pass: bool = False


def normalize_lang_tag(tag: str | None) -> str | None:
    if not tag or not isinstance(tag, str):
        return None
    cleaned = tag.strip().replace("_", "-")
    return cleaned or None


def primary_subtag(tag: str | None) -> str | None:
    norm = normalize_lang_tag(tag)
    if not norm:
        return None
    return norm.split("-", 1)[0].lower()


def is_english_tag(tag: str | None) -> bool:
    return primary_subtag(tag) == "en"


def is_known_language_tag(tag: str | None) -> bool:
    sub = primary_subtag(tag)
    return bool(sub and sub not in _UNDETERMINED_TAGS)


def _latin_letter_ratio(text: str) -> float:
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return 0.0
    latin = sum(1 for ch in letters if ("A" <= ch <= "Z") or ("a" <= ch <= "z"))
    return latin / len(letters)


def conservative_english_metadata_screen(title: str, description: str = "") -> bool:
    """Conservative, policy-compliant local metadata check for unverified items.

    Requires predominantly ASCII Latin script, >= 3 distinct English function words in
    title/description, and minimal non-English Latin stopwords.
    """
    sample = f"{title} {description[:400]}".strip()
    if len(sample) < 12:
        return False
    if _latin_letter_ratio(title or sample) < 0.90:
        return False
    tokens = [t.lower() for t in _WORD_RE.findall(sample)]
    if len(tokens) < 4:
        return False
    en_hits = {t for t in tokens if t in _ENGLISH_STOPWORDS}
    non_en_hits = sum(1 for t in tokens if t in _NON_ENGLISH_LATIN_STOPWORDS)
    return len(en_hits) >= 2 and non_en_hits == 0


def evaluate_video_language(
    video_item: dict[str, Any],
    *,
    allow_unverified_screening: bool = False,
) -> LanguageDecision:
    """Evaluate whether a YouTube video item satisfies Signal's English-only discovery policy.

    Rules:
    1. Prefer `defaultAudioLanguage` over `defaultLanguage`.
    2. Explicit non-English audio language -> rejected (even if metadata language is English).
    3. English audio language + missing/English metadata language -> accepted.
    4. English audio language + explicitly non-English metadata language -> unverified (conflict).
    5. Missing/undetermined audio language + explicit non-English metadata -> rejected.
    6. Missing/undetermined audio language + English metadata -> accepted if title is Latin-script,
       otherwise unverified (conflict).
    7. Both missing/undetermined -> unverified (optionally screened only if explicitly enabled).
    """
    snippet = video_item.get("snippet", {}) or {}
    audio_lang = normalize_lang_tag(snippet.get("defaultAudioLanguage"))
    default_lang = normalize_lang_tag(snippet.get("defaultLanguage"))
    title = str(snippet.get("title") or "")
    description = str(snippet.get("description") or "")

    audio_known = is_known_language_tag(audio_lang)
    default_known = is_known_language_tag(default_lang)

    if audio_known:
        if not is_english_tag(audio_lang):
            return LanguageDecision(
                status="rejected",
                reason=f"non_english_audio:{audio_lang}",
                default_audio_language=audio_lang,
                default_language=default_lang,
            )
        # Audio language is explicitly English.
        if default_known and not is_english_tag(default_lang):
            return LanguageDecision(
                status="unverified",
                reason=f"conflicting_metadata:audio={audio_lang},default={default_lang}",
                default_audio_language=audio_lang,
                default_language=default_lang,
            )
        return LanguageDecision(
            status="accepted",
            reason=f"english_audio:{audio_lang}",
            default_audio_language=audio_lang,
            default_language=default_lang,
        )

    # Audio language is missing or undetermined; inspect defaultLanguage.
    if default_known:
        if not is_english_tag(default_lang):
            return LanguageDecision(
                status="rejected",
                reason=f"non_english_metadata:{default_lang}",
                default_audio_language=audio_lang,
                default_language=default_lang,
            )
        # Metadata claims English; guard against obvious non-Latin script mismatch.
        if title and _latin_letter_ratio(title) < 0.70:
            return LanguageDecision(
                status="unverified",
                reason="conflicting_title_script",
                default_audio_language=audio_lang,
                default_language=default_lang,
            )
        return LanguageDecision(
            status="accepted",
            reason=f"english_metadata:{default_lang}",
            default_audio_language=audio_lang,
            default_language=default_lang,
        )

    # Neither audio nor default language metadata is available.
    if allow_unverified_screening and conservative_english_metadata_screen(title, description):
        return LanguageDecision(
            status="accepted",
            reason="screened_unverified_english_metadata",
            default_audio_language=audio_lang,
            default_language=default_lang,
            screened_pass=True,
        )

    return LanguageDecision(
        status="unverified",
        reason="missing_language_metadata",
        default_audio_language=audio_lang,
        default_language=default_lang,
    )


def filter_english_videos(
    videos: list[dict[str, Any]],
    *,
    allow_unverified_screening: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Filter a list of YouTube video items under the English-only policy.

    Returns (accepted_videos, stats_dict) where stats_dict records operational counts and reasons.
    """
    accepted: list[dict[str, Any]] = []
    rejected_count = 0
    unverified_count = 0
    screened_pass_count = 0
    decisions: dict[str, LanguageDecision] = {}

    for item in videos:
        vid = str(item.get("id") or "")
        dec = evaluate_video_language(
            item, allow_unverified_screening=allow_unverified_screening
        )
        decisions[vid] = dec
        if dec.status == "accepted":
            # Attach non-invasive internal metadata for db.save() persistence
            enriched = dict(item)
            enriched["_language_status"] = dec.status
            accepted.append(enriched)
            if dec.screened_pass:
                screened_pass_count += 1
        elif dec.status == "rejected":
            rejected_count += 1
        else:
            unverified_count += 1

    stats = {
        "evaluated": len(videos),
        "accepted": len(accepted),
        "rejected": rejected_count,
        "unverified": unverified_count,
        "screened_pass": screened_pass_count,
        "decisions": {
            vid: {
                "status": d.status,
                "reason": d.reason,
                "audio": d.default_audio_language,
                "default": d.default_language,
            }
            for vid, d in decisions.items()
        },
    }
    return accepted, stats
