#!/usr/bin/env python3
"""
Entry point for fb-rental-tracker-standalone.

Usage:
  python run.py              # scrape last 24h (from config)
  python run.py --hours 48   # custom look-back window
  python run.py --analyze-only  # skip scraping, re-analyze existing raw_posts.json
  python run.py --score-only    # skip scraping + analysis, re-score existing extracted_posts.json
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

CONFIG_PATH    = Path("config.json")
RAW_PATH       = Path("raw_posts.json")
EXTRACTED_PATH = Path("extracted_posts.json")
ANALYZED_PATH  = Path("analyzed_posts.json")
EXISTING_PATH  = Path("existing_data.json")
EXCEL_PATH     = Path("listings.xlsx")


def _load_config() -> dict:
    if not CONFIG_PATH.exists():
        print("ERROR: config.json not found.")
        print("Copy config.example.json to config.json and fill in your preferences.")
        sys.exit(1)
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def _print_summary(cfg: dict):
    if not ANALYZED_PATH.exists():
        return
    posts = json.loads(ANALYZED_PATH.read_text(encoding="utf-8"))
    raw_count      = len(json.loads(RAW_PATH.read_text())) if RAW_PATH.exists() else "?"
    broker_counts  = {"Likely": 0, "Suspected": 0, "Doubt": 0}
    for p in posts:
        f = p.get("broker_flag", "None")
        if f in broker_counts:
            broker_counts[f] += 1
    broker_total = sum(broker_counts.values())
    top_score    = posts[0]["match_score"] if posts else 0

    print()
    print("-" * 50)
    print("  FB Rentals -- Run complete")
    print("-" * 50)
    print(f"  Posts scraped (raw):   {raw_count}")
    print(f"  After filters:         {len(posts)}")
    print(f"  Broker-flagged:        {broker_total}"
          f"   (Likely: {broker_counts['Likely']} | "
          f"Suspected: {broker_counts['Suspected']} | "
          f"Doubt: {broker_counts['Doubt']})")
    print(f"  Top match score:       {top_score}")
    print(f"  Output: {EXCEL_PATH}")
    print("-" * 50)

    top3 = posts[:3]
    if top3:
        print("Top listings:")
        for i, p in enumerate(top3, 1):
            society  = p.get("society_name") or p.get("area_locality") or "Unknown"
            area     = p.get("area_locality", "")
            label    = f"{society}, {area}".strip(", ")
            rent     = p.get("total_monthly", 0)
            room     = p.get("room_type", "")
            flag     = p.get("broker_flag", "None")
            flag_str = f" - {flag} broker" if flag != "None" else ""
            print(f"  {i}. [{p['match_score']}] {label} - Rs{rent:,}/mo - {room}{flag_str}")
    print("-" * 50)
    print()
    print("Open listings.xlsx to review.")
    print("Use the Feedback column to correct broker flags — edit prompts/extractor.md to tune extraction.")


def main():
    parser = argparse.ArgumentParser(description="FB Rental Tracker")
    parser.add_argument("--hours",        type=int, default=None,  help="Hours to look back (overrides config)")
    parser.add_argument("--analyze-only", action="store_true",     help="Skip scraping; re-analyze raw_posts.json")
    parser.add_argument("--score-only",   action="store_true",     help="Skip scraping + analysis; re-score extracted_posts.json")
    parser.add_argument("--config",       default="config.json",   help="Path to config.json")
    args = parser.parse_args()

    cfg   = _load_config()
    hours = args.hours or cfg.get("time_window_hours", 24)

    # ── Step 1: Export existing Excel annotations ─────────────────────────────
    if EXCEL_PATH.exists() and not args.score_only and not args.analyze_only:
        print("Exporting existing Excel annotations...")
        from excel import export_feedback
        export_feedback(EXCEL_PATH, EXISTING_PATH)

    # ── Step 2: Scrape ────────────────────────────────────────────────────────
    if not args.analyze_only and not args.score_only:
        print(f"\nScraping last {hours}h from {len(cfg['group_urls'])} group(s)...")
        from scrape import scrape
        mcp_cmd = cfg.get("mcp_command", ["npx", "@nickytonline/chrome-devtools-mcp"])
        posts   = asyncio.run(scrape(cfg["group_urls"], hours, mcp_cmd))

        if len(posts) < 3:
            print("\nToo few posts found. Running selector discovery...")
            import subprocess
            result = subprocess.run([sys.executable, "bootstrap_selectors.py", "--config", args.config])
            if result.returncode != 0:
                print("Selector discovery failed. Check Chrome is open and you are logged into Facebook.")
                sys.exit(1)
            # Retry scrape with new selectors
            posts = asyncio.run(scrape(cfg["group_urls"], hours, mcp_cmd))
            if len(posts) < 3:
                print("Still no posts after selector rediscovery. Exiting.")
                sys.exit(1)

    # ── Step 3: Extract fields with Kimi K2 ──────────────────────────────────
    if not args.score_only:
        if not RAW_PATH.exists():
            print("ERROR: raw_posts.json not found. Run without --analyze-only first.")
            sys.exit(1)
        print("\nExtracting fields with Kimi K2...")
        from analyze import extract_all
        extract_all(cfg)

    # ── Step 4: Score and broker-detect ──────────────────────────────────────
    if not EXTRACTED_PATH.exists():
        print("ERROR: extracted_posts.json not found.")
        sys.exit(1)
    print("\nScoring and detecting brokers...")
    from score import score_all
    score_all(cfg)

    # ── Step 5: Generate Excel ────────────────────────────────────────────────
    if not ANALYZED_PATH.exists():
        print("ERROR: analyzed_posts.json not found.")
        sys.exit(1)
    print("\nGenerating Excel...")
    from excel import generate
    generate(ANALYZED_PATH, EXISTING_PATH, EXCEL_PATH)

    _print_summary(cfg)


if __name__ == "__main__":
    main()
