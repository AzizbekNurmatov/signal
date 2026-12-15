import argparse
import json
import os
import sqlite3
from pathlib import Path

from dotenv import load_dotenv

from .analytics import load_metrics, validate
from .api import APIError, YouTubeClient
from .db import connect
from .demo import seed
from .ingest import discover, refresh


def bounded(low, high):
    def parse(value):
        number = int(value)
        if not low <= number <= high:
            raise argparse.ArgumentTypeError(f"Must be between {low} and {high}.")
        return number

    return parse


def parser():
    p = argparse.ArgumentParser(description="YT V1: public data discovery and local analytics")
    p.add_argument("--db", help="SQLite path; put this option before the command")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="Initialize real database without an API key")
    sub.add_parser("demo", help="Seed synthetic data; defaults to data/demo.sqlite")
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
    sub.add_parser("prune", help="Delete observations/metadata older than 30 days")
    a = sub.add_parser("analyze", help="Validate in Pandas and show a ranking")
    a.add_argument(
        "--sort",
        choices=[
            "avg_views_per_hour",
            "interval_views_per_hour",
            "views_to_subscriber_ratio",
            "engagement_pct",
            "channel_relative_performance",
            "view_count",
        ],
        default="avg_views_per_hour",
    )
    a.add_argument("--limit", type=bounded(1, 1000), default=20)
    a.add_argument("--include-baseline", action="store_true", help="Also show supplemental uploads")
    a.add_argument("--csv", help="Optional local CSV export (delete/refresh within 30 days)")
    return p


def main():
    load_dotenv()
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
    if args.command == "discover" and args.category and not args.category.isdigit():
        p.error("--category must be a numeric YouTube category ID; run 'yt categories'.")
    if args.command == "discover" and (len(args.region) != 2 or not args.region.isalpha()):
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
        conn = connect(db_path)
        if args.command in ("init", "prune"):
            print(f"Database ready; expired API data pruned: {db_path}")
        elif args.command == "demo":
            print(f"Seeded {seed(conn)} SYNTHETIC videos in {db_path}")
            print(f"Next: yt --db {db_path} analyze")
        elif args.command == "discover":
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
            )
            print(
                f"{count} unique discovery IDs; {total} available videos saved including baselines."
            )
            for warning in warnings:
                print(f"Warning: {warning}")
        elif args.command == "refresh":
            print(f"Refreshed {refresh(client, conn)} available videos.")
        elif args.command == "analyze":
            df = load_metrics(conn)
            print("Validation:", json.dumps(validate(df), indent=2))
            if df.empty:
                print("No data yet. Run 'yt demo' or 'yt discover --query space'.")
                return
            results = df if args.include_baseline else df[df.discovered == 1]
            results = results.sort_values(args.sort, ascending=False, na_position="last")
            columns = list(
                dict.fromkeys(
                    ["id", "title", "channel_title", "view_count", args.sort, "baseline_peer_count"]
                )
            )
            print(
                "\nLocal derived metrics; not YouTube-published analytics. NaN means unavailable."
            )
            print(results[columns].head(args.limit).to_string(index=False, float_format="%.2f"))
            if args.csv:
                target = Path(args.csv)
                target.parent.mkdir(parents=True, exist_ok=True)
                results.to_csv(target, index=False)
                print(
                    f"Exported {len(results)} rows to {target}. Delete/refresh this export within 30 days."
                )
        if client:
            print("API request attempts this run:", dict(client.calls))
    except (APIError, sqlite3.Error, OSError, ValueError) as exc:
        p.exit(1, f"Error: {exc}\n")
    finally:
        if conn:
            conn.close()
