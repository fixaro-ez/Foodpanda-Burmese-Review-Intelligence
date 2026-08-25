from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from pydantic import ValidationError

from app.models.scraping import ScrapeReadiness, ScrapeRequest
from app.services import scraping


class _AsyncContext:
    def __init__(self, value):
        self.value = value

    async def __aenter__(self):
        return self.value

    async def __aexit__(self, *_args):
        return False


class _Pool:
    def __init__(self, connection):
        self.connection = connection

    def acquire(self):
        return _AsyncContext(self.connection)


class _ReadinessConnection:
    async def fetchval(self, _query):
        return 1


class _MongoClient:
    def close(self):
        pass


class _HistoryConnection:
    def __init__(self, row):
        self.row = row
        self.deleted_run_id = None

    def transaction(self):
        return _AsyncContext(self)

    async def fetchrow(self, _query, run_id, _user_id):
        self.selected_run_id = run_id
        return self.row

    async def execute(self, _query, run_id):
        self.deleted_run_id = run_id
        return "DELETE 1"


class ScrapeValidationTests(unittest.TestCase):
    def test_foodpanda_request_normalizes_and_defaults_to_100_reviews(self):
        request = ScrapeRequest(
            url=" https://www.foodpanda.com.mm/restaurant/abcd/example-shop ",
            entity_name=" Example   Hledan ",
        )
        self.assertEqual(request.source, "foodpanda")
        self.assertEqual(request.max_reviews, 100)
        self.assertEqual(request.entity_name, "Example Hledan")

    def test_rejects_non_foodpanda_and_limit_over_500(self):
        with self.assertRaises(ValidationError):
            ScrapeRequest(url="https://example.com/restaurant", entity_name="Example")
        with self.assertRaises(ValidationError):
            ScrapeRequest(url="https://www.foodpanda.com.mm/restaurant/abcd/example", entity_name="Example", max_reviews=501)

    def test_detector_supports_only_foodpanda_restaurants(self):
        self.assertTrue(scraping.detect_scrape_target("https://www.foodpanda.com.mm/restaurant/abcd/example-shop").supported)
        self.assertFalse(scraping.detect_scrape_target("https://example.com/restaurant").supported)


class ScrapeWorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_fresh_clone_is_ready_to_use_hugging_face_models(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                patch.object(scraping, "REPO_ROOT", Path(temp_dir)),
                patch.object(
                    scraping,
                    "_get_mongo_client",
                    return_value=_MongoClient(),
                ),
                patch.object(
                    scraping,
                    "get_pool",
                    return_value=_Pool(_ReadinessConnection()),
                ),
            ):
                readiness = await scraping.get_scrape_readiness()

        self.assertTrue(readiness.models_ready)
        self.assertTrue(readiness.pipeline_ready)
        self.assertIn("Hugging Face", readiness.pipeline_message)

    async def test_worker_receives_limit_and_full_pipeline_is_review_only(self):
        ready = ScrapeReadiness(
            ready=True, mongodb_ready=True, pipeline_ready=True,
            models_ready=True, postgres_ready=True, message="Ready",
        )
        with (
            patch.object(scraping, "get_scrape_readiness", new=AsyncMock(return_value=ready)),
            patch.object(scraping, "_create_run", new=AsyncMock(return_value="run-1")),
            patch.object(scraping, "_run_foodpanda_sync", return_value={"reviews_scraped": 7}) as worker,
            patch.object(scraping, "_finish_run", new=AsyncMock()),
            patch("app.services.etl.run_full_etl", new=AsyncMock(return_value="etl-1")) as full_etl,
            patch.object(scraping, "_wait_for_etl_run", new=AsyncMock()),
        ):
            await scraping.start_scrape(
                "foodpanda", "https://www.foodpanda.com.mm/restaurant/abcd/example",
                "Example", 7, True,
            )
            await asyncio.gather(*list(scraping._active_scrape_tasks))
        worker.assert_called_once_with(
            "https://www.foodpanda.com.mm/restaurant/abcd/example", "Example", 7, True
        )
        full_etl.assert_awaited_once()
        full_etl_kwargs = full_etl.await_args.kwargs
        self.assertEqual(full_etl_kwargs["reprocess"], False)
        self.assertEqual(full_etl_kwargs["threshold"], 0.5)
        self.assertIsNone(full_etl_kwargs["user_id"])
        self.assertEqual(full_etl_kwargs["target"], "feedbacks")
        self.assertTrue(callable(full_etl_kwargs["progress_callback"]))

    async def test_failed_pipeline_preserves_the_exact_stage(self):
        ready = ScrapeReadiness(
            ready=True, mongodb_ready=True, pipeline_ready=True,
            models_ready=True, postgres_ready=True, message="Ready",
        )

        async def launch_with_progress(**kwargs):
            await kwargs["progress_callback"]("loading_models_and_absa", 78)
            return "etl-1"

        finish = AsyncMock()
        with (
            patch.object(scraping, "get_scrape_readiness", new=AsyncMock(return_value=ready)),
            patch.object(scraping, "_create_run", new=AsyncMock(return_value="run-1")),
            patch.object(scraping, "_run_foodpanda_sync", return_value={"reviews_scraped": 7}),
            patch.object(scraping, "_finish_run", new=finish),
            patch("app.services.etl.run_full_etl", new=AsyncMock(side_effect=launch_with_progress)),
            patch.object(
                scraping,
                "_wait_for_etl_run",
                new=AsyncMock(side_effect=RuntimeError("Atlas unavailable")),
            ),
        ):
            await scraping.start_scrape(
                "foodpanda", "https://www.foodpanda.com.mm/restaurant/abcd/example",
                "Example", 7, True,
            )
            await asyncio.gather(*list(scraping._active_scrape_tasks))

        failed_call = finish.await_args_list[-1]
        self.assertEqual(failed_call.args[1], "failed")
        self.assertEqual(
            failed_call.kwargs["stats"]["phase"],
            "loading_models_and_absa",
        )

    async def test_non_foodpanda_source_is_rejected_before_run_creation(self):
        with patch.object(scraping, "_create_run", new=AsyncMock()) as create:
            with self.assertRaisesRegex(ValueError, "Only Foodpanda"):
                await scraping.start_scrape(
                    "unsupported", "https://example.com", "Example", 10, True
                )
        create.assert_not_awaited()


class ScrapeHistoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_owner_can_remove_terminal_history_without_data_deletion(self):
        connection = _HistoryConnection({"status": "failed"})
        with patch.object(
            scraping, "get_pool", return_value=_Pool(connection)
        ):
            removed = await scraping.delete_scrape_history_run(
                "run-1", "user-1"
            )

        self.assertTrue(removed)
        self.assertEqual(connection.deleted_run_id, "run-1")

    async def test_active_history_must_be_cancelled_before_removal(self):
        connection = _HistoryConnection({"status": "running"})
        with (
            patch.object(scraping, "get_pool", return_value=_Pool(connection)),
            self.assertRaisesRegex(scraping.ScrapeConflictError, "Cancel"),
        ):
            await scraping.delete_scrape_history_run("run-1", "user-1")

        self.assertIsNone(connection.deleted_run_id)

    async def test_unowned_history_is_not_removed(self):
        connection = _HistoryConnection(None)
        with patch.object(
            scraping, "get_pool", return_value=_Pool(connection)
        ):
            removed = await scraping.delete_scrape_history_run(
                "run-1", "user-2"
            )

        self.assertFalse(removed)
        self.assertIsNone(connection.deleted_run_id)


if __name__ == "__main__": unittest.main()
