"""Reconcile Foodpanda facts to stable vendor-code branch identities.

Apply ``20260809_prepare_foodpanda_branch_identity.sql`` first. Dry-run is the
default; mutation requires ``--confirm RECONCILE_BRANCHES``. The command aborts
without changes when any PostgreSQL feedback row cannot be mapped unambiguously.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

from pymongo import MongoClient, UpdateOne

try:
    import psycopg2
    from psycopg2.extras import execute_values
except ImportError as exc:  # pragma: no cover
    raise SystemExit("psycopg2 is required; install backend requirements first") from exc


REPO_ROOT = Path(__file__).resolve().parents[1]
DATABASE = "feedback_analytics"
COLLECTIONS = ("feedbacks", "cleaned_feedbacks", "absa_processed_feedbacks")
VENDOR_RE = re.compile(r"^[a-z0-9]{4,}$", re.I)


def _load_env(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _pg_dsn() -> str:
    if os.getenv("POSTGRES_DSN"):
        return os.environ["POSTGRES_DSN"]
    keys = ("PG_HOST", "PG_PORT", "PG_USER", "PG_PASSWORD", "PG_DBNAME")
    missing = [key for key in keys if not os.getenv(key)]
    if missing:
        raise SystemExit(f"Missing PostgreSQL settings: {', '.join(missing)}")
    user = quote(os.environ["PG_USER"], safe="")
    password = quote(os.environ["PG_PASSWORD"], safe="")
    database = quote(os.environ["PG_DBNAME"], safe="")
    return (
        f"postgresql://{user}:{password}"
        f"@{os.environ['PG_HOST']}:{os.environ['PG_PORT']}/{database}"
    )


def _vendor_from_url(value: str | None) -> str | None:
    if not value:
        return None
    segments = [segment for segment in urlparse(value).path.split("/") if segment]
    try:
        restaurant_index = next(
            index for index, segment in enumerate(segments)
            if segment.casefold() == "restaurant"
        )
        candidate = segments[restaurant_index + 1].strip().casefold()
    except (StopIteration, IndexError):
        return None
    return candidate if VENDOR_RE.fullmatch(candidate) else None


def _branch_key(doc: dict[str, Any]) -> str | None:
    diagnostics = doc.get("review_diagnostics") or {}
    values = (
        doc.get("platform_entity_key"),
        doc.get("vendor_code"),
        diagnostics.get("vendor_code"),
    )
    for value in values:
        if value:
            return str(value).strip().casefold()
    for value in (
        doc.get("canonical_url"),
        doc.get("page_url"),
        diagnostics.get("canonical_url"),
    ):
        result = _vendor_from_url(value)
        if result:
            return result
    return None


def _feedback_id(doc: dict[str, Any]) -> str:
    return str(doc.get("feedback_id") or doc.get("_id") or "")


def _normalized_entity_name(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()


def _content_keys_by_entity_name(db) -> dict[str, set[str]]:
    """Return stable keys found in restaurant metadata, grouped by display name.

    Older Foodpanda review documents predate vendor-code propagation and only
    carry ``entity_name``. A name is safe as a reconciliation fallback only
    when the raw ``contents`` metadata resolves that name to exactly one key.
    """
    if "contents" not in db.list_collection_names():
        return {}
    projection = {
        "entity_name": 1, "display_name": 1, "platform_entity_key": 1,
        "vendor_code": 1, "canonical_url": 1, "page_url": 1,
        "review_diagnostics": 1,
    }
    keys_by_name: dict[str, set[str]] = defaultdict(set)
    for doc in db.contents.find({}, projection):
        key = _branch_key(doc)
        name = _normalized_entity_name(
            doc.get("entity_name") or doc.get("display_name")
        )
        if key and name:
            keys_by_name[name].add(key)
    return keys_by_name


def _mongo_feedback_map(db) -> tuple[dict[str, tuple[str, str]], list[str]]:
    mapping: dict[str, tuple[str, str]] = {}
    conflicts: list[str] = []
    content_keys_by_name = _content_keys_by_entity_name(db)
    # Processed output is authoritative, with raw feedbacks filling metadata gaps.
    for collection_name in reversed(COLLECTIONS):
        if collection_name not in db.list_collection_names():
            continue
        projection = {
            "_id": 1, "feedback_id": 1, "entity_name": 1, "platform_entity_key": 1,
            "vendor_code": 1, "canonical_url": 1, "page_url": 1,
            "review_diagnostics": 1, "source_type": 1,
        }
        for doc in db[collection_name].find({}, projection):
            if str(doc.get("source_type", "foodpanda")).casefold() != "foodpanda":
                continue
            feedback_id = _feedback_id(doc)
            key = _branch_key(doc)
            display_name = str(doc.get("entity_name") or "").strip()
            if not key:
                legacy_keys = content_keys_by_name.get(
                    _normalized_entity_name(display_name), set()
                )
                if len(legacy_keys) == 1:
                    key = next(iter(legacy_keys))
            if not feedback_id or not key:
                continue
            value = (key, display_name or key)
            existing = mapping.get(feedback_id)
            if existing and existing[0] != key:
                conflicts.append(feedback_id)
            mapping[feedback_id] = value
    return mapping, sorted(set(conflicts))


def _load_fact_rows(cursor) -> list[tuple[str, int, str]]:
    cursor.execute(
        """
        SELECT DISTINCT fra.feedback_id, fra.entity_id, de.entity_name
        FROM fact_review_absa_results fra
        JOIN dim_entities de ON de.entity_id = fra.entity_id
        WHERE de.platform = 'foodpanda'
        ORDER BY fra.feedback_id
        """
    )
    return [(str(row[0]), int(row[1]), str(row[2])) for row in cursor.fetchall()]


def reconcile(confirm: bool) -> dict[str, Any]:
    mongo_uri = os.getenv("MONGO_URI", "mongodb://localhost:27017")
    mongo = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
    mongo.admin.command("ping")
    db = mongo[DATABASE]
    feedback_map, conflicts = _mongo_feedback_map(db)

    with psycopg2.connect(_pg_dsn()) as conn, conn.cursor() as cursor:
        fact_rows = _load_fact_rows(cursor)
        unresolved = [feedback_id for feedback_id, _, _ in fact_rows if feedback_id not in feedback_map]
        if conflicts or unresolved:
            report = {
                "status": "blocked",
                "ambiguous_mongo_feedback_ids": conflicts,
                "unresolved_postgres_feedback_ids": unresolved,
            }
            print(json.dumps(report, indent=2))
            raise SystemExit("Reconciliation blocked; no database changes were made")

        keys_by_old_entity: dict[int, set[str]] = defaultdict(set)
        name_by_key: dict[str, str] = {}
        feedbacks_by_key: dict[str, list[str]] = defaultdict(list)
        old_entity_by_key: dict[str, set[int]] = defaultdict(set)
        for feedback_id, old_entity_id, old_name in fact_rows:
            key, display_name = feedback_map[feedback_id]
            keys_by_old_entity[old_entity_id].add(key)
            name_by_key.setdefault(key, display_name or old_name)
            feedbacks_by_key[key].append(feedback_id)
            old_entity_by_key[key].add(old_entity_id)

        report: dict[str, Any] = {
            "status": "ready" if confirm else "dry-run",
            "fact_feedback_count": len(fact_rows),
            "branch_count": len(feedbacks_by_key),
            "split_entities": {
                str(entity_id): sorted(keys)
                for entity_id, keys in keys_by_old_entity.items() if len(keys) > 1
            },
            "unresolved_postgres_feedback_ids": [],
        }
        if not confirm:
            conn.rollback()
            mongo.close()
            return report

        cursor.execute("SELECT to_regclass('public.bridge_brand_branches')")
        bridge_table = (
            "bridge_brand_branches"
            if cursor.fetchone()[0]
            else "bridge_brand_foodpanda_shops"
        )
        target_entity_by_key: dict[str, int] = {}
        for key, feedback_ids in sorted(feedbacks_by_key.items()):
            cursor.execute(
                "SELECT entity_id FROM dim_entities WHERE platform = 'foodpanda' AND platform_entity_key = %s",
                (key,),
            )
            existing = cursor.fetchone()
            if existing:
                target_id = int(existing[0])
            else:
                source_ids = old_entity_by_key[key]
                reusable = next(
                    (
                        entity_id for entity_id in source_ids
                        if len(keys_by_old_entity[entity_id]) == 1
                    ),
                    None,
                )
                if reusable is not None:
                    cursor.execute(
                        "UPDATE dim_entities SET entity_name = %s, platform_entity_key = %s WHERE entity_id = %s",
                        (name_by_key[key], key, reusable),
                    )
                    target_id = reusable
                else:
                    cursor.execute(
                        """
                        INSERT INTO dim_entities (entity_name, platform, platform_entity_key, platform_metadata)
                        VALUES (%s, 'foodpanda', %s, jsonb_build_object('vendor_code', %s))
                        RETURNING entity_id
                        """,
                        (name_by_key[key], key, key),
                    )
                    target_id = int(cursor.fetchone()[0])
            target_entity_by_key[key] = target_id

            source_ids = sorted(old_entity_by_key[key])
            cursor.execute(
                f"SELECT DISTINCT brand_id FROM {bridge_table} WHERE entity_id = ANY(%s)",
                (source_ids,),
            )
            brand_ids = [int(row[0]) for row in cursor.fetchall()]
            if len(brand_ids) > 1:
                raise RuntimeError(f"Conflicting brand mappings for vendor {key}: {brand_ids}")
            if brand_ids:
                cursor.execute(
                    """
                    INSERT INTO bridge_brand_branches (brand_id, entity_id)
                    VALUES (%s, %s) ON CONFLICT (entity_id) DO NOTHING
                    """,
                    (brand_ids[0], target_id),
                )

            cursor.execute(
                "UPDATE fact_review_absa_results SET entity_id = %s WHERE feedback_id = ANY(%s)",
                (target_id, feedback_ids),
            )

        stale_source_ids = sorted(
            set(keys_by_old_entity) - set(target_entity_by_key.values())
        )
        if stale_source_ids:
            cursor.execute(
                "SELECT COUNT(*) FROM fact_review_absa_results WHERE entity_id = ANY(%s)",
                (stale_source_ids,),
            )
            if int(cursor.fetchone()[0]) != 0:
                raise RuntimeError("Reconciliation left facts on collapsed source entities")
            cursor.execute(
                "DELETE FROM bridge_brand_branches WHERE entity_id = ANY(%s)",
                (stale_source_ids,),
            )
            cursor.execute(
                "DELETE FROM bridge_brand_foodpanda_shops WHERE entity_id = ANY(%s)",
                (stale_source_ids,),
            )
            cursor.execute(
                "DELETE FROM dim_entities WHERE entity_id = ANY(%s)",
                (stale_source_ids,),
            )

        conn.commit()

    updates_by_collection: dict[str, int] = {}
    for collection_name in COLLECTIONS:
        if collection_name not in db.list_collection_names():
            continue
        operations = []
        for feedback_id, (key, _name) in feedback_map.items():
            operations.append(UpdateOne(
                {"$or": [{"_id": feedback_id}, {"feedback_id": feedback_id}]},
                {"$set": {"platform_entity_key": key, "vendor_code": key}},
            ))
        result = db[collection_name].bulk_write(operations, ordered=False) if operations else None
        updates_by_collection[collection_name] = result.modified_count if result else 0
    mongo.close()
    report["status"] = "completed"
    report["removed_collapsed_entity_ids"] = stale_source_ids
    report["mongo_documents_updated"] = updates_by_collection
    return report


def main() -> int:
    _load_env(REPO_ROOT / ".env")
    _load_env(REPO_ROOT / "backend" / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", metavar="TOKEN")
    args = parser.parse_args()
    if args.confirm and args.confirm != "RECONCILE_BRANCHES":
        parser.error("--confirm must be exactly RECONCILE_BRANCHES")
    print(json.dumps(reconcile(confirm=bool(args.confirm)), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
