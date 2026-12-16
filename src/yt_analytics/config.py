"""Centralized configuration, compliance gates, quota budgets, and trend thresholds for Signal V3."""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from typing import Any

# Official YouTube Data API v3 maximum default retention for unapproved standard API data.
MAX_STANDARD_RETENTION_DAYS = 30

# Disclosure shown whenever locally calculated metrics are displayed or exported.
DERIVED_METRICS_DISCLOSURE = (
    "Locally calculated exploratory metrics based on point-in-time YouTube Data API v3 observations. "
    "Not official YouTube analytics. Restricted derived metrics and extended retention (>30 days) "
    "require explicit authorization under YouTube's Developer Policies and Derived Metrics Policy."
)

# Estimated YouTube Data API v3 quota costs per request.
# Note: search.list operates on its own separate daily quota bucket (default 100 calls/day for
# unverified projects) in addition to general quota tracking.
ENDPOINT_QUOTA_COSTS: dict[str, int] = {
    "videos": 1,
    "channels": 1,
    "playlistItems": 1,
    "videoCategories": 1,
    "search": 1,  # Counted against the dedicated search.list daily bucket
}


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, *, low: int | None = None, high: int | None = None) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        val = default
    else:
        try:
            val = int(raw.strip())
        except ValueError:
            val = default
    if low is not None:
        val = max(low, val)
    if high is not None:
        val = min(high, val)
    return val


def _env_float(
    name: str, default: float, *, low: float | None = None, high: float | None = None
) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        val = default
    else:
        try:
            val = float(raw.strip())
        except ValueError:
            val = default
    if low is not None:
        val = max(low, val)
    if high is not None:
        val = min(high, val)
    return val


def _env_list(name: str) -> list[str]:
    raw = os.getenv(name, "")
    return [part.strip() for part in raw.split(",") if part.strip()]


@dataclass(frozen=True)
class ComplianceConfig:
    """Policy gates for YouTube API data retention and derived metrics."""

    allow_derived_metrics: bool = False
    allow_extended_retention: bool = False
    requested_retention_days: int = MAX_STANDARD_RETENTION_DAYS

    @property
    def effective_retention_days(self) -> int:
        days = max(1, self.requested_retention_days)
        if not self.allow_extended_retention:
            return min(days, MAX_STANDARD_RETENTION_DAYS)
        return days

    @property
    def retention_capped(self) -> bool:
        return (
            not self.allow_extended_retention
            and self.requested_retention_days > MAX_STANDARD_RETENTION_DAYS
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "allow_derived_metrics": self.allow_derived_metrics,
            "allow_extended_retention": self.allow_extended_retention,
            "requested_retention_days": self.requested_retention_days,
            "effective_retention_days": self.effective_retention_days,
            "retention_capped": self.retention_capped,
            "max_standard_retention_days": MAX_STANDARD_RETENTION_DAYS,
            "disclosure": DERIVED_METRICS_DISCLOSURE,
        }


@dataclass(frozen=True)
class QuotaConfig:
    """Configurable daily API quota budgets (conservative defaults below YouTube limits)."""

    daily_budget_units: int = 8000
    search_daily_budget: int = 80
    reserve_units: int = 500
    search_reserve_calls: int = 5

    @property
    def soft_limit_units(self) -> int:
        return max(0, self.daily_budget_units - self.reserve_units)

    @property
    def soft_limit_search(self) -> int:
        return max(0, self.search_daily_budget - self.search_reserve_calls)

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "soft_limit_units": self.soft_limit_units,
            "soft_limit_search": self.soft_limit_search,
        }


@dataclass(frozen=True)
class SchedulerConfig:
    """Intervals and collection settings for the independent Signal scheduler."""

    refresh_interval_hours: float = 6.0
    discover_interval_hours: float = 12.0
    cleanup_interval_hours: float = 24.0
    discover_queries: list[str] = field(default_factory=list)
    discover_categories: list[str] = field(default_factory=list)
    discover_region: str = "US"
    discover_pages: int = 1
    discover_days: int = 14
    discover_baseline_size: int = 10
    max_refresh_videos: int = 500
    stale_data_hours: float = 24.0
    lock_ttl_seconds: int = 1800

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TrendThresholds:
    """Centralized, deterministic thresholds for V3 trend classification."""

    min_snapshots_for_trend: int = 2
    min_snapshots_for_acceleration: int = 3
    min_elapsed_hours: float = 1.0
    min_views_gained: int = 50
    min_recent_vph: float = 10.0
    emerging_velocity_ratio: float = 1.25
    accelerating_velocity_ratio: float = 1.50
    accelerating_min_accel: float = 5.0
    declining_velocity_ratio: float = 0.70
    sustained_min_vph: float = 50.0
    sustained_min_span_hours: float = 12.0
    breakout_min_crp: float = 3.0
    breakout_min_peers: int = 3
    breakout_min_views: int = 500
    breakout_small_channel_max_subs: int = 100_000
    min_niche_sample_size: int = 3

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_compliance_config() -> ComplianceConfig:
    return ComplianceConfig(
        allow_derived_metrics=_env_bool("YT_ALLOW_DERIVED_METRICS", False),
        allow_extended_retention=_env_bool("YT_ALLOW_EXTENDED_RETENTION", False),
        requested_retention_days=_env_int(
            "YT_RETENTION_DAYS", MAX_STANDARD_RETENTION_DAYS, low=1, high=1095
        ),
    )


def load_quota_config() -> QuotaConfig:
    return QuotaConfig(
        daily_budget_units=_env_int("YT_DAILY_QUOTA_BUDGET", 8000, low=10, high=10_000_000),
        search_daily_budget=_env_int("YT_SEARCH_DAILY_BUDGET", 80, low=1, high=100_000),
        reserve_units=_env_int("YT_QUOTA_RESERVE_UNITS", 500, low=0, high=100_000),
        search_reserve_calls=_env_int("YT_SEARCH_RESERVE_CALLS", 5, low=0, high=10_000),
    )


def load_scheduler_config() -> SchedulerConfig:
    return SchedulerConfig(
        refresh_interval_hours=_env_float("YT_REFRESH_INTERVAL_HOURS", 6.0, low=0.25, high=168.0),
        discover_interval_hours=_env_float("YT_DISCOVER_INTERVAL_HOURS", 12.0, low=0.5, high=168.0),
        cleanup_interval_hours=_env_float("YT_CLEANUP_INTERVAL_HOURS", 24.0, low=1.0, high=168.0),
        discover_queries=_env_list("YT_DISCOVER_QUERIES"),
        discover_categories=_env_list("YT_DISCOVER_CATEGORIES"),
        discover_region=os.getenv("YT_DISCOVER_REGION", "US").strip().upper() or "US",
        discover_pages=_env_int("YT_DISCOVER_PAGES", 1, low=1, high=10),
        discover_days=_env_int("YT_DISCOVER_DAYS", 14, low=1, high=365),
        discover_baseline_size=_env_int("YT_DISCOVER_BASELINE_SIZE", 10, low=0, high=50),
        max_refresh_videos=_env_int("YT_MAX_REFRESH_VIDEOS", 500, low=1, high=10_000),
        stale_data_hours=_env_float("YT_STALE_DATA_HOURS", 24.0, low=1.0, high=720.0),
        lock_ttl_seconds=_env_int("YT_LOCK_TTL_SECONDS", 1800, low=60, high=86400),
    )


def load_trend_thresholds() -> TrendThresholds:
    return TrendThresholds(
        min_snapshots_for_trend=_env_int("YT_TREND_MIN_SNAPSHOTS", 2, low=2, high=20),
        min_snapshots_for_acceleration=_env_int("YT_TREND_MIN_ACCEL_SNAPSHOTS", 3, low=3, high=20),
        min_elapsed_hours=_env_float("YT_TREND_MIN_ELAPSED_HOURS", 1.0, low=0.1, high=168.0),
        min_views_gained=_env_int("YT_TREND_MIN_VIEWS_GAINED", 50, low=1, high=1_000_000),
        min_recent_vph=_env_float("YT_TREND_MIN_RECENT_VPH", 10.0, low=0.1, high=1_000_000.0),
        emerging_velocity_ratio=_env_float("YT_TREND_EMERGING_RATIO", 1.25, low=1.05, high=20.0),
        accelerating_velocity_ratio=_env_float(
            "YT_TREND_ACCELERATING_RATIO", 1.50, low=1.1, high=50.0
        ),
        accelerating_min_accel=_env_float("YT_TREND_ACCELERATING_MIN_ACCEL", 5.0, low=0.1),
        declining_velocity_ratio=_env_float("YT_TREND_DECLINING_RATIO", 0.70, low=0.05, high=0.95),
        sustained_min_vph=_env_float("YT_TREND_SUSTAINED_MIN_VPH", 50.0, low=1.0),
        sustained_min_span_hours=_env_float("YT_TREND_SUSTAINED_MIN_SPAN_HOURS", 12.0, low=1.0),
        breakout_min_crp=_env_float("YT_TREND_BREAKOUT_MIN_CRP", 3.0, low=1.2, high=100.0),
        breakout_min_peers=_env_int("YT_TREND_BREAKOUT_MIN_PEERS", 3, low=1, high=50),
        breakout_min_views=_env_int("YT_TREND_BREAKOUT_MIN_VIEWS", 500, low=0, high=10_000_000),
        breakout_small_channel_max_subs=_env_int(
            "YT_TREND_SMALL_CHANNEL_MAX_SUBS", 100_000, low=100, high=10_000_000
        ),
        min_niche_sample_size=_env_int("YT_TREND_MIN_NICHE_SAMPLE", 3, low=1, high=100),
    )
