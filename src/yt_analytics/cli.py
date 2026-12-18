"""Signal CLI (V1-V3): discovery, scheduled collection, historical analytics, trends, and quota."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sqlite3
from dataclasses import replace
from pathlib import Path

from dotenv import load_dotenv

from .analytics import load_metrics, validate
from .api import APIError, YouTubeClient
from .clustering import rename_niche
from .config import (
    DERIVED_METRICS_DISCLOSURE,
    load_compliance_config,
    load_niche_analysis_config,
    load_scheduler_config,
)
from .db import DatabaseIsolationError, connect, prune
from .demo import seed, seed_v3_trajectories
from .dev import DevStartupError, run_dev
from .health import get_collection_health
from .ingest import discover, refresh
from .niche_pipeline import run_niche_analysis
from .quota import get_quota_report
from .scheduler import (
    CollectionScheduler,
    SchedulerInstanceError,
    get_scheduler_status,
    run_collection,
)
from .trends import compute_niche_trends


def bounded(low, high):
    def parse(value):
        number = int(value)
        if not low <= number <= high:
            raise argparse.ArgumentTypeError(f"Must be between {low} and {high}.")
        return number

    return parse


def parser():
    p = argparse.ArgumentParser(
        description="Signal (yt): YouTube historical tracking, trend detection, and local analytics"
    )
    p.add_argument("--db", help="SQLite path; put this option before the command")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Initialize real database without an API key")

    dm = sub.add_parser("demo", help="Seed synthetic data; defaults to data/demo.sqlite")
    dm.add_argument(
        "--v3",
        action="store_true",
        help="Also seed multi-snapshot V3 synthetic trend trajectories",
    )
    dm.add_argument(
        "--v4",
        action="store_true",
        help="Seed V4 synthetic multi-niche dataset and run niche analysis",
    )

    sub.add_parser("categories", help="List US video categories from YouTube")

    d = sub.add_parser("discover", help="Search keywords/category, or fetch mostPopular")
    d.add_argument("--query")
    d.add_argument("--category", help="Numeric category ID; uses category-filtered search")
    d.add_argument("--region", default="US")
    d.add_argument("--pages", type=bounded(1, 10), default=1)
    d.add_argument("--days", type=bounded(1, 3650), default=30)
    d.add_argument(
        "--order", choices=["relevance", "date", "viewCount", "rating"], default="relevance"
    )
    d.add_argument(
        "--baseline-size",
        type=bounded(0, 50),
        default=10,
        help="Recent uploads sampled per channel (0 disables; default 10)",
    )

    sub.add_parser("refresh", help="Refresh known videos/channels and add observations")
    sub.add_parser("prune", help="Delete observations/metadata older than retention policy")

    a = sub.add_parser("analyze", help="Validate in Pandas and show a ranking")
    a.add_argument(
        "--sort",
        choices=[
            "avg_views_per_hour",
            "interval_views_per_hour",
            "recent_velocity_vph",
            "view_acceleration",
            "views_gained_24h",
            "views_to_subscriber_ratio",
            "engagement_pct",
            "channel_relative_performance",
            "view_count",
        ],
        default="avg_views_per_hour",
    )
    a.add_argument("--limit", type=bounded(1, 1000), default=20)
    a.add_argument("--include-baseline", action="store_true", help="Also show supplemental uploads")
    a.add_argument(
        "--allow-derived-metrics",
        action="store_true",
        default=None,
        help="Enable derived metrics for synthetic fixtures or approved projects",
    )
    a.add_argument("--csv", help="Optional local CSV export (delete/refresh within 30 days)")

    # --- V3 Commands ---
    c = sub.add_parser("collect", help="Execute a single locked V3 collection run")
    c.add_argument(
        "--mode",
        choices=["refresh", "discover", "both"],
        default="refresh",
        help="Collection mode (default: refresh)",
    )
    c.add_argument("--query", help="Optional search query for discover mode")
    c.add_argument("--category", help="Optional numeric category ID for discover mode")
    c.add_argument("--region", help="Two-letter region code (default from YT_DISCOVER_REGION)")
    c.add_argument("--pages", type=bounded(1, 10))
    c.add_argument("--days", type=bounded(1, 365))
    c.add_argument("--baseline-size", type=bounded(0, 50))
    c.add_argument("--max-videos", type=bounded(1, 10000))

    s = sub.add_parser("schedule", help="Start the independent recurring V3 collection scheduler")
    s.add_argument("--refresh-hours", type=float, help="Override YT_REFRESH_INTERVAL_HOURS")
    s.add_argument("--discover-hours", type=float, help="Override YT_DISCOVER_INTERVAL_HOURS")
    s.add_argument("--poll-seconds", type=float, default=60.0, help="Loop sleep interval in seconds")
    s.add_argument(
        "--once",
        action="store_true",
        help="Run any currently due jobs once and exit (useful for cron / Task Scheduler)",
    )

    t = sub.add_parser("trends", help="Inspect V3 trend classifications and niche performance")
    t.add_argument(
        "--classification",
        choices=[
            "all",
            "breakout",
            "accelerating",
            "emerging",
            "sustained",
            "declining",
            "stable",
            "insufficient_data",
        ],
        default="all",
    )
    t.add_argument("--limit", type=bounded(1, 500), default=20)
    t.add_argument("--include-baseline", action="store_true")
    t.add_argument("--niches", action="store_true", help="Show category and topic niche summary")
    t.add_argument(
        "--allow-derived-metrics",
        action="store_true",
        default=None,
        help="Enable derived metrics for synthetic fixtures or approved projects",
    )

    sub.add_parser("quota", help="Inspect estimated daily API quota usage and collection history")

    st = sub.add_parser(
        "status",
        help="Inspect collection health, operating mode, data freshness, readiness, and quota",
    )
    st.add_argument("--json", action="store_true", dest="as_json", help="Print full JSON status")
    st.add_argument(
        "--verify-api",
        action="store_true",
        help="Perform a 1-unit videoCategories.list check to validate YOUTUBE_API_KEY live",
    )

    cl = sub.add_parser("cleanup", help="Enforce data retention policy and expire old API data")
    cl.add_argument(
        "--days",
        type=bounded(1, 1095),
        help="Retention window in days (capped at 30 unless YT_ALLOW_EXTENDED_RETENTION=true)",
    )

    dv = sub.add_parser(
        "dev",
        help="Start backend, frontend, and optional scheduler together in one terminal",
    )
    dv.add_argument(
        "--demo",
        action="store_true",
        help="Generate or reuse an isolated synthetic V3 demo DB and run in demo mode",
    )
    dv.add_argument(
        "--no-scheduler",
        action="store_true",
        help="Start only the FastAPI backend and React frontend (skip ingestion scheduler)",
    )
    dv.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the dashboard in your default browser",
    )
    dv.add_argument("--host", default="127.0.0.1", help="Host interface to bind (default 127.0.0.1)")
    dv.add_argument("--api-port", type=bounded(1024, 65535), default=8000, help="Backend port")
    dv.add_argument("--web-port", type=bounded(1024, 65535), default=5173, help="Frontend port")

    # --- V4 Niche Radar Commands ---
    nc = sub.add_parser("niches", help="V4 semantic niche discovery, clustering, and opportunity scoring")
    nc_sub = nc.add_subparsers(dest="niches_command", required=True)

    nc_an = nc_sub.add_parser("analyze", help="Run categorization, embeddings, clustering, and scoring")
    nc_an.add_argument("--model", help="Embedding model name (default: all-MiniLM-L6-v2)")
    nc_an.add_argument("--min-cluster-size", type=bounded(2, 100), help="Minimum videos per niche cluster")
    nc_an.add_argument("--force-recompute", action="store_true", help="Recompute cached classifications/embeddings")
    nc_an.add_argument(
        "--allow-derived-metrics",
        action="store_true",
        default=None,
        help="Enable derived metrics for synthetic fixtures or approved projects",
    )

    nc_ls = nc_sub.add_parser("list", help="List discovered niches ranked by opportunity score")
    nc_ls.add_argument(
        "--content-type",
        choices=["long_form", "short_form", "all"],
        default="all",
    )
    nc_ls.add_argument("--limit", type=bounded(1, 200), default=20)

    nc_rn = nc_sub.add_parser("rename", help="Manually rename a discovered niche")
    nc_rn.add_argument("niche_id", help="Niche ID (from 'yt niches list')")
    nc_rn.add_argument("label", help="New custom label (pass empty string to reset to auto label)")

    return p


def _configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")


def main():
    load_dotenv()
    _configure_logging()
    p = parser()
    args = p.parse_args()
    db_path = args.db or (
        "data/demo.sqlite"
        if args.command == "demo"
        else os.getenv("YT_DATABASE_PATH", "data/youtube.sqlite")
    )
    if args.command == "demo" and "demo" not in Path(db_path).stem.lower():
        p.error(
            "Demo requires a database filename containing 'demo' to keep synthetic data separate."
        )
    if args.command in ("discover", "refresh", "collect", "schedule") and "demo" in Path(db_path).stem.lower():
        p.error(
            f"Refusing to run live collection command '{args.command}' against a demo database ({db_path})."
        )
    if args.command in ("discover", "collect") and getattr(args, "category", None):
        if not args.category.isdigit():
            p.error("--category must be a numeric YouTube category ID; run 'yt categories'.")
    if args.command in ("discover", "collect") and getattr(args, "region", None):
        if len(args.region) != 2 or not args.region.isalpha():
            p.error("--region must be a two-letter country code, e.g. US.")

    conn = None
    try:
        client = None
        if args.command in ("categories", "discover", "refresh"):
            client = YouTubeClient(os.getenv("YOUTUBE_API_KEY"))
        if args.command == "categories":
            for item in client.get("videoCategories", part="snippet", regionCode="US").get(
                "items", []
            ):
                print(f"{item['id']:>3}  {item['snippet']['title']}")
            return

        if args.command == "dev":
            exit_code = run_dev(
                explicit_db=args.db,
                demo=args.demo,
                no_scheduler=args.no_scheduler,
                no_browser=args.no_browser,
                host=args.host,
                api_port=args.api_port,
                web_port=args.web_port,
            )
            if exit_code != 0:
                p.exit(exit_code)
            return

        if args.command == "collect":
            modes = ["refresh", "discover"] if args.mode == "both" else [args.mode]
            for mode in modes:
                res = run_collection(
                    db_path,
                    mode=mode,
                    trigger_source="cli",
                    query=args.query,
                    category=args.category,
                    region=args.region,
                    pages=args.pages,
                    days=args.days,
                    baseline_size=args.baseline_size,
                    max_videos=args.max_videos,
                )
                print(json.dumps(res, indent=2))
                if res.get("status") == "failed":
                    p.exit(1, f"Collection failed: {res.get('message')}\n")
            return

        if args.command == "schedule":
            sched_cfg = load_scheduler_config()
            if args.refresh_hours is not None:
                sched_cfg = replace(sched_cfg, refresh_interval_hours=args.refresh_hours)
            if args.discover_hours is not None:
                sched_cfg = replace(sched_cfg, discover_interval_hours=args.discover_hours)
            scheduler = CollectionScheduler(db_path, config=sched_cfg)
            if args.once:
                results = scheduler.run_pending_once()
                print(json.dumps({"ran": results}, indent=2))
            else:
                print(
                    f"Starting Signal V3 scheduler on {db_path} "
                    f"(refresh={sched_cfg.refresh_interval_hours}h, "
                    f"discover={sched_cfg.discover_interval_hours}h). Press Ctrl+C to stop."
                )
                scheduler.run_forever(poll_seconds=args.poll_seconds)
            return

        conn = connect(db_path)
        if args.command in ("init", "prune"):
            print(f"Database ready; expired API data pruned: {db_path}")
        elif args.command == "cleanup":
            comp = load_compliance_config()
            deleted = prune(conn, retention_days=args.days, compliance=comp)
            print(
                json.dumps(
                    {
                        "database": str(db_path),
                        "effective_retention_days": comp.effective_retention_days
                        if args.days is None
                        else min(args.days, 30)
                        if not comp.allow_extended_retention
                        else args.days,
                        "allow_extended_retention": comp.allow_extended_retention,
                        "deleted": deleted,
                    },
                    indent=2,
                )
            )
        elif args.command == "status":
            health = get_collection_health(conn, db_path=db_path)
            api_verify = None
            if args.verify_api:
                try:
                    verify_client = YouTubeClient(os.getenv("YOUTUBE_API_KEY"))
                    ok, msg = verify_client.validate_credentials()
                    api_verify = {"ok": ok, "message": msg or "API key verified (1 unit used)."}
                except APIError as exc:
                    api_verify = {"ok": False, "message": str(exc)}
                health["api_verification"] = api_verify
            if args.as_json:
                print(json.dumps(health, indent=2))
            else:
                q = health["quota"]
                r = health["readiness"]
                lf = health["language_filter"]
                c = health["counts"]
                print(f"Signal V4.1 Status ({db_path})")
                print(f"  Mode              : {health['operating_mode'].upper()} ({health['data_source']})")
                print(f"  Overall Health    : {health['overall_status'].upper()}")
                print(f"  Scheduler         : {health['scheduler_status']}")
                print(f"  API Key           : {'Configured' if health['api_key_configured'] else 'Missing / Invalid'}")
                if api_verify is not None:
                    print(f"  API Live Check    : {'OK' if api_verify['ok'] else 'FAILED'} — {api_verify['message']}")
                print(f"  Last Success      : {health['last_successful_collection_at'] or 'None'}")
                print(f"  Next Scheduled    : {health['next_scheduled_collection_at'] or 'Unscheduled'}")
                hrs = health["hours_since_last_refresh"]
                print(f"  Data Age          : {f'{hrs:.1f}h' if hrs is not None else 'No observations'}")
                print(
                    f"  Inventory         : {c['tracked_videos']} videos | "
                    f"{c['tracked_channels']} channels | {c['video_snapshots']} video snapshots"
                )
                print(
                    f"  Est. Daily Quota  : {q['general_units_used']}/{q['general_budget_units']} general units | "
                    f"{q['search_calls_used']}/{q['search_daily_budget']} search calls "
                    f"(est. {q['estimated_youtube_total_units']} total YT units; resets {q['next_reset_utc']})"
                )
                print(
                    f"  English Filter    : accepted={lf['total_accepted']} "
                    f"rejected={lf['total_rejected']} unverified={lf['total_unverified']}"
                )
                print(
                    f"  Data Readiness    : {r['stage_label']} — {r['stage_description']} "
                    f"(coverage={r['coverage_days']}d, multi-snap videos={r['videos_with_multiple_observations']})"
                )
                if health["latest_errors"]:
                    print("  Latest Warnings/Errors:")
                    for err in health["latest_errors"][:5]:
                        print(f"    - {err}")
        elif args.command == "quota":
            report = get_quota_report(conn)
            sched = get_scheduler_status(conn)
            print(
                json.dumps(
                    {
                        "quota": report,
                        "collection": {
                            "last_successful_collection_at": sched["last_successful_collection_at"],
                            "next_scheduled_collection_at": sched["next_scheduled_collection_at"],
                            "counts": sched["counts"],
                            "freshness": sched["freshness"],
                            "recent_runs": sched["recent_runs"][:5],
                        },
                    },
                    indent=2,
                )
            )
        elif args.command == "demo":
            n = seed(conn)
            if args.v3 or args.v4:
                n += seed_v3_trajectories(conn)
            if args.v4:
                from .demo import seed_v4_niches

                n += seed_v4_niches(conn)
                res = run_niche_analysis(
                    conn,
                    allow_derived_metrics=True,
                    trigger_source="demo",
                )
                print(
                    f"Seeded {n} SYNTHETIC videos and discovered "
                    f"{res.get('niches_discovered', 0)} niches in {db_path}"
                )
                print(f"Next: yt --db {db_path} niches list")
            else:
                print(f"Seeded {n} SYNTHETIC videos in {db_path}")
                print(f"Next: yt --db {db_path} analyze --allow-derived-metrics")
                print(f"Or:   yt --db {db_path} trends --allow-derived-metrics")
        elif args.command == "niches":
            if args.niches_command == "analyze":
                cfg = load_niche_analysis_config()
                if args.model:
                    cfg = replace(cfg, embedding_model=args.model)
                if args.min_cluster_size is not None:
                    cfg = replace(cfg, min_cluster_size=args.min_cluster_size)
                res = run_niche_analysis(
                    conn,
                    config=cfg,
                    allow_derived_metrics=args.allow_derived_metrics,
                    trigger_source="cli",
                    force_recompute=args.force_recompute,
                )
                print(json.dumps(res, indent=2))
                if res.get("status") == "failed":
                    p.exit(1, f"Niche analysis failed: {res.get('message')}\n")
            elif args.niches_command == "list":
                rows = conn.execute(
                    """
                    SELECT n.id, COALESCE(n.custom_label, n.auto_label) AS name,
                           n.broad_category, n.content_type,
                           s.opportunity_score, s.confidence_label, s.sampled_videos,
                           s.unique_creators, s.breakout_frequency, s.small_creator_breakout_rate
                    FROM niches n
                    JOIN niche_metric_snapshots s ON s.niche_id = n.id
                    WHERE n.is_active = 1
                      AND s.id = (SELECT MAX(t.id) FROM niche_metric_snapshots t WHERE t.niche_id = n.id)
                      AND (? = 'all' OR n.content_type = ?)
                    ORDER BY
                        CASE WHEN s.opportunity_score IS NULL THEN 1 ELSE 0 END ASC,
                        s.opportunity_score DESC,
                        s.sampled_videos DESC
                    LIMIT ?
                    """,
                    (args.content_type, args.content_type, args.limit),
                ).fetchall()
                if not rows:
                    print("No discovered niches yet. Run 'yt niches analyze' first.")
                else:
                    print(json.dumps([dict(r) for r in rows], indent=2))
            elif args.niches_command == "rename":
                updated = rename_niche(conn, args.niche_id, args.label)
                if updated is None:
                    p.exit(1, f"Niche not found: {args.niche_id}\n")
                print(json.dumps(updated, indent=2))
        elif args.command == "discover":
            sched_cfg = load_scheduler_config()
            count, total, warnings = discover(
                client,
                conn,
                query=args.query,
                category=args.category,
                region=args.region.upper(),
                pages=args.pages,
                order=args.order,
                days=args.days,
                baseline_size=args.baseline_size,
                english_only=sched_cfg.english_only,
                allow_unverified_screening=sched_cfg.allow_unverified_screening,
            )
            print(
                f"{count} unique discovery IDs; {total} available videos saved including baselines."
            )
            for warning in warnings:
                print(f"Warning: {warning}")
        elif args.command == "refresh":
            print(f"Refreshed {refresh(client, conn)} available videos.")
        elif args.command == "analyze":
            df = load_metrics(conn, allow_derived_metrics=args.allow_derived_metrics)
            print("Validation:", json.dumps(validate(df), indent=2))
            if df.empty:
                print("No data yet. Run 'yt demo' or 'yt discover --query space'.")
                return
            results = df if args.include_baseline else df[df.discovered == 1]
            results = results.sort_values(args.sort, ascending=False, na_position="last")
            columns = list(
                dict.fromkeys(
                    [
                        "id",
                        "title",
                        "channel_title",
                        "view_count",
                        args.sort,
                        "trend_classification",
                        "baseline_peer_count",
                    ]
                )
            )
            print(f"\n{DERIVED_METRICS_DISCLOSURE}")
            print(results[columns].head(args.limit).to_string(index=False, float_format="%.2f"))
            if args.csv:
                target = Path(args.csv)
                target.parent.mkdir(parents=True, exist_ok=True)
                results.to_csv(target, index=False)
                print(
                    f"Exported {len(results)} rows to {target}. Delete/refresh this export within 30 days."
                )
        elif args.command == "trends":
            derived_allowed = (
                args.allow_derived_metrics
                if args.allow_derived_metrics is not None
                else load_compliance_config().allow_derived_metrics
            )
            df = load_metrics(conn, allow_derived_metrics=derived_allowed)
            if df.empty:
                print("No data yet. Run 'yt demo --v3' or 'yt collect --mode discover'.")
                return
            print(DERIVED_METRICS_DISCLOSURE)
            if not derived_allowed:
                print(
                    "Note: Derived metrics are disabled by default (YT_ALLOW_DERIVED_METRICS=false). "
                    "Pass --allow-derived-metrics for synthetic fixtures or set YT_ALLOW_DERIVED_METRICS=true "
                    "after obtaining YouTube Derived Metrics Policy approval.\n"
                )
            if args.niches:
                niche_data = compute_niche_trends(
                    conn,
                    df,
                    category_resolver=lambda cid: f"Category {cid}" if cid else "Uncategorized",
                    allow_derived_metrics=derived_allowed,
                )
                print(json.dumps(niche_data, indent=2))
                return
            results = df if args.include_baseline else df[df.discovered == 1]
            if args.classification != "all":
                results = results[results["trend_classification"] == args.classification]
            results = results.sort_values(
                ["recent_velocity_vph", "channel_relative_performance", "view_count"],
                ascending=[False, False, False],
                na_position="last",
            )
            cols = [
                "id",
                "title",
                "trend_classification",
                "recent_velocity_vph",
                "velocity_ratio",
                "view_acceleration",
                "views_gained_24h",
                "channel_relative_performance",
                "snapshot_count",
            ]
            print(results[cols].head(args.limit).to_string(index=False, float_format="%.2f"))

        if client:
            print("API request attempts this run:", dict(client.calls))
    except (
        APIError,
        DatabaseIsolationError,
        DevStartupError,
        SchedulerInstanceError,
        sqlite3.Error,
        OSError,
        ValueError,
    ) as exc:
        p.exit(1, f"Error: {exc}\n")
    finally:
        if conn:
            conn.close()
