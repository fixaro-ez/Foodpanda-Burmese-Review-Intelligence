"""Foodpanda-only scraper CLI."""

from __future__ import annotations

import argparse
import sys

from playwright.sync_api import sync_playwright

from ._config import (
    FOODPANDA_BROWSER_LOCALE,
    FOODPANDA_BROWSER_TIMEZONE,
    FOODPANDA_BROWSER_USER_AGENT,
)
from .foodpanda import scrape_foodpanda_reviews, scrape_foodpanda_reviews_api
from .lifecycle import get_db, save_session_data_to_mongo, show_tracking_status_db
from .storage import session_data

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass


def run_foodpanda_scrape(
    target_url: str, entity_name: str, max_reviews: int = 100,
    headless: bool = False,
) -> dict:
    session_data.clear()
    client, db = get_db()
    try:
        try:
            result = scrape_foodpanda_reviews_api(
                target_url, entity_name, max_reviews=max_reviews
            )
        except Exception as api_exc:
            print(f"[WARN] Structured review API failed; using browser fallback: {api_exc}")
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=headless)
                context = browser.new_context(
                    user_agent=FOODPANDA_BROWSER_USER_AGENT,
                    locale=FOODPANDA_BROWSER_LOCALE,
                    timezone_id=FOODPANDA_BROWSER_TIMEZONE,
                    viewport={"width": 1440, "height": 1000},
                    extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
                )
                try:
                    result = scrape_foodpanda_reviews(
                        context.new_page(), target_url, entity_name,
                        max_reviews=max_reviews,
                    )
                finally:
                    context.close()
                    browser.close()
        mongo_stats = save_session_data_to_mongo(db)
        return {"reviews_scraped": len(result.get("feedbacks", [])), **mongo_stats}
    finally:
        session_data.clear()
        client.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Scrape Foodpanda restaurant reviews into MongoDB."
    )
    parser.add_argument("--source", choices=("foodpanda",), default="foodpanda")
    parser.add_argument("--url", help="Foodpanda restaurant URL")
    parser.add_argument("--entity", default="", help="Branch display name")
    parser.add_argument("--max-reviews", type=int, default=100, choices=range(1, 501), metavar="1-500")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--status", action="store_true", help="Show Foodpanda ingestion status")
    args = parser.parse_args()

    if args.status:
        client, db = get_db()
        try:
            show_tracking_status_db(db)
        finally:
            client.close()
        return
    if not args.url:
        parser.error("--url is required")
    result = run_foodpanda_scrape(
        args.url, args.entity, max_reviews=args.max_reviews,
        headless=args.headless,
    )
    print(f"Saved {result['reviews_scraped']} reviews for {args.entity or 'branch'}.")


if __name__ == "__main__":
    main()
