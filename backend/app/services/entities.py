from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from pymongo import MongoClient, ReplaceOne
from pymongo.errors import PyMongoError

from ..config import settings
from ..database import get_pool
from ..models.entities import DeleteEntityResponse, Entity

logger = logging.getLogger(__name__)

MONGO_DB_NAME = "feedback_analytics"
BRANCH_COLLECTIONS = (
    "contents",
    "feedbacks",
    "cleaned_feedbacks",
    "absa_processed_feedbacks",
)


class EntityNotFoundError(LookupError):
    pass


class EntityDeletionConflictError(RuntimeError):
    pass


class EntityDeletionConfirmationError(ValueError):
    pass


class EntityDeletionUnavailableError(RuntimeError):
    pass


class EntityDeletionError(RuntimeError):
    pass


async def get_all_entities() -> list[Entity]:
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT e.entity_id, e.entity_name, e.platform, e.platform_entity_key, "
            "e.platform_metadata, b.brand_id, b.brand_name "
            "FROM dim_entities e "
            "LEFT JOIN bridge_brand_branches bridge ON bridge.entity_id = e.entity_id "
            "LEFT JOIN dim_brands b ON b.brand_id = bridge.brand_id "
            "WHERE e.platform = 'foodpanda' "
            "ORDER BY e.entity_name"
        )
    return [
        Entity(
            entity_id=r["entity_id"],
            entity_name=r["entity_name"],
            platform=r["platform"],
            platform_entity_key=r["platform_entity_key"],
            platform_metadata=json.loads(r["platform_metadata"]) if r["platform_metadata"] else None,
            brand_id=r["brand_id"],
            brand_name=r["brand_name"],
        )
        for r in rows
    ]


async def get_entity_by_id(entity_id: int) -> Entity | None:
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT e.entity_id, e.entity_name, e.platform, e.platform_entity_key, "
            "e.platform_metadata, b.brand_id, b.brand_name "
            "FROM dim_entities e "
            "LEFT JOIN bridge_brand_branches bridge ON bridge.entity_id = e.entity_id "
            "LEFT JOIN dim_brands b ON b.brand_id = bridge.brand_id "
            "WHERE e.entity_id = $1 AND e.platform = 'foodpanda'",
            entity_id,
        )
    if row is None:
        return None
    return Entity(
        entity_id=row["entity_id"],
        entity_name=row["entity_name"],
        platform=row["platform"],
        platform_entity_key=row["platform_entity_key"],
        platform_metadata=json.loads(row["platform_metadata"]) if row["platform_metadata"] else None,
        brand_id=row["brand_id"],
        brand_name=row["brand_name"],
    )


def _branch_document_filter(platform_entity_key: str) -> dict[str, Any]:
    return {
        "$or": [
            {"platform_entity_key": platform_entity_key},
            {"vendor_code": platform_entity_key},
            {"diagnostics.vendor_code": platform_entity_key},
            {"review_diagnostics.vendor_code": platform_entity_key},
            {"_id": f"fp_shop_{platform_entity_key}"},
            {"content_id": f"fp_shop_{platform_entity_key}"},
        ]
    }


def _restore_snapshot_with_database(
    database: Any,
    snapshot: dict[str, list[dict[str, Any]]],
) -> None:
    for collection_name, documents in snapshot.items():
        if not documents:
            continue
        database[collection_name].bulk_write(
            [
                ReplaceOne({"_id": document["_id"]}, document, upsert=True)
                for document in documents
            ],
            ordered=False,
        )


def _snapshot_and_purge_mongo_branch(
    platform_entity_key: str,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, int]]:
    client = MongoClient(
        settings.MONGO_URI,
        serverSelectionTimeoutMS=5000,
        connectTimeoutMS=3000,
        socketTimeoutMS=30000,
        retryReads=True,
        retryWrites=True,
    )
    snapshot: dict[str, list[dict[str, Any]]] = {}
    deleted: dict[str, int] = {}
    try:
        client.admin.command("ping")
        database = client[MONGO_DB_NAME]
        document_filter = _branch_document_filter(platform_entity_key)
        for collection_name in BRANCH_COLLECTIONS:
            snapshot[collection_name] = list(
                database[collection_name].find(document_filter)
            )
        try:
            for collection_name in BRANCH_COLLECTIONS:
                result = database[collection_name].delete_many(document_filter)
                deleted[collection_name] = int(result.deleted_count)
        except Exception:
            _restore_snapshot_with_database(database, snapshot)
            raise
        return snapshot, deleted
    finally:
        client.close()


def _restore_mongo_branch_snapshot(
    snapshot: dict[str, list[dict[str, Any]]],
) -> None:
    client = MongoClient(
        settings.MONGO_URI,
        serverSelectionTimeoutMS=5000,
        connectTimeoutMS=3000,
        socketTimeoutMS=30000,
        retryReads=True,
        retryWrites=True,
    )
    try:
        client.admin.command("ping")
        _restore_snapshot_with_database(client[MONGO_DB_NAME], snapshot)
    finally:
        client.close()


def _command_count(command_status: str) -> int:
    try:
        return int(command_status.rsplit(" ", 1)[-1])
    except (TypeError, ValueError):
        return 0


async def delete_entity(
    entity_id: int,
    *,
    confirmation: str,
    user_id: str,
) -> DeleteEntityResponse:
    pool = await get_pool()
    snapshot: dict[str, list[dict[str, Any]]] | None = None
    deleted_documents: dict[str, int] = {}
    started = time.perf_counter()

    async with pool.acquire() as conn:
        try:
            async with conn.transaction():
                await conn.execute("SET LOCAL lock_timeout = '5s'")
                await conn.execute("SET LOCAL statement_timeout = '30s'")
                entity = await conn.fetchrow(
                    "SELECT entity_id, entity_name, platform_entity_key "
                    "FROM dim_entities "
                    "WHERE entity_id = $1 AND platform = 'foodpanda' "
                    "FOR UPDATE",
                    entity_id,
                )
                if entity is None:
                    raise EntityNotFoundError("Branch not found")
                if confirmation.strip() != entity["entity_name"]:
                    raise EntityDeletionConfirmationError(
                        "Type the exact branch name to confirm deletion."
                    )

                pipeline_active = await conn.fetchval(
                    "SELECT EXISTS ("
                    "  SELECT 1 FROM etl_runs WHERE status = 'running'"
                    ")"
                )
                if pipeline_active:
                    raise EntityDeletionConflictError(
                        "A scrape or review pipeline is running. Wait for it to finish "
                        "before deleting this branch."
                    )

                try:
                    snapshot, deleted_documents = await asyncio.to_thread(
                        _snapshot_and_purge_mongo_branch,
                        entity["platform_entity_key"],
                    )
                except PyMongoError as exc:
                    raise EntityDeletionUnavailableError(
                        "MongoDB is unavailable, so the branch was not deleted."
                    ) from exc

                bridge_status = await conn.execute(
                    "DELETE FROM bridge_brand_branches WHERE entity_id = $1",
                    entity_id,
                )
                fact_status = await conn.execute(
                    "DELETE FROM fact_review_absa_results WHERE entity_id = $1",
                    entity_id,
                )
                deleted_entity = await conn.fetchrow(
                    "DELETE FROM dim_entities WHERE entity_id = $1 "
                    "RETURNING entity_id, entity_name, platform_entity_key",
                    entity_id,
                )
                if deleted_entity is None:
                    raise EntityDeletionError("Branch deletion did not complete.")

                fact_count = _command_count(fact_status)
                brand_mapping_removed = _command_count(bridge_status) > 0
                stats = {
                    "entity_id": entity_id,
                    "entity_name": entity["entity_name"],
                    "platform_entity_key": entity["platform_entity_key"],
                    "deleted_fact_rows": fact_count,
                    "deleted_documents_by_collection": deleted_documents,
                    "brand_mapping_removed": brand_mapping_removed,
                    "history_preserved": True,
                }
                await conn.execute(
                    "INSERT INTO etl_runs "
                    "(run_type, status, started_at, completed_at, duration_seconds, "
                    "stats, triggered_by) "
                    "VALUES ('delete_branch', 'completed', NOW(), NOW(), $1, "
                    "$2::jsonb, $3::uuid)",
                    round(time.perf_counter() - started, 3),
                    json.dumps(stats),
                    user_id,
                )

                return DeleteEntityResponse(
                    entity_id=deleted_entity["entity_id"],
                    entity_name=deleted_entity["entity_name"],
                    platform_entity_key=deleted_entity["platform_entity_key"],
                    deleted_fact_rows=fact_count,
                    deleted_source_documents=sum(deleted_documents.values()),
                    deleted_documents_by_collection=deleted_documents,
                    brand_mapping_removed=brand_mapping_removed,
                )
        except (
            EntityNotFoundError,
            EntityDeletionConflictError,
            EntityDeletionConfirmationError,
            EntityDeletionUnavailableError,
        ):
            raise
        except Exception as exc:
            if snapshot is not None:
                try:
                    await asyncio.to_thread(_restore_mongo_branch_snapshot, snapshot)
                except Exception:
                    logger.exception(
                        "Failed to restore MongoDB documents after branch deletion rollback",
                        extra={"entity_id": entity_id},
                    )
            raise EntityDeletionError("Branch deletion did not complete.") from exc
