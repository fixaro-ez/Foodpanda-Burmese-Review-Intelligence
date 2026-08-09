import assert from "node:assert/strict"
import test from "node:test"

import { benchmarkResponseState } from "./benchmark-helpers.ts"
import type { BrandBenchmarkResponse } from "./types.ts"

const thresholds = {
  minimum_reviews: 30,
  minimum_aspect_observations: 5,
  delta_threshold: 0.1,
}

const brand = {
  brand_id: 1,
  brand_name: "One",
  branch_entity_ids: [11],
  review_count: 40,
  observation_count: 80,
  positive_count: 50,
  negative_count: 10,
  neutral_count: 20,
  net_aspect_sentiment: 0.5,
  review_share: 0.5,
  avg_confidence: 0.9,
  eligible: true,
  warning: null,
}

function response(eligibleCount: number, brands = [brand]): BrandBenchmarkResponse {
  return {
    brands,
    aspects: [],
    insights: [],
    meta: {
      selections: [
        { brand_id: 1, branch_entity_ids: [11] },
        { brand_id: 2, branch_entity_ids: [22] },
      ],
      days: 30,
      thresholds,
      eligible_count: eligibleCount,
      assumptions: [],
    },
  }
}

test("benchmark response handling distinguishes guarded and partial data", () => {
  assert.equal(
    benchmarkResponseState(response(2, [brand, { ...brand, brand_id: 2 }])),
    "ready"
  )
  assert.equal(
    benchmarkResponseState(response(1, [brand, { ...brand, brand_id: 2, eligible: false }])),
    "partial"
  )
  assert.equal(benchmarkResponseState(response(0)), "insufficient")
  assert.equal(benchmarkResponseState(undefined), "empty")
})
