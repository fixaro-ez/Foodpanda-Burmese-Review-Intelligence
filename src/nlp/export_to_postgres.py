"""Export review-only ABSA output from MongoDB to PostgreSQL."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import psycopg2
import psycopg2.extras
from pymongo import MongoClient

from burmese_absa.mongo_config import MONGO_URI

DB_NAME = "feedback_analytics"
OUTPUT_FEEDBACKS = "absa_processed_feedbacks"
REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_env(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def postgres_connection():
    _load_env(REPO_ROOT / ".env")
    _load_env(REPO_ROOT / "backend" / ".env")
    return psycopg2.connect(
        host=os.environ["PG_HOST"], port=int(os.getenv("PG_PORT", "6543")),
        user=os.environ["PG_USER"], password=os.environ["PG_PASSWORD"],
        dbname=os.getenv("PG_DBNAME", "postgres"), sslmode="require",
    )


def _branch_key(doc: dict[str, Any]) -> str:
    diagnostics = doc.get("review_diagnostics") or {}
    key = (
        doc.get("platform_entity_key") or doc.get("vendor_code")
        or diagnostics.get("vendor_code")
    )
    if not key:
        raise ValueError(
            f"Feedback {doc.get('feedback_id', doc.get('_id'))} has no Foodpanda vendor code"
        )
    return str(key).strip().casefold()


def export_dim_entities(db, cursor, dry_run: bool = False) -> int:
    branches: dict[str, dict[str, Any]] = {}
    for doc in db[OUTPUT_FEEDBACKS].find({}):
        key = _branch_key(doc)
        branches.setdefault(key, {
            "entity_name": str(doc.get("entity_name") or key).strip(),
            "metadata": {"vendor_code": key},
        })
    if dry_run:
        print(f"[dim_entities] Would upsert {len(branches)} Foodpanda branches")
        return len(branches)
    if branches:
        psycopg2.extras.execute_values(
            cursor,
            """
            INSERT INTO dim_entities (
                entity_name, platform, platform_entity_key, platform_metadata
            ) VALUES %s
            ON CONFLICT (platform, platform_entity_key)
                WHERE platform_entity_key IS NOT NULL
            DO UPDATE
            SET entity_name = EXCLUDED.entity_name,
                platform_metadata = COALESCE(dim_entities.platform_metadata, '{}'::jsonb)
                    || EXCLUDED.platform_metadata
            """,
            [
                (branch["entity_name"], key, json.dumps(branch["metadata"]))
                for key, branch in branches.items()
            ],
            template="(%s, 'foodpanda', %s, %s::jsonb)",
            page_size=500,
        )
    return len(branches)


def _entity_ids(cursor, keys: set[str]) -> dict[str, int]:
    """Resolve every branch in one round trip instead of one query per review."""
    if not keys:
        return {}
    cursor.execute(
        "SELECT platform_entity_key, entity_id FROM dim_entities "
        "WHERE platform = 'foodpanda' AND platform_entity_key = ANY(%s)",
        (list(keys),),
    )
    resolved = {str(key): int(entity_id) for key, entity_id in cursor.fetchall()}
    missing = sorted(keys - resolved.keys())
    if missing:
        raise RuntimeError(
            "Foodpanda branch entities were not exported: " + ", ".join(missing)
        )
    return resolved


def export_fact_reviews(db, cursor, dry_run: bool = False) -> int:
    docs = list(db[OUTPUT_FEEDBACKS].find({}))
    rows: list[tuple[Any, ...]] = []
    feedback_ids: list[str] = []
    branch_keys = {_branch_key(doc) for doc in docs}
    entity_ids = {} if dry_run else _entity_ids(cursor, branch_keys)
    for doc in docs:
        feedback_id = str(doc.get("feedback_id") or doc["_id"])
        feedback_ids.append(feedback_id)
        key = _branch_key(doc)
        entity_id = None if dry_run else entity_ids[key]
        common = (
            feedback_id, entity_id, doc.get("feedback_timestamp"), doc.get("raw_text")
        )
        aspect_sentiments = doc.get("aspect_sentiments") or []
        if not aspect_sentiments:
            rows.append((*common, "no_aspect", None, None))
        else:
            for item in aspect_sentiments:
                rows.append((
                    *common, item.get("aspect"), item.get("sentiment"),
                    item.get("confidence"),
                ))
    if dry_run:
        print(f"[fact_review_absa_results] Would replace {len(rows)} observation rows")
        return len(rows)
    if feedback_ids:
        cursor.execute(
            "DELETE FROM fact_review_absa_results WHERE feedback_id = ANY(%s)",
            (feedback_ids,),
        )
    if rows:
        psycopg2.extras.execute_values(
            cursor,
            """
            INSERT INTO fact_review_absa_results (
                feedback_id, entity_id, feedback_timestamp, raw_text,
                aspect_category, sentiment_label, confidence_score
            ) VALUES %s
            """,
            rows,
            page_size=1000,
        )
    return len(rows)


def export_all(db, connection, dry_run: bool = False) -> dict[str, int]:
    with connection.cursor() as cursor:
        branches = export_dim_entities(db, cursor, dry_run=dry_run)
        observations = export_fact_reviews(db, cursor, dry_run=dry_run)
    if dry_run:
        connection.rollback()
    else:
        connection.commit()
    return {"dim_entities": branches, "fact_review_absa_results": observations}


def show_status(connection) -> None:
    with connection.cursor() as cursor:
        for table in ("dim_entities", "fact_review_absa_results"):
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            print(f"{table}: {cursor.fetchone()[0]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    mongo = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    mongo.admin.command("ping")
    connection = postgres_connection()
    try:
        if args.status:
            show_status(connection)
        else:
            print(json.dumps(export_all(mongo[DB_NAME], connection, args.dry_run), indent=2))
    finally:
        connection.close()
        mongo.close()


if __name__ == "__main__":
    main()
