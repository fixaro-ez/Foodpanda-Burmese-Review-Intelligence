from __future__ import annotations

import asyncio
import json
import logging
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from pymongo import MongoClient
from pymongo.errors import PyMongoError

from ..config import settings
from ..database import get_pool
from ..models.scraping import (
    _validate_foodpanda_url,
    ScrapeDetectResponse,
    ScrapeReadiness,
    ScrapeRunHistory,
    ScrapeRunStatus,
)

# ---------------------------------------------------------------------------
# Path setup — make the scraping package importable
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[3]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from nlp.model_sources import get_model_source_status

MONGO_URI = settings.MONGO_URI
DB_NAME = "feedback_analytics"
logger = logging.getLogger(__name__)
_active_scrape_tasks: set[asyncio.Task[None]] = set()
_scrape_tasks_by_run_id: dict[str, asyncio.Task[None]] = {}
_cancel_requests: set[str] = set()


class ScrapePreflightError(RuntimeError):
    """Raised when a required local service or credential is unavailable."""


class ScrapeConflictError(RuntimeError):
    """Raised when the same source target already has an active scrape."""


class ScrapeNotFoundError(LookupError):
    """Raised when an owner-scoped scrape resource does not exist."""


class ScrapeCancelled(RuntimeError):
    """Internal cooperative-cancellation signal."""


def detect_scrape_target(url: str) -> ScrapeDetectResponse:
    """Detect supported source and a conservative entity-name suggestion."""
    raw = url.strip()
    try:
        parsed = urlparse(raw)
        hostname = (parsed.hostname or "").casefold()
        path = unquote(parsed.path).strip("/")
    except (ValueError, UnicodeError):
        return ScrapeDetectResponse(
            source=None,
            entity_name=None,
            supported=False,
            message="Enter a complete Foodpanda restaurant URL.",
        )

    if "foodpanda." not in hostname:
        return ScrapeDetectResponse(
            source=None,
            entity_name=None,
            supported=False,
            message="Only Foodpanda restaurant URLs are supported.",
        )
    source = "foodpanda"
    try:
        _validate_foodpanda_url(raw)
    except ValueError as exc:
        return ScrapeDetectResponse(
            source="foodpanda", entity_name=None, supported=False, message=str(exc)
        )

    segments = [part for part in path.split("/") if part]
    ignored = {
        "restaurant",
        "restaurants",
    }
    candidates = [part for part in segments if part.casefold() not in ignored]
    slug = candidates[-1] if candidates else ""
    slug = re.sub(r"^[a-z0-9]{4}-", "", slug, flags=re.IGNORECASE)
    suggestion = re.sub(r"[-_.]+", " ", slug).strip()
    if suggestion and not any("\u1000" <= char <= "\u109f" for char in suggestion):
        suggestion = " ".join(word.capitalize() for word in suggestion.split())
    return ScrapeDetectResponse(
        source=source,
        entity_name=suggestion or None,
        supported=True,
        message=(
            "Source detected. Confirm the suggested entity name before saving."
            if suggestion
            else "Source detected. Enter the entity name used in analytics."
        ),
    )


def _json_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
            return decoded if isinstance(decoded, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


# ---------------------------------------------------------------------------
# MongoDB helper (sync, used inside asyncio.to_thread)
# ---------------------------------------------------------------------------

def _get_mongo_client(timeout_ms: int = 5000, attempts: int = 3) -> MongoClient:
    """Connect to MongoDB with bounded retries for transient Atlas elections."""
    last_error: PyMongoError | None = None
    for attempt in range(attempts):
        client = MongoClient(
            MONGO_URI,
            serverSelectionTimeoutMS=5000,
            connectTimeoutMS=timeout_ms,
            socketTimeoutMS=30000,
            retryReads=True,
            retryWrites=True,
        )
        try:
            client.admin.command("ping")
            return client
        except PyMongoError as exc:
            last_error = exc
            client.close()
            if attempt + 1 < attempts:
                time.sleep(0.5 * (2 ** attempt))
    assert last_error is not None
    raise last_error


def _format_scrape_error(exc: BaseException) -> str:
    """Always return an actionable message, including for blank exceptions."""
    if isinstance(exc, NotImplementedError):
        return (
            "Playwright could not start under the current Windows event loop. "
            "Restart the backend after applying the scraper worker fix."
        )
    if isinstance(exc, PyMongoError):
        return (
            "MongoDB became unreachable after automatic retries. If MONGO_URI "
            "uses Atlas, check DNS, Internet/VPN access, and the Atlas network "
            "allowlist; for local MongoDB, run 'docker-compose up -d'."
        )
    message = str(exc).strip()
    return message or f"{type(exc).__name__} (no error message was provided)"


def _normalize_stored_error(
    status: str,
    error: str | None,
    stats: dict[str, Any] | None = None,
) -> str | None:
    """Make legacy run errors readable without rewriting audit history."""
    if status != "failed":
        return error

    message = (error or "").strip()
    if not message:
        return (
            "This legacy run failed before the previous backend recorded error "
            "details. The fast failure matched the fixed Windows Playwright "
            "event-loop issue."
        )
    if "localhost:27017" in message and (
        "No connection could be made" in message or "actively refused" in message
    ):
        return (
            "MongoDB was unavailable. Start it with 'docker-compose up -d', "
            "wait for mongodb_staging, then retry."
        )
    return message


async def get_scrape_readiness(source: str = "foodpanda") -> ScrapeReadiness:
    """Check local prerequisites without creating a failed run record."""
    try:
        client = await asyncio.to_thread(_get_mongo_client, 2000, 1)
        client.close()
        mongodb_ready = True
    except PyMongoError:
        mongodb_ready = False

    if source != "foodpanda":
        raise ValueError("Only Foodpanda scraping is supported.")
    model_status = get_model_source_status(REPO_ROOT / "models")
    models_ready = model_status.ready
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.fetchval("SELECT 1")
        postgres_ready = True
    except Exception:
        postgres_ready = False
    pipeline_ready = models_ready and postgres_ready
    if not models_ready:
        pipeline_message = (
            "No usable local ABSA checkpoints or Hugging Face fallbacks are configured."
        )
    elif not postgres_ready:
        pipeline_message = (
            "PostgreSQL is unavailable. Check the backend PG_* configuration."
        )
    elif model_status.requires_download:
        pipeline_message = (
            "ABSA models will download from Hugging Face on the first pipeline "
            "run; Internet access is required."
        )
    else:
        pipeline_message = "Cleaning, ABSA, and PostgreSQL export are ready."

    ready = mongodb_ready
    if not mongodb_ready:
        message = (
            "MongoDB is not reachable. Run 'docker-compose up -d' from the "
            "repository root and wait for the mongodb_staging container."
        )
    else:
        message = "Scraper prerequisites are ready."

    return ScrapeReadiness(
        source=source,
        ready=ready,
        mongodb_ready=mongodb_ready,
        pipeline_ready=pipeline_ready,
        postgres_ready=postgres_ready,
        models_ready=models_ready,
        pipeline_message=pipeline_message,
        message=message,
    )


# ---------------------------------------------------------------------------
# ETL run tracking (reuses the etl_runs table)
# ---------------------------------------------------------------------------

async def _ensure_table() -> None:
    """Create etl_runs table if it doesn't exist yet."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS etl_runs ("
            "  run_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),"
            "  run_type VARCHAR(30) NOT NULL,"
            "  status VARCHAR(20) NOT NULL DEFAULT 'running',"
            "  started_at TIMESTAMPTZ DEFAULT NOW(),"
            "  completed_at TIMESTAMPTZ,"
            "  duration_seconds FLOAT,"
            "  stats JSONB,"
            "  error TEXT,"
            "  triggered_by UUID"
            ")"
        )


async def _create_run(
    run_type: str,
    user_id: str | None,
    meta: dict | None = None,
    *,
    run_full_pipeline: bool = True,
) -> str:
    """Insert a new run record and return its UUID as a string."""
    await _ensure_table()
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            run_id = await conn.fetchval(
                "INSERT INTO etl_runs (run_type, status, stats, triggered_by) "
                "VALUES ($1, 'queued', $2::jsonb, $3::uuid) "
                "RETURNING run_id::text",
                run_type,
                json.dumps(meta) if meta else None,
                user_id,
            )
            if user_id and meta:
                try:
                    await conn.execute(
                        "INSERT INTO scrape_runs "
                        "(run_id, created_by, entity_id, source, source_url, "
                        " display_name, status, phase, progress_percent, "
                        " run_full_pipeline, trigger_kind) "
                        "VALUES ($1::uuid, $2::uuid, $3::uuid, $4, $5, $6, "
                        " 'queued', 'queued', 0, $7, $8)",
                        run_id,
                        user_id,
                        None,
                        meta["source"],
                        meta["url"],
                        meta["entity_name"],
                        run_full_pipeline,
                        "manual",
                    )
                except Exception as exc:
                    if getattr(exc, "sqlstate", None) == "23505":
                        raise ScrapeConflictError(
                            "This source URL already has an active scrape. "
                            "Wait for it to finish or cancel it before retrying."
                        ) from exc
                    if getattr(exc, "sqlstate", None) == "42P01":
                        raise RuntimeError(
                            "Scrape-management tables are missing. Apply "
                            "migrations/20260801_etl_health_scrape_management.sql."
                        ) from exc
                    raise
    return run_id


async def _update_run_progress(
    run_id: str,
    *,
    status: str,
    phase: str,
    progress_percent: int,
    diagnostics: dict[str, Any] | None = None,
) -> None:
    pool = await get_pool()
    payload = {
        "phase": phase,
        "progress_percent": progress_percent,
        **(diagnostics or {}),
    }
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "UPDATE etl_runs SET status = $2, "
                "stats = COALESCE(stats, '{}'::jsonb) || $3::jsonb "
                "WHERE run_id::text = $1",
                run_id,
                status,
                json.dumps(payload),
            )
            await conn.execute(
                "UPDATE scrape_runs SET status = $2, phase = $3, "
                "progress_percent = $4, updated_at = NOW(), "
                "diagnostics = diagnostics || $5::jsonb "
                "WHERE run_id::text = $1",
                run_id,
                status,
                phase,
                progress_percent,
                json.dumps(diagnostics or {}),
            )


async def _finish_run(
    run_id: str, status: str, stats: dict | None = None, error: str | None = None
) -> None:
    """Update a run record with final status, duration, stats, and error."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            management_row = await conn.fetchrow(
                "SELECT cancellation_requested FROM scrape_runs "
                "WHERE run_id::text = $1 FOR UPDATE",
                run_id,
            )
            if management_row and management_row["cancellation_requested"]:
                status = "cancelled"
                error = error or "Cancelled by an analyst."
            terminal_phase = status
            if status == "failed":
                terminal_phase = (stats or {}).get("phase", status)
            await conn.execute(
                "UPDATE etl_runs SET status = $2::text, completed_at = NOW(), "
                "  duration_seconds = EXTRACT(EPOCH FROM NOW() - started_at), "
                "  stats = COALESCE(stats, '{}'::jsonb) || "
                "          COALESCE($3::jsonb, '{}'::jsonb), error = $4 "
                "WHERE run_id::text = $1",
                run_id,
                status,
                json.dumps(stats) if stats else None,
                error,
            )
            await conn.execute(
                "UPDATE scrape_runs SET status = $2::text, phase = $3::text, "
                "progress_percent = CASE WHEN $2::text IN ('completed','partial','cancelled','failed') "
                "THEN 100 ELSE progress_percent END, "
                "updated_at = NOW(), diagnostics = diagnostics || "
                "COALESCE($4::jsonb, '{}'::jsonb) WHERE run_id::text = $1",
                run_id,
                status,
                terminal_phase,
                json.dumps(stats) if stats else None,
            )
async def _wait_for_etl_run(
    run_id: str,
    timeout_seconds: float = 900,
    parent_scrape_run_id: str | None = None,
) -> None:
    """Wait until downstream data is exported before declaring scrape success."""
    deadline = asyncio.get_running_loop().time() + timeout_seconds
    while True:
        if parent_scrape_run_id and parent_scrape_run_id in _cancel_requests:
            raise ScrapeCancelled("Cancellation requested")
        pool = await get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT status, error FROM etl_runs WHERE run_id::text = $1",
                run_id,
            )
        if row is None:
            raise RuntimeError(f"ETL run {run_id} disappeared")
        if row["status"] == "completed":
            return
        if row["status"] == "failed":
            raise RuntimeError(
                f"ETL run failed: {row['error'] or 'no error details recorded'}"
            )
        if asyncio.get_running_loop().time() >= deadline:
            raise TimeoutError(
                f"ETL run {run_id} did not finish within {timeout_seconds:.0f}s"
            )
        await asyncio.sleep(1)

# ---------------------------------------------------------------------------
# Foodpanda scrape (sync Playwright, wrapped in a thread)
# ---------------------------------------------------------------------------

def _run_foodpanda_sync(
    url: str, entity_name: str, max_reviews: int, headless: bool
) -> dict[str, Any]:
    """Sync Foodpanda scrape — runs inside asyncio.to_thread."""
    from playwright.sync_api import sync_playwright
    from burmese_absa.scraping.foodpanda import (
        scrape_foodpanda_reviews,
        scrape_foodpanda_reviews_api,
    )
    from burmese_absa.scraping._config import (
        FOODPANDA_BROWSER_LOCALE,
        FOODPANDA_BROWSER_TIMEZONE,
        FOODPANDA_BROWSER_USER_AGENT,
    )
    from burmese_absa.scraping.storage import session_data
    from burmese_absa.scraping.lifecycle import (
        save_session_data_to_mongo,
    )

    session_data.clear()
    client = _get_mongo_client(timeout_ms=5000)
    db = client[DB_NAME]
    try:
        try:
            content = scrape_foodpanda_reviews_api(
                url, entity_name, max_reviews=max_reviews
            )
        except Exception as api_exc:
            logger.warning(
                "Foodpanda reviews API failed for %s; using browser fallback: %s",
                url,
                _format_worker_error(api_exc),
            )
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=headless)
                context = browser.new_context(
                    user_agent=FOODPANDA_BROWSER_USER_AGENT,
                    locale=FOODPANDA_BROWSER_LOCALE,
                    timezone_id=FOODPANDA_BROWSER_TIMEZONE,
                    viewport={"width": 1440, "height": 1000},
                    extra_http_headers={
                        "Accept-Language": "en-US,en;q=0.9",
                    },
                )
                try:
                    content = scrape_foodpanda_reviews(
                        context.new_page(), url, entity_name,
                        max_reviews=max_reviews,
                    )
                finally:
                    context.close()
                    browser.close()

        # Save in-memory session data to MongoDB
        mongo_stats = save_session_data_to_mongo(db)
        return {
            "reviews_scraped": len(content.get("feedbacks", [])),
            "restaurant_metadata_scraped": 1,
            **mongo_stats,
        }
    finally:
        session_data.clear()
        client.close()


# ---------------------------------------------------------------------------
# Public API — called by the router
# ---------------------------------------------------------------------------

async def start_scrape(
    source: str,
    url: str,
    entity_name: str,
    max_reviews: int,
    headless: bool,
    user_id: str | None = None,
    run_full_pipeline: bool = True,
) -> str:
    """
    Start a scrape job in the background. Returns run_id immediately.
    Follows the same fire-and-forget pattern as ETL services.
    """
    if source != "foodpanda":
        raise ValueError("Only Foodpanda scraping is supported.")
    readiness = await get_scrape_readiness(source)
    if not readiness.ready:
        raise ScrapePreflightError(readiness.message)
    if run_full_pipeline and readiness.pipeline_ready is False:
        raise ScrapePreflightError(
            readiness.pipeline_message
            or "Cleaning, ABSA, and PostgreSQL export are unavailable."
        )

    meta = {
        "source": source,
        "url": url,
        "entity_name": entity_name,
        "max_reviews": max_reviews,
        "headless": headless,
        "run_full_pipeline": run_full_pipeline,
    }
    run_id = await _create_run(
        run_type=f"scrape_{source}",
        user_id=user_id,
        meta=meta,
        run_full_pipeline=run_full_pipeline,
    )
    managed = user_id is not None

    async def _execute() -> None:
        start = time.time()
        stats: dict[str, Any] = dict(meta)
        phase = "scraping"
        try:
            if managed:
                await _update_run_progress(
                    run_id,
                    status="running",
                    phase="scraping",
                    progress_percent=10,
                )
            scrape_stats = await asyncio.to_thread(
                _run_foodpanda_sync, url, entity_name, max_reviews, headless
            )
            stats.update(scrape_stats)
            phase = "persisted_to_mongodb"
            if run_id in _cancel_requests:
                raise ScrapeCancelled("Cancellation requested")
            if managed:
                await _update_run_progress(
                    run_id,
                    status="running",
                    phase="persisted_to_mongodb",
                    progress_percent=65,
                    diagnostics=scrape_stats,
                )

            # Auto-trigger full ETL pipeline (Clean → ABSA → Export)
            if run_full_pipeline:
                phase = "cleaning_reviews"
                if managed:
                    await _update_run_progress(
                        run_id,
                        status="running",
                        phase="cleaning_reviews",
                        progress_percent=70,
                    )
                from .etl import run_full_etl

                async def report_pipeline_progress(
                    pipeline_phase: str, progress_percent: int
                ) -> None:
                    nonlocal phase
                    phase = pipeline_phase
                    if managed:
                        await _update_run_progress(
                            run_id,
                            status="running",
                            phase=pipeline_phase,
                            progress_percent=progress_percent,
                        )

                etl_run_id = await run_full_etl(
                    reprocess=False,
                    threshold=0.5,
                    user_id=user_id,
                    target="feedbacks",
                    progress_callback=report_pipeline_progress,
                )
                stats["etl_run_id"] = etl_run_id
                await _wait_for_etl_run(
                    etl_run_id,
                    parent_scrape_run_id=run_id,
                )
                stats["etl_status"] = "completed"
            else:
                stats["etl_status"] = "not_requested"

            elapsed = time.time() - start
            stats["duration"] = round(elapsed, 2)
            terminal_status = "completed"
            if run_id in _cancel_requests:
                raise ScrapeCancelled("Cancellation requested")
            await _finish_run(run_id, terminal_status, stats=stats)
        except ScrapeCancelled:
            stats.update({"phase": phase, "cancellation_requested": True})
            await _finish_run(
                run_id,
                "cancelled",
                stats=stats,
                error="Cancelled by an analyst.",
            )
        except asyncio.CancelledError as exc:
            stats.update({"phase": phase, "error_type": type(exc).__name__})
            await _finish_run(
                run_id,
                "failed",
                stats=stats,
                error="Scrape stopped because the backend process was reloaded or shut down.",
            )
            raise
        except Exception as e:
            error = _format_scrape_error(e)
            stats.update({"phase": phase, "error_type": type(e).__name__})
            logger.exception("Scrape run %s failed during %s", run_id, phase)
            await _finish_run(run_id, "failed", stats=stats, error=error)
        finally:
            _cancel_requests.discard(run_id)
            _scrape_tasks_by_run_id.pop(run_id, None)

    task = asyncio.create_task(_execute())
    _active_scrape_tasks.add(task)
    task.add_done_callback(_active_scrape_tasks.discard)
    _scrape_tasks_by_run_id[run_id] = task
    return run_id


async def get_scrape_status(
    run_id: str, user_id: str | None = None
) -> ScrapeRunStatus | None:
    """Fetch a single scrape run's status by ID."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT er.run_id::text, er.run_type, er.status, "
            "  er.started_at::text, er.completed_at::text, er.duration_seconds, "
            "  er.stats, er.error, sr.phase, sr.progress_percent, "
            "  sr.cancellation_requested "
            "FROM etl_runs er LEFT JOIN scrape_runs sr ON sr.run_id = er.run_id "
            "WHERE er.run_id::text = $1 AND "
            "($2::uuid IS NULL OR er.triggered_by = $2::uuid OR er.triggered_by IS NULL)",
            run_id,
            user_id,
        )
    if row is None:
        return None

    stats = _json_dict(row["stats"]) or None
    etl_run_id = stats.get("etl_run_id") if stats else None
    return ScrapeRunStatus(
        run_id=row["run_id"],
        source=stats.get("source", row["run_type"].replace("scrape_", "")) if stats else row["run_type"].replace("scrape_", ""),
        entity_name=stats.get("entity_name", "") if stats else "",
        url=stats.get("url", "") if stats else "",
        status=row["status"],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
        duration_seconds=row["duration_seconds"],
        stats=stats,
        error=_normalize_stored_error(row["status"], row["error"], stats),
        etl_run_id=etl_run_id,
        phase=row["phase"] or (stats or {}).get("phase"),
        progress_percent=(
            row["progress_percent"]
            if row["progress_percent"] is not None
            else (stats or {}).get("progress_percent")
        ),
        cancellation_requested=bool(row["cancellation_requested"]),
    )


async def get_scrape_history(
    limit: int = 20, user_id: str | None = None
) -> list[ScrapeRunHistory]:
    """Fetch recent scrape runs (newest first)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT er.run_id::text, er.run_type, er.status, "
            "  er.started_at::text, er.completed_at::text, er.duration_seconds, "
            "  er.stats, er.error, "
            "  (er.status IN ('completed', 'partial', 'failed', 'cancelled')) AS removable "
            "FROM etl_runs er "
            "LEFT JOIN scrape_runs sr ON sr.run_id = er.run_id "
            "WHERE (er.run_type = 'scrape_foodpanda' "
            "       OR er.stats ->> 'source' = 'foodpanda') AND "
            "($2::uuid IS NULL OR COALESCE(sr.created_by, er.triggered_by) = $2::uuid) "
            "ORDER BY er.started_at DESC LIMIT $1",
            limit,
            user_id,
        )
    history: list[ScrapeRunHistory] = []
    for row in rows:
        stats = _json_dict(row["stats"]) or None
        history.append(
            ScrapeRunHistory(
                run_id=row["run_id"],
                run_type=row["run_type"],
                status=row["status"],
                started_at=row["started_at"],
                completed_at=row["completed_at"],
                duration_seconds=row["duration_seconds"],
                stats=stats,
                error=_normalize_stored_error(
                    row["status"], row["error"], stats
                ),
                removable=bool(row["removable"]),
            )
        )
    return history


async def delete_scrape_history_run(run_id: str, user_id: str) -> bool:
    """Remove one owned terminal audit row without touching scraped review data."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "SELECT er.status FROM etl_runs er "
                "LEFT JOIN scrape_runs sr ON sr.run_id = er.run_id "
                "WHERE er.run_id::text = $1 "
                "AND COALESCE(sr.created_by, er.triggered_by) = $2::uuid "
                "FOR UPDATE OF er",
                run_id,
                user_id,
            )
            if row is None:
                return False
            if row["status"] not in {
                "completed", "partial", "failed", "cancelled"
            }:
                raise ScrapeConflictError(
                    "Active runs cannot be removed. Cancel the run first."
                )
            result = await conn.execute(
                "DELETE FROM etl_runs WHERE run_id::text = $1",
                run_id,
            )
    return result.endswith("1")


async def cancel_scrape(run_id: str, user_id: str) -> str:
    status = await get_scrape_status(run_id, user_id)
    if status is None:
        raise ScrapeNotFoundError("Scrape run not found")
    if status.status in {"completed", "partial", "failed", "cancelled"}:
        return status.status
    _cancel_requests.add(run_id)
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            updated = await conn.fetchval(
                "UPDATE scrape_runs SET status = 'cancelling', "
                "cancellation_requested = TRUE, updated_at = NOW() "
                "WHERE run_id::text = $1 AND created_by = $2::uuid "
                "AND status IN ('queued','running','cancelling') "
                "RETURNING run_id::text",
                run_id,
                user_id,
            )
            if updated:
                await conn.execute(
                    "UPDATE etl_runs SET status = 'cancelling', "
                    "stats = COALESCE(stats, '{}'::jsonb) || "
                    "'{\"cancellation_requested\":true}'::jsonb "
                    "WHERE run_id::text = $1 AND triggered_by = $2::uuid "
                    "AND status IN ('queued','running','cancelling')",
                    run_id,
                    user_id,
                )
    if not updated:
        current = await get_scrape_status(run_id, user_id)
        return current.status if current else "cancelled"
    task = _scrape_tasks_by_run_id.get(run_id)
    if task is None or task.done():
        await _finish_run(
            run_id,
            "cancelled",
            stats={"cancellation_requested": True},
            error="Cancelled after the worker process was no longer active.",
        )
        _cancel_requests.discard(run_id)
        return "cancelled"
    return "cancelling"


async def stream_scrape_events(run_id: str, user_id: str):
    """Yield owner-scoped status snapshots for an authenticated SSE response."""
    previous: str | None = None
    while True:
        status = await get_scrape_status(run_id, user_id)
        if status is None:
            raise ScrapeNotFoundError("Scrape run not found")
        payload = status.model_dump(mode="json")
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        if encoded != previous:
            previous = encoded
            yield encoded
        if status.status in {"completed", "partial", "failed", "cancelled"}:
            return
        await asyncio.sleep(1)
