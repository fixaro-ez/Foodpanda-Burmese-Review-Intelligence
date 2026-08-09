from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from pymongo import MongoClient

from ..config import settings
from ..database import get_pool
from ..models.etl import (
    ETLHealthResponse,
    ETLRunHistory,
    ETLStatusResponse,
    MongoDBStatus,
    PipelineNodeHealth,
    PostgresLoadStatus,
    PostgreSQLStatus,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

DB_NAME = "feedback_analytics"
CONTENTS = "contents"
FEEDBACKS = "feedbacks"
CLEANED_FEEDBACKS = "cleaned_feedbacks"
OUTPUT_FEEDBACKS = "absa_processed_feedbacks"
STALE_AFTER_MINUTES = 60
_tasks: set[asyncio.Task[None]] = set()


def _get_mongo_client(timeout_ms: int = 3000) -> MongoClient:
    client = MongoClient(settings.MONGO_URI, serverSelectionTimeoutMS=timeout_ms)
    client.admin.command("ping")
    return client


def _dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


async def _create_run(run_type: str, user_id: str | None) -> str:
    pool = await get_pool()
    async with pool.acquire() as conn:
        return str(await conn.fetchval(
            "INSERT INTO etl_runs (run_type, status, triggered_by) VALUES ($1, 'running', $2::uuid) RETURNING run_id",
            run_type, user_id,
        ))


async def _finish_run(run_id: str, status: str, started: float, *, stats: dict | None = None, error: str | None = None) -> None:
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE etl_runs SET status = $2, completed_at = NOW(), duration_seconds = $3,
                stats = $4::jsonb, error = $5 WHERE run_id::text = $1
            """,
            run_id, status, round(time.time() - started, 2), json.dumps(stats or {}), error,
        )


async def _launch(run_type: str, user_id: str | None, work: Callable[[], Awaitable[dict[str, Any]]]) -> str:
    run_id = await _create_run(run_type, user_id)

    async def execute() -> None:
        started = time.time()
        try:
            stats = await work()
            await _finish_run(run_id, "completed", started, stats=stats)
        except Exception as exc:
            await _finish_run(run_id, "failed", started, error=str(exc) or type(exc).__name__)

    task = asyncio.create_task(execute())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return run_id


def _clean_sync(reprocess: bool) -> dict[str, Any]:
    from burmese_absa import clean_feedbacks as cleaning

    db = cleaning.get_db(settings.MONGO_URI)
    try:
        if reprocess:
            db[cleaning.CLEANED_FEEDBACKS_COLLECTION].drop()
        pending = cleaning.get_unprocessed_ids(
            cleaning.FEEDBACKS_COLLECTION,
            cleaning.CLEANED_FEEDBACKS_COLLECTION,
            db,
        )
        return cleaning.process_feedbacks(pending, db)
    finally:
        db.client.close()


def _absa_sync(reprocess: bool, threshold: float) -> dict[str, Any]:
    command = [
        sys.executable, "-m", "nlp.run_absa_pipeline", "--pipeline", "feedbacks",
        "--threshold", str(threshold),
    ]
    if reprocess:
        command.append("--reprocess")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC_DIR)
    completed = subprocess.run(
        command, cwd=REPO_ROOT, env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=True,
    )
    return {"pipeline": "feedbacks", "output": completed.stdout[-4000:]}


def _export_sync() -> dict[str, Any]:
    from nlp.export_to_postgres import export_all, postgres_connection

    mongo = _get_mongo_client(timeout_ms=5000)
    postgres = postgres_connection()
    try:
        return export_all(mongo[DB_NAME], postgres)
    finally:
        postgres.close()
        mongo.close()


async def run_clean_etl(collection: str = "feedbacks", reprocess: bool = False, user_id: str | None = None) -> str:
    if collection != "feedbacks":
        raise ValueError("Only the feedbacks collection is supported.")
    return await _launch("clean_feedbacks", user_id, lambda: asyncio.to_thread(_clean_sync, reprocess))


async def run_absa_etl(pipeline: str = "feedbacks", reprocess: bool = False, threshold: float = 0.5, user_id: str | None = None) -> str:
    if pipeline != "feedbacks":
        raise ValueError("Only the feedbacks ABSA pipeline is supported.")
    return await _launch("absa_feedbacks", user_id, lambda: asyncio.to_thread(_absa_sync, reprocess, threshold))


async def run_export_etl(user_id: str | None = None) -> str:
    return await _launch("export_reviews", user_id, lambda: asyncio.to_thread(_export_sync))


async def run_full_etl(
    reprocess: bool = False, threshold: float = 0.5,
    user_id: str | None = None, target: str = "feedbacks",
) -> str:
    if target != "feedbacks":
        raise ValueError("The full pipeline only supports feedbacks.")

    async def work() -> dict[str, Any]:
        clean = await asyncio.to_thread(_clean_sync, reprocess)
        absa = await asyncio.to_thread(_absa_sync, reprocess, threshold)
        export = await asyncio.to_thread(_export_sync)
        return {"target": "feedbacks", "clean": clean, "absa": absa, "export": export}

    return await _launch("full_reviews", user_id, work)


async def get_status() -> ETLStatusResponse:
    def mongo_counts() -> dict[str, int]:
        client = _get_mongo_client()
        try:
            db = client[DB_NAME]
            return {
                "restaurant_metadata": db[CONTENTS].count_documents({"source_type": "foodpanda"}),
                "feedbacks_raw": db[FEEDBACKS].count_documents({}),
                "feedbacks_cleaned": db[CLEANED_FEEDBACKS].count_documents({}),
                "feedbacks_absa": db[OUTPUT_FEEDBACKS].count_documents({}),
            }
        finally:
            client.close()
    mongo = await asyncio.to_thread(mongo_counts)
    pool = await get_pool()
    async with pool.acquire() as conn:
        postgres = {
            "dim_entities": await conn.fetchval(
                "SELECT COUNT(*)::int FROM dim_entities WHERE platform = 'foodpanda'"
            ),
            "fact_review_absa_results": await conn.fetchval("SELECT COUNT(*)::int FROM fact_review_absa_results"),
        }
    return ETLStatusResponse(
        mongodb=MongoDBStatus(**mongo), postgresql=PostgreSQLStatus(**postgres)
    )


async def get_history(limit: int = 10) -> list[ETLRunHistory]:
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT run_id::text, run_type, status, started_at::text,
                   completed_at::text, duration_seconds, stats, error
            FROM etl_runs ORDER BY started_at DESC LIMIT $1
            """, limit,
        )
    return [ETLRunHistory(**{**dict(row), "stats": _dict(row["stats"]) or None}) for row in rows]


async def get_health() -> ETLHealthResponse:
    generated = datetime.now(timezone.utc).isoformat()
    nodes: list[PipelineNodeHealth] = []
    mongo_counts: dict[str, int] | None = None
    try:
        def count_mongo() -> dict[str, int]:
            client = _get_mongo_client()
            try:
                db = client[DB_NAME]
                return {
                    "raw_reviews": db[FEEDBACKS].count_documents({}),
                    "cleaned_reviews": db[CLEANED_FEEDBACKS].count_documents({}),
                    "absa_reviews": db[OUTPUT_FEEDBACKS].count_documents({}),
                }
            finally:
                client.close()
        mongo_counts = await asyncio.to_thread(count_mongo)
        nodes.append(PipelineNodeHealth(
            id="mongodb", label="MongoDB", status="healthy", metrics=mongo_counts,
            detail="Foodpanda raw, cleaned, and ABSA review collections are reachable.",
        ))
    except Exception as exc:
        nodes.append(PipelineNodeHealth(
            id="mongodb", label="MongoDB", status="unavailable", metrics={},
            detail="MongoDB could not be reached.", error=str(exc),
        ))

    models_ready = all(
        (REPO_ROOT / "models" / folder / "config.json").is_file()
        for folder in ("stage1_xlm_roberta_base", "stage2_xlm_roberta_base")
    )
    backlog = (
        max(0, mongo_counts["raw_reviews"] - mongo_counts["absa_reviews"])
        if mongo_counts else None
    )
    nodes.append(PipelineNodeHealth(
        id="nlp", label="Five-aspect ABSA", status="healthy" if models_ready else "unavailable",
        metrics={"models_ready": models_ready, "pending_reviews": backlog},
        detail="Aspect detection and sentiment checkpoints are ready." if models_ready else "Local ABSA checkpoints are missing.",
        error=None if models_ready else "Required model files are missing.",
    ))

    loads: list[PostgresLoadStatus] = []
    postgres_error: str | None = None
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            row_count = await conn.fetchval("SELECT COUNT(*)::int FROM fact_review_absa_results")
        loads.append(PostgresLoadStatus(
            table="fact_review_absa_results", row_count=row_count, status="healthy"
        ))
        nodes.append(PipelineNodeHealth(
            id="postgresql", label="PostgreSQL", status="healthy",
            metrics={"review_observations": row_count}, detail="Review warehouse is reachable.",
        ))
    except Exception as exc:
        postgres_error = str(exc)
        loads.append(PostgresLoadStatus(table="fact_review_absa_results", status="unavailable"))
        nodes.append(PipelineNodeHealth(
            id="postgresql", label="PostgreSQL", status="unavailable", metrics={},
            detail="Review warehouse could not be reached.", error=postgres_error,
        ))

    try:
        history = await get_history(1) if postgres_error is None else []
    except Exception:
        history = []
    latest = history[0] if history else None
    nodes.insert(0, PipelineNodeHealth(
        id="scraper", label="Foodpanda scraper",
        status="active" if latest and latest.status == "running" else "idle",
        metrics={"latest_status": latest.status if latest else None},
        detail="Foodpanda scrape and review-only pipeline orchestration.",
        last_activity_at=latest.started_at if latest else None,
    ))
    overall = "unavailable" if any(node.status == "unavailable" for node in nodes) else (
        "active" if any(node.status == "active" for node in nodes) else "healthy"
    )
    return ETLHealthResponse(
        generated_at=generated, overall_status=overall,
        stale_after_minutes=STALE_AFTER_MINUTES, nodes=nodes, loads=loads,
        latest_run=latest,
    )
