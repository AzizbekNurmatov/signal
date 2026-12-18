"""Centralized, editable discovery configuration and keyword rotation for Signal V4.1.

These discovery groups serve as configurable collection entry points — not a final niche taxonomy.
Edit `discovery_config.json` (or set YT_DISCOVERY_CONFIG_PATH) to tune keywords, categories,
frequencies, priorities, publication age filters, and discovery methods.
"""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_DISCOVERY_CONFIG_FILENAME = "discovery_config.json"


@dataclass(frozen=True)
class DiscoveryGroup:
    """Editable configuration for one content discovery group."""

    id: str
    name: str
    keywords: list[str]
    enabled: bool = True
    category_ids: list[str] = field(default_factory=list)
    frequency_hours: float = 12.0
    max_results: int = 25
    max_pages: int = 1
    published_within_days: int = 14
    priority: int = 5  # 1 = highest priority, 10 = lowest
    methods: list[str] = field(default_factory=lambda: ["recent_search", "relevance_search"])

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DiscoveryConfig:
    """Top-level discovery configuration container."""

    region: str = "US"
    english_only: bool = True
    allow_unverified_screening: bool = False
    max_groups_per_cycle: int = 3
    include_popular_chart: bool = True
    baseline_size: int = 10
    groups: list[DiscoveryGroup] = field(default_factory=list)
    config_path: str | None = None

    def enabled_groups(self) -> list[DiscoveryGroup]:
        return sorted(
            [g for g in self.groups if g.enabled and (g.keywords or g.category_ids)],
            key=lambda g: (g.priority, g.id),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "region": self.region,
            "english_only": self.english_only,
            "allow_unverified_screening": self.allow_unverified_screening,
            "max_groups_per_cycle": self.max_groups_per_cycle,
            "include_popular_chart": self.include_popular_chart,
            "baseline_size": self.baseline_size,
            "config_path": self.config_path,
            "groups": [g.to_dict() for g in self.groups],
        }


def default_discovery_groups() -> list[DiscoveryGroup]:
    """Return the initial V4.1 curated discovery groups (collection entry points)."""
    return [
        DiscoveryGroup(
            id="science_space",
            name="Science & space",
            keywords=[
                "astronomy",
                "physics",
                "space exploration",
                "scientific discoveries",
            ],
            enabled=True,
            category_ids=["28"],
            frequency_hours=12.0,
            max_results=25,
            max_pages=1,
            published_within_days=14,
            priority=1,
            methods=["recent_search", "relevance_search", "popular_chart"],
        ),
        DiscoveryGroup(
            id="technology_ai",
            name="Technology & AI",
            keywords=[
                "artificial intelligence",
                "emerging technology",
                "robotics",
                "software",
            ],
            enabled=True,
            category_ids=["28"],
            frequency_hours=12.0,
            max_results=25,
            max_pages=1,
            published_within_days=10,
            priority=1,
            methods=["recent_search", "relevance_search", "popular_chart"],
        ),
        DiscoveryGroup(
            id="history_geography",
            name="History & geography",
            keywords=[
                "historical events",
                "civilizations",
                "geography",
                "geopolitics",
            ],
            enabled=True,
            category_ids=["27"],
            frequency_hours=12.0,
            max_results=25,
            max_pages=1,
            published_within_days=21,
            priority=2,
            methods=["recent_search", "relevance_search"],
        ),
        DiscoveryGroup(
            id="mystery",
            name="Mystery",
            keywords=[
                "unexplained phenomena",
                "interesting discoveries",
                "strange stories",
            ],
            enabled=True,
            category_ids=["24"],
            frequency_hours=12.0,
            max_results=25,
            max_pages=1,
            published_within_days=21,
            priority=3,
            methods=["recent_search", "relevance_search"],
        ),
        DiscoveryGroup(
            id="educational_entertainment",
            name="Educational entertainment",
            keywords=[
                "interesting facts",
                "explainers",
                "educational storytelling",
            ],
            enabled=True,
            category_ids=["27"],
            frequency_hours=12.0,
            max_results=25,
            max_pages=1,
            published_within_days=14,
            priority=2,
            methods=["recent_search", "relevance_search", "popular_chart"],
        ),
        DiscoveryGroup(
            id="gaming",
            name="Gaming",
            keywords=[
                "gaming stories",
                "challenges",
                "commentary",
                "gaming trends",
            ],
            enabled=True,
            category_ids=["20"],
            frequency_hours=12.0,
            max_results=25,
            max_pages=1,
            published_within_days=10,
            priority=3,
            methods=["recent_search", "relevance_search", "popular_chart"],
        ),
        DiscoveryGroup(
            id="business_finance",
            name="Business & finance",
            keywords=[
                "business stories",
                "entrepreneurship",
                "economics",
                "technology companies",
            ],
            enabled=True,
            category_ids=["27", "25"],
            frequency_hours=12.0,
            max_results=25,
            max_pages=1,
            published_within_days=14,
            priority=2,
            methods=["recent_search", "relevance_search"],
        ),
        DiscoveryGroup(
            id="psychology_behavior",
            name="Psychology & human behavior",
            keywords=[
                "behavioral science",
                "human nature",
                "social phenomena",
            ],
            enabled=True,
            category_ids=["27"],
            frequency_hours=12.0,
            max_results=25,
            max_pages=1,
            published_within_days=21,
            priority=3,
            methods=["recent_search", "relevance_search"],
        ),
        DiscoveryGroup(
            id="general_storytelling",
            name="General storytelling",
            keywords=[
                "documentaries",
                "unusual stories",
                "real-world events",
            ],
            enabled=True,
            category_ids=["24", "27"],
            frequency_hours=12.0,
            max_results=25,
            max_pages=1,
            published_within_days=21,
            priority=3,
            methods=["recent_search", "relevance_search"],
        ),
    ]


def _parse_group(raw: dict[str, Any]) -> DiscoveryGroup:
    gid = str(raw.get("id") or "").strip()
    name = str(raw.get("name") or gid).strip()
    if not gid:
        raise ValueError("Discovery group is missing required 'id'.")
    keywords = [str(k).strip() for k in raw.get("keywords", []) if str(k).strip()]
    cat_ids = [str(c).strip() for c in raw.get("category_ids", []) if str(c).strip()]
    methods = [str(m).strip() for m in raw.get("methods", ["recent_search", "relevance_search"]) if str(m).strip()]
    return DiscoveryGroup(
        id=gid,
        name=name,
        keywords=keywords,
        enabled=bool(raw.get("enabled", True)),
        category_ids=cat_ids,
        frequency_hours=max(1.0, float(raw.get("frequency_hours", 12.0))),
        max_results=max(1, min(50, int(raw.get("max_results", 25)))),
        max_pages=max(1, min(10, int(raw.get("max_pages", 1)))),
        published_within_days=max(1, min(365, int(raw.get("published_within_days", 14)))),
        priority=max(1, min(100, int(raw.get("priority", 5)))),
        methods=methods or ["recent_search", "relevance_search"],
    )


def _find_default_config_path() -> Path | None:
    env_path = os.getenv("YT_DISCOVERY_CONFIG_PATH")
    if env_path and env_path.strip():
        return Path(env_path.strip())
    for base in (Path.cwd(), Path(__file__).resolve().parents[2]):
        candidate = base / DEFAULT_DISCOVERY_CONFIG_FILENAME
        if candidate.is_file():
            return candidate
    return None


def load_discovery_config(path: str | Path | None = None) -> DiscoveryConfig:
    """Load editable discovery configuration from JSON file, falling back to V4.1 defaults."""
    region_env = (os.getenv("YT_DISCOVER_REGION") or "").strip().upper()
    english_env = os.getenv("YT_ENGLISH_ONLY")
    screen_env = os.getenv("YT_LANGUAGE_SCREEN_UNVERIFIED")
    max_groups_env = os.getenv("YT_DISCOVER_MAX_GROUPS_PER_CYCLE")

    target_path = Path(path) if path is not None else _find_default_config_path()
    if target_path is not None and target_path.is_file():
        data = json.loads(target_path.read_text(encoding="utf-8"))
        groups = [_parse_group(item) for item in data.get("groups", [])]
        region = region_env or str(data.get("region", "US")).strip().upper() or "US"
        english_only = (
            english_env.strip().lower() in {"1", "true", "yes", "on"}
            if english_env is not None
            else bool(data.get("english_only", True))
        )
        allow_screen = (
            screen_env.strip().lower() in {"1", "true", "yes", "on"}
            if screen_env is not None
            else bool(data.get("allow_unverified_screening", False))
        )
        max_groups = (
            max(1, int(max_groups_env))
            if max_groups_env and max_groups_env.strip().isdigit()
            else max(1, int(data.get("max_groups_per_cycle", 3)))
        )
        return DiscoveryConfig(
            region=region,
            english_only=english_only,
            allow_unverified_screening=allow_screen,
            max_groups_per_cycle=max_groups,
            include_popular_chart=bool(data.get("include_popular_chart", True)),
            baseline_size=max(0, min(50, int(data.get("baseline_size", 10)))),
            groups=groups or default_discovery_groups(),
            config_path=str(target_path),
        )

    return DiscoveryConfig(
        region=region_env or "US",
        english_only=(
            english_env.strip().lower() in {"1", "true", "yes", "on"}
            if english_env is not None
            else True
        ),
        allow_unverified_screening=(
            screen_env.strip().lower() in {"1", "true", "yes", "on"}
            if screen_env is not None
            else False
        ),
        max_groups_per_cycle=(
            max(1, int(max_groups_env))
            if max_groups_env and max_groups_env.strip().isdigit()
            else 3
        ),
        include_popular_chart=True,
        baseline_size=10,
        groups=default_discovery_groups(),
        config_path=None,
    )


@dataclass(frozen=True)
class PlannedDiscoveryTask:
    """A single concrete discovery request planned by keyword/method rotation."""

    group_id: str
    group_name: str
    query: str | None
    category_id: str | None
    method: str  # 'recent_search' | 'relevance_search' | 'popular_chart'
    order: str  # 'date' | 'relevance' | 'viewCount' | 'mostPopular'
    region: str
    max_results: int
    pages: int
    published_within_days: int
    keyword_index: int
    priority: int

    @property
    def is_search(self) -> bool:
        return self.method != "popular_chart"

    @property
    def provenance_source(self) -> str:
        if self.method == "popular_chart":
            cat = self.category_id or "*"
            return f"group:{self.group_id}|chart:mostPopular|category={cat}|region={self.region}"
        q = self.query or "*"
        cat = self.category_id or "*"
        return f"group:{self.group_id}|query:{q}|order:{self.order}|category={cat}|region={self.region}"


def select_rotated_discovery_tasks(
    conn: sqlite3.Connection,
    config: DiscoveryConfig,
    *,
    now: datetime | None = None,
    max_tasks: int | None = None,
    max_search_tasks: int | None = None,
) -> list[PlannedDiscoveryTask]:
    """Select due discovery groups ordered by priority & staleness, rotating keywords and methods.

    Combines recent uploads (`order='date'`), relevance search (`order='relevance'`), and
    regional popularity charts (`mostPopular`, 1 unit vs search bucket) without exhausting quota.
    """
    ref_now = now or datetime.now(timezone.utc)
    enabled = config.enabled_groups()
    if not enabled:
        return []

    state_rows = {
        str(r["group_id"]): dict(r)
        for r in conn.execute(
            """
            SELECT group_id, next_keyword_index, next_method_index, last_run_at, runs_count
            FROM discovery_rotation_state
            """
        ).fetchall()
    }

    due_candidates: list[tuple[int, float, DiscoveryGroup, dict[str, Any] | None]] = []
    for group in enabled:
        st = state_rows.get(group.id)
        if st is None or not st.get("last_run_at"):
            # Never run before: highest staleness
            due_candidates.append((group.priority, float("inf"), group, st))
            continue
        try:
            last_dt = datetime.fromisoformat(st["last_run_at"])
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            elapsed_h = (ref_now - last_dt).total_seconds() / 3600.0
        except ValueError:
            elapsed_h = float("inf")
        if elapsed_h >= group.frequency_hours:
            due_candidates.append((group.priority, elapsed_h, group, st))

    # If no group has crossed its frequency window yet (e.g. manual `yt collect --mode discover`),
    # pick the stalest enabled groups so manual runs still rotate cleanly.
    if not due_candidates:
        for group in enabled:
            st = state_rows.get(group.id)
            elapsed_h = float("inf")
            if st and st.get("last_run_at"):
                try:
                    last_dt = datetime.fromisoformat(st["last_run_at"])
                    if last_dt.tzinfo is None:
                        last_dt = last_dt.replace(tzinfo=timezone.utc)
                    elapsed_h = (ref_now - last_dt).total_seconds() / 3600.0
                except ValueError:
                    elapsed_h = float("inf")
            due_candidates.append((group.priority, elapsed_h, group, st))

    # Order by: highest priority (lowest number) first, then longest elapsed time since last run.
    due_candidates.sort(key=lambda item: (item[0], -item[1], item[2].id))

    limit = max_tasks if max_tasks is not None else config.max_groups_per_cycle
    planned: list[PlannedDiscoveryTask] = []
    search_used = 0

    for _prio, _elapsed, group, st in due_candidates:
        if len(planned) >= limit:
            break
        kw_idx = int(st["next_keyword_index"]) if st else 0
        method_idx = int(st["next_method_index"]) if st else 0

        methods = [
            m
            for m in group.methods
            if m != "popular_chart" or (config.include_popular_chart and group.category_ids)
        ]
        if not methods:
            methods = ["recent_search"]

        method = methods[method_idx % len(methods)]
        # If search budget for this run is full, fall back to popular_chart if supported by group.
        if method != "popular_chart" and max_search_tasks is not None and search_used >= max_search_tasks:
            if config.include_popular_chart and group.category_ids:
                method = "popular_chart"
            else:
                continue

        if method == "popular_chart":
            cat_id = group.category_ids[kw_idx % len(group.category_ids)] if group.category_ids else None
            planned.append(
                PlannedDiscoveryTask(
                    group_id=group.id,
                    group_name=group.name,
                    query=None,
                    category_id=cat_id,
                    method="popular_chart",
                    order="mostPopular",
                    region=config.region,
                    max_results=group.max_results,
                    pages=group.max_pages,
                    published_within_days=group.published_within_days,
                    keyword_index=kw_idx,
                    priority=group.priority,
                )
            )
        else:
            kw = group.keywords[kw_idx % len(group.keywords)] if group.keywords else None
            cat_id = group.category_ids[0] if group.category_ids else None
            order = "date" if method == "recent_search" else "relevance"
            planned.append(
                PlannedDiscoveryTask(
                    group_id=group.id,
                    group_name=group.name,
                    query=kw,
                    category_id=cat_id,
                    method=method,
                    order=order,
                    region=config.region,
                    max_results=group.max_results,
                    pages=group.max_pages,
                    published_within_days=group.published_within_days,
                    keyword_index=kw_idx,
                    priority=group.priority,
                )
            )
            search_used += 1

    return planned


def record_discovery_rotation(
    conn: sqlite3.Connection,
    task: PlannedDiscoveryTask,
    *,
    keyword_count: int,
    method_count: int,
    now: datetime | None = None,
) -> None:
    """Advance the persisted keyword & method rotation cursors for a discovery group."""
    ref_now = (now or datetime.now(timezone.utc)).isoformat()
    existing = conn.execute(
        "SELECT next_keyword_index, next_method_index, runs_count FROM discovery_rotation_state WHERE group_id = ?",
        (task.group_id,),
    ).fetchone()
    prev_kw = int(existing["next_keyword_index"]) if existing else 0
    prev_m = int(existing["next_method_index"]) if existing else 0
    runs_count = (int(existing["runs_count"]) if existing else 0) + 1

    next_kw = (prev_kw + 1) % max(1, keyword_count)
    next_m = (prev_m + 1) % max(1, method_count)

    with conn:
        conn.execute(
            """
            INSERT INTO discovery_rotation_state (
                group_id, next_keyword_index, next_method_index,
                last_keyword, last_method, last_run_at, runs_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(group_id) DO UPDATE SET
                next_keyword_index = excluded.next_keyword_index,
                next_method_index = excluded.next_method_index,
                last_keyword = excluded.last_keyword,
                last_method = excluded.last_method,
                last_run_at = excluded.last_run_at,
                runs_count = excluded.runs_count
            """,
            (
                task.group_id,
                next_kw,
                next_m,
                task.query or f"category:{task.category_id or '*'}",
                task.method,
                ref_now,
                runs_count,
            ),
        )
