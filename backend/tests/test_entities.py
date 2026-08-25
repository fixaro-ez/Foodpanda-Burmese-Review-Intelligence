from __future__ import annotations

import unittest
from unittest.mock import patch

from app.services import entities


class _Acquire:
    def __init__(self, connection):
        self.connection = connection

    async def __aenter__(self):
        return self.connection

    async def __aexit__(self, exc_type, exc, traceback):
        return False


class _Transaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False


class _Pool:
    def __init__(self, connection):
        self.connection = connection

    def acquire(self):
        return _Acquire(self.connection)


class _Connection:
    def __init__(self, *, pipeline_active=False, fail_on_facts=False):
        self.pipeline_active = pipeline_active
        self.fail_on_facts = fail_on_facts
        self.commands: list[tuple[str, tuple]] = []
        self.entity = {
            "entity_id": 7,
            "entity_name": "Example Branch",
            "platform_entity_key": "vendor-007",
        }

    def transaction(self):
        return _Transaction()

    async def fetchrow(self, query, *args):
        self.commands.append((query, args))
        if "DELETE FROM dim_entities" in query:
            return self.entity
        if "FROM dim_entities" in query:
            return self.entity
        return None

    async def fetchval(self, query, *args):
        self.commands.append((query, args))
        if "FROM etl_runs" in query:
            return self.pipeline_active
        return None

    async def execute(self, query, *args):
        self.commands.append((query, args))
        if "DELETE FROM fact_review_absa_results" in query:
            if self.fail_on_facts:
                raise RuntimeError("database write failed")
            return "DELETE 12"
        if "DELETE FROM bridge_brand_branches" in query:
            return "DELETE 1"
        if "INSERT INTO etl_runs" in query:
            return "INSERT 0 1"
        return "SET"


class EntityDeletionTests(unittest.IsolatedAsyncioTestCase):
    def test_branch_filter_uses_stable_foodpanda_identity(self):
        document_filter = entities._branch_document_filter("vendor-007")
        self.assertIn(
            {"platform_entity_key": "vendor-007"}, document_filter["$or"]
        )
        self.assertIn({"_id": "fp_shop_vendor-007"}, document_filter["$or"])

    async def test_delete_entity_purges_source_and_analytics_data(self):
        connection = _Connection()
        snapshot = {"contents": [{"_id": "branch"}]}
        deleted = {
            "contents": 1,
            "feedbacks": 4,
            "cleaned_feedbacks": 4,
            "absa_processed_feedbacks": 12,
        }

        with (
            patch.object(entities, "get_pool", return_value=_Pool(connection)),
            patch.object(
                entities,
                "_snapshot_and_purge_mongo_branch",
                return_value=(snapshot, deleted),
            ) as purge,
        ):
            result = await entities.delete_entity(
                7,
                confirmation="Example Branch",
                user_id="00000000-0000-0000-0000-000000000001",
            )

        purge.assert_called_once_with("vendor-007")
        self.assertEqual(result.deleted_fact_rows, 12)
        self.assertEqual(result.deleted_source_documents, 21)
        self.assertTrue(result.brand_mapping_removed)
        self.assertTrue(result.history_preserved)
        self.assertTrue(
            any("INSERT INTO etl_runs" in query for query, _ in connection.commands)
        )

    async def test_delete_entity_requires_exact_branch_name(self):
        connection = _Connection()
        with (
            patch.object(entities, "get_pool", return_value=_Pool(connection)),
            patch.object(entities, "_snapshot_and_purge_mongo_branch") as purge,
        ):
            with self.assertRaises(entities.EntityDeletionConfirmationError):
                await entities.delete_entity(
                    7,
                    confirmation="Wrong Branch",
                    user_id="00000000-0000-0000-0000-000000000001",
                )

        purge.assert_not_called()

    async def test_delete_entity_waits_for_active_pipeline(self):
        connection = _Connection(pipeline_active=True)
        with (
            patch.object(entities, "get_pool", return_value=_Pool(connection)),
            patch.object(entities, "_snapshot_and_purge_mongo_branch") as purge,
        ):
            with self.assertRaises(entities.EntityDeletionConflictError):
                await entities.delete_entity(
                    7,
                    confirmation="Example Branch",
                    user_id="00000000-0000-0000-0000-000000000001",
                )

        purge.assert_not_called()

    async def test_delete_entity_restores_mongo_when_postgres_fails(self):
        connection = _Connection(fail_on_facts=True)
        snapshot = {"contents": [{"_id": "branch"}]}
        with (
            patch.object(entities, "get_pool", return_value=_Pool(connection)),
            patch.object(
                entities,
                "_snapshot_and_purge_mongo_branch",
                return_value=(snapshot, {"contents": 1}),
            ),
            patch.object(entities, "_restore_mongo_branch_snapshot") as restore,
        ):
            with self.assertRaises(entities.EntityDeletionError):
                await entities.delete_entity(
                    7,
                    confirmation="Example Branch",
                    user_id="00000000-0000-0000-0000-000000000001",
                )

        restore.assert_called_once_with(snapshot)


if __name__ == "__main__":
    unittest.main()
