"""Configuration and static YouTube metadata maps for the Signal backend."""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Standard YouTube Data API v3 video category names (US).
YOUTUBE_CATEGORIES: dict[str, str] = {
    "1": "Film & Animation",
    "2": "Autos & Vehicles",
    "10": "Music",
    "15": "Pets & Animals",
    "17": "Sports",
    "18": "Short Movies",
    "19": "Travel & Events",
    "20": "Gaming",
    "21": "Videoblogging",
    "22": "People & Blogs",
    "23": "Comedy",
    "24": "Entertainment",
    "25": "News & Politics",
    "26": "Howto & Style",
    "27": "Education",
    "28": "Science & Technology",
    "29": "Nonprofits & Activism",
    "30": "Movies",
    "31": "Anime/Animation",
    "32": "Action/Adventure",
    "33": "Classics",
    "34": "Comedy",
    "35": "Documentary",
    "36": "Drama",
    "37": "Family",
    "38": "Foreign",
    "39": "Horror",
    "40": "Sci-Fi/Fantasy",
    "41": "Thriller",
    "42": "Shorts",
    "43": "Shows",
    "44": "Trailers",
}


def category_name(category_id: str | None) -> str:
    if not category_id:
        return "Uncategorized"
    return YOUTUBE_CATEGORIES.get(str(category_id), f"Category {category_id}")


def resolve_db_path(explicit_path: str | Path | None = None) -> Path:
    """Resolve the active SQLite database path from explicit override, env, or default."""
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    raw = str(explicit_path) if explicit_path else os.getenv("YT_DATABASE_PATH", "data/youtube.sqlite")
    path = Path(raw)
    if not path.is_absolute():
        path = (PROJECT_ROOT / path).resolve()
    return path


def get_api_key() -> str | None:
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    return os.getenv("YOUTUBE_API_KEY") or None
