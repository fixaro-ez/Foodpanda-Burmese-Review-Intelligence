"""Backfill Foodpanda restaurant metadata and reviews from scraper JSON."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pymongo import ASCENDING, DESCENDING, MongoClient, UpdateOne

from .mongo_config import MONGO_URI

DB_NAME = "feedback_analytics"
CONTENTS_COLLECTION = "contents"
FEEDBACKS_COLLECTION = "feedbacks"


def connect_to_mongo() -> MongoClient:
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    client.admin.command("ping")
    return client


def parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if value:
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def _branch_key(item: dict[str, Any]) -> str:
    diagnostics = item.get("review_diagnostics") or {}
    key = (
        item.get("platform_entity_key")
        or item.get("vendor_code")
        or diagnostics.get("vendor_code")
        or item.get("source_content_id")
    )
    return str(key or "").strip()


def ingest_json_file(db: Any, filepath: str | Path) -> tuple[int, int] | None:
    """Idempotently upsert one Foodpanda scraper export."""
    path = Path(filepath)
    if not path.is_file():
        print(f"[ERROR] File not found: {path}")
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("JSON root must be an array")

    content_ops: list[UpdateOne] = []
    feedback_ops: list[UpdateOne] = []
    now = datetime.now(timezone.utc)
    for item in data:
        if not isinstance(item, dict):
            continue
        source = str(item.get("source_type") or "foodpanda").lower()
        if source not in {"foodpanda", "platform"}:
            raise ValueError("Only Foodpanda backfills are supported")
        key = _branch_key(item)
        if not key:
            raise ValueError("Foodpanda record is missing a vendor code")
        content_id = str(item.get("source_content_id") or f"fp_shop_{key}")
        canonical_url = item.get("canonical_url") or item.get("url")
        metadata = {
            "source_type": "foodpanda",
            "entity_name": item.get("entity_name", ""),
            "platform_entity_key": key,
            "vendor_code": key,
            "canonical_url": canonical_url,
            "overall_rating": item.get("overall_rating"),
            "review_diagnostics": item.get("review_diagnostics") or {},
            "last_updated_at": parse_timestamp(item.get("last_updated_at")),
            "ingested_at": now,
        }
        content_ops.append(UpdateOne({"_id": content_id}, {"$set": metadata}, upsert=True))

        for review in item.get("feedbacks", []):
            review_id = review.get("id") or review.get("source_feedback_id")
            if not review_id:
                continue
            review_doc = {
                "content_id": content_id,
                "entity_name": item.get("entity_name", ""),
                "source_type": "foodpanda",
                "platform_entity_key": key,
                "vendor_code": key,
                "author": review.get("author", "Unknown"),
                "raw_text": review.get("text") or review.get("raw_text", ""),
                "feedback_date": parse_timestamp(
                    review.get("timestamp") or review.get("feedback_date")
                ),
                "scraped_at": now,
            }
            if review.get("rating") is not None:
                review_doc["rating"] = review["rating"]
            feedback_ops.append(
                UpdateOne({"_id": review_id}, {"$set": review_doc}, upsert=True)
            )

    if content_ops:
        db[CONTENTS_COLLECTION].bulk_write(content_ops, ordered=False)
    if feedback_ops:
        db[FEEDBACKS_COLLECTION].bulk_write(feedback_ops, ordered=False)
    return len(content_ops), len(feedback_ops)


def create_indexes(db: Any) -> None:
    db[CONTENTS_COLLECTION].create_index("platform_entity_key", unique=True)
    db[CONTENTS_COLLECTION].create_index("canonical_url")
    db[FEEDBACKS_COLLECTION].create_index("content_id")
    db[FEEDBACKS_COLLECTION].create_index("platform_entity_key")
    db[FEEDBACKS_COLLECTION].create_index(
        [("platform_entity_key", ASCENDING), ("feedback_date", DESCENDING)]
    )


def show_summary(db: Any) -> None:
    print(f"Branches: {db[CONTENTS_COLLECTION].count_documents({})}")
    print(f"Reviews: {db[FEEDBACKS_COLLECTION].count_documents({})}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Foodpanda scraper JSON")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    client = connect_to_mongo()
    try:
        db = client[DB_NAME]
        create_indexes(db)
        for path in args.files:
            counts = ingest_json_file(db, path)
            if counts:
                print(f"{path}: {counts[0]} branches, {counts[1]} reviews")
        show_summary(db)
    finally:
        client.close()


if __name__ == "__main__":
    main()
