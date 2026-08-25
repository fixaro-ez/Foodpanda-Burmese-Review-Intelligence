from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from pymongo.errors import PyMongoError

from app.services import etl
from nlp import run_absa_pipeline as absa


class EtlPerformanceTests(unittest.IsolatedAsyncioTestCase):
    def tearDown(self):
        etl._absa_runtime = None
        etl._mongo_client = None

    def test_mongo_connection_retries_after_transient_topology_failure(self):
        failed_client = MagicMock()
        failed_client.admin.command.side_effect = PyMongoError("no primary")
        healthy_client = MagicMock()
        etl._mongo_client = None

        with (
            patch.object(etl, "MongoClient", side_effect=[failed_client, healthy_client]) as factory,
            patch.object(etl.time, "sleep") as sleep,
        ):
            result = etl._get_mongo_client()

        self.assertIs(result, healthy_client)
        self.assertEqual(factory.call_count, 2)
        failed_client.close.assert_called_once_with()
        sleep.assert_called_once_with(0.5)

    def test_absa_models_are_loaded_once_and_reused(self):
        runtime = SimpleNamespace(
            aspect_tokenizer=object(),
            aspect_model=object(),
            sentiment_tokenizer=object(),
            sentiment_model=object(),
            device="cpu",
            dtype=object(),
            batch_size=8,
        )
        client = MagicMock()
        database = MagicMock()
        client.__getitem__.return_value = database
        etl._absa_runtime = None
        with (
            patch.object(etl, "_get_mongo_client", return_value=client),
            patch.object(absa, "get_pending_feedback_ids", return_value={"one"}),
            patch.object(absa, "load_absa_runtime", return_value=runtime) as load,
            patch.object(
                absa,
                "run_feedbacks_pipeline",
                return_value={
                    "processed": 1,
                    "written": 1,
                    "skipped": 0,
                    "zero_aspect": 0,
                },
            ),
        ):
            first = etl._absa_sync(False, 0.5)
            second = etl._absa_sync(False, 0.5)

        load.assert_called_once_with()
        self.assertEqual(first["model_cache"], "cold_loaded")
        self.assertEqual(second["model_cache"], "warm")
        client.close.assert_not_called()

    def test_no_pending_reviews_skip_model_loading(self):
        client = MagicMock()
        database = MagicMock()
        client.__getitem__.return_value = database
        etl._absa_runtime = None
        with (
            patch.object(etl, "_get_mongo_client", return_value=client),
            patch.object(absa, "get_pending_feedback_ids", return_value=set()),
            patch.object(absa, "load_absa_runtime") as load,
        ):
            result = etl._absa_sync(False, 0.5)

        load.assert_not_called()
        self.assertEqual(result["model_cache"], "not_needed")
        self.assertEqual(result["pending"], 0)

    async def test_full_pipeline_reports_each_expensive_stage(self):
        stages: list[tuple[str, int]] = []
        result: dict = {}

        async def progress(phase: str, percent: int) -> None:
            stages.append((phase, percent))

        async def launch(_run_type, _user_id, work):
            result.update(await work())
            return "run-1"

        with (
            patch.object(etl, "_launch", new=AsyncMock(side_effect=launch)),
            patch.object(etl, "_clean_sync", return_value={"processed": 1}),
            patch.object(etl, "_absa_sync", return_value={"processed": 1}),
            patch.object(etl, "_export_sync", return_value={"rows": 1}),
        ):
            run_id = await etl.run_full_etl(progress_callback=progress)

        self.assertEqual(run_id, "run-1")
        self.assertEqual(
            stages,
            [
                ("cleaning_reviews", 70),
                ("loading_models_and_absa", 78),
                ("exporting_to_postgres", 92),
                ("finalizing", 98),
            ],
        )
        self.assertEqual(result["export"], {"rows": 1})


if __name__ == "__main__":
    unittest.main()
