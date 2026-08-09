from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, patch

from app.models.brands import Brand, BranchSummary
from app.services import benchmark


class _Acquire:
    def __init__(self, connection): self.connection = connection
    async def __aenter__(self): return self.connection
    async def __aexit__(self, *_args): return False


class _Pool:
    def __init__(self, connection): self.connection = connection
    def acquire(self): return _Acquire(self.connection)


class _QueueConnection:
    def __init__(self, results): self.results = list(results); self.calls = []
    async def fetch(self, query, *args): self.calls.append((query, args)); return self.results.pop(0)


def _brand(brand_id: int, branch_ids: list[int]) -> Brand:
    return Brand(
        brand_id=brand_id,
        brand_name=f"Brand {brand_id}",
        branches=[BranchSummary(
            entity_id=entity_id, entity_name=f"Branch {entity_id}",
            platform="foodpanda", platform_entity_key=f"vendor-{entity_id}",
        ) for entity_id in branch_ids],
    )


class BenchmarkTests(unittest.IsolatedAsyncioTestCase):
    async def test_brand_metrics_use_observations_and_sample_guards(self):
        brands = [_brand(1, [11, 12]), _brand(2, [21])]
        aggregate = [
            {"brand_id": 1, "review_count": 40, "observation_count": 80, "positive_count": 50, "negative_count": 10, "neutral_count": 20, "avg_confidence": .8},
            {"brand_id": 2, "review_count": 12, "observation_count": 20, "positive_count": 16, "negative_count": 2, "neutral_count": 2, "avg_confidence": .9},
        ]
        aspects = [
            {"brand_id": 1, "aspect": "price_and_value", "observation_count": 10, "positive_count": 7, "negative_count": 1, "neutral_count": 2, "avg_confidence": .8},
            {"brand_id": 2, "aspect": "price_and_value", "observation_count": 10, "positive_count": 9, "negative_count": 0, "neutral_count": 1, "avg_confidence": .9},
        ]
        connection = _QueueConnection([aggregate, aspects])
        with patch.object(benchmark, "list_brands", new=AsyncMock(return_value=brands)), patch.object(benchmark, "get_pool", return_value=_Pool(connection)):
            response = await benchmark.get_brand_benchmark(1, 2, brand_a_branch_ids=[12], brand_b_branch_ids=[21], days=90)
        self.assertEqual(response.brands[0].net_aspect_sentiment, 0.5)
        self.assertAlmostEqual(response.brands[0].review_share, round(40 / 52, 4))
        self.assertTrue(response.brands[0].eligible)
        self.assertFalse(response.brands[1].eligible)
        self.assertIsNotNone(response.brands[1].net_aspect_sentiment)
        self.assertEqual(response.insights, [])
        self.assertEqual(connection.calls[0][1], ([1, 2], [12, 21], 90))

    async def test_branch_ranking_is_deterministic_and_low_sample_unranked(self):
        brand = _brand(1, [11, 12, 13])
        aggregate = [
            {"entity_id": 12, "entity_name": "Beta", "review_count": 20, "observation_count": 20, "positive_count": 12, "negative_count": 2, "neutral_count": 6, "avg_confidence": .8},
            {"entity_id": 11, "entity_name": "Alpha", "review_count": 20, "observation_count": 20, "positive_count": 12, "negative_count": 2, "neutral_count": 6, "avg_confidence": .8},
            {"entity_id": 13, "entity_name": "Tiny", "review_count": 3, "observation_count": 3, "positive_count": 3, "negative_count": 0, "neutral_count": 0, "avg_confidence": .9},
        ]
        aspects = []
        with patch.object(benchmark, "list_brands", new=AsyncMock(return_value=[brand])), patch.object(benchmark, "get_pool", return_value=_Pool(_QueueConnection([aggregate, aspects]))):
            response = await benchmark.get_branch_benchmark(1)
        self.assertEqual([row.entity_name for row in response.branches], ["Alpha", "Beta", "Tiny"])
        self.assertEqual([row.rank for row in response.branches], [1, 2, None])
        self.assertIsNotNone(response.branches[-1].net_aspect_sentiment)

    async def test_rejects_duplicate_cross_brand_and_one_branch_selections(self):
        brands = [_brand(1, [11, 12]), _brand(2, [21])]
        with patch.object(benchmark, "list_brands", new=AsyncMock(return_value=brands)):
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                await benchmark.get_branch_benchmark(1, branch_ids=[11, 11])
            with self.assertRaisesRegex(ValueError, "not mapped"):
                await benchmark.get_brand_benchmark(1, 2, brand_a_branch_ids=[21])
            with self.assertRaisesRegex(ValueError, "at least two"):
                await benchmark.get_branch_benchmark(1, branch_ids=[11])

    async def test_branch_aspect_contract_and_guarded_gap_kinds(self):
        brand = _brand(1, [11, 12])
        aggregate = [
            {"entity_id": 11, "entity_name": "Leader", "review_count": 20, "observation_count": 20, "positive_count": 15, "negative_count": 1, "neutral_count": 4, "avg_confidence": .9},
            {"entity_id": 12, "entity_name": "Laggard", "review_count": 20, "observation_count": 20, "positive_count": 4, "negative_count": 12, "neutral_count": 4, "avg_confidence": .8},
        ]
        aspects = [
            {"entity_id": 11, "aspect": "staff_and_service", "observation_count": 8, "positive_count": 7, "negative_count": 0, "neutral_count": 1, "avg_confidence": .9},
            {"entity_id": 12, "aspect": "staff_and_service", "observation_count": 8, "positive_count": 1, "negative_count": 6, "neutral_count": 1, "avg_confidence": .8},
        ]
        connection = _QueueConnection([aggregate, aspects])
        with patch.object(benchmark, "list_brands", new=AsyncMock(return_value=[brand])), patch.object(benchmark, "get_pool", return_value=_Pool(connection)):
            response = await benchmark.get_branch_benchmark(1)
        self.assertEqual(response.aspects[0].entity_id, 11)
        self.assertEqual(
            {insight.kind for insight in response.insights},
            {"advantage", "vulnerability"},
        )
        self.assertTrue(all(insight.leader_entity_id == 11 for insight in response.insights))


if __name__ == "__main__": unittest.main()
