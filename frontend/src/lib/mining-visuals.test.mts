import assert from "node:assert/strict"
import test from "node:test"

import {
  buildBranchLabelLayout,
  buildForceGraph,
  convexHull,
  formatMiningMetric,
  wrapBranchLabel,
} from "./mining-visuals.ts"
import type { AssociationRule, EntityClusterMember } from "./types.ts"

const rules: AssociationRule[] = [
  {
    antecedent: ["staff_and_service"],
    consequent: ["fulfillment_and_speed"],
    support: 0.4,
    confidence: 0.8,
    lift: 1.3,
  },
  {
    antecedent: ["fulfillment_and_speed"],
    consequent: ["price_and_value"],
    support: 0.3,
    confidence: 0.6,
    lift: 1.1,
  },
]

test("force graph layout is deterministic and stays inside the canvas", () => {
  const first = buildForceGraph(rules, 600, 360)
  const second = buildForceGraph(rules, 600, 360)

  assert.deepEqual(first, second)
  assert.equal(first.edges.length, 2)
  assert.equal(first.nodes.length, 3)
  for (const node of first.nodes) {
    assert.ok(node.x >= 0 && node.x <= 600)
    assert.ok(node.y >= 0 && node.y <= 360)
  }
})

test("convex hull excludes interior points", () => {
  const entity = (entityId: number): EntityClusterMember => ({
    entity_id: entityId,
    entity_name: `Entity ${entityId}`,
    platform: "test",
    total_reviews: 10,
    positive_ratio: 0.5,
    negative_ratio: 0.3,
    avg_confidence: 0.8,
  })
  const hull = convexHull([
    { x: 0, y: 0, entity: entity(1) },
    { x: 10, y: 0, entity: entity(2) },
    { x: 10, y: 10, entity: entity(3) },
    { x: 0, y: 10, entity: entity(4) },
    { x: 5, y: 5, entity: entity(5) },
  ])

  assert.equal(hull.length, 4)
  assert.ok(!hull.some((point) => point.entity.entity_id === 5))
})

test("metric formatting distinguishes ratios from review volume", () => {
  assert.equal(formatMiningMetric(0.625, "positive_ratio"), "62.5%")
  assert.equal(formatMiningMetric(1234.4, "total_reviews"), "1,234")
})

test("branch labels wrap locations and spread around dense plot points", () => {
  assert.deepEqual(wrapBranchLabel("Marrybrown (Thingangyun)"), [
    "Marrybrown",
    "(Thingangyun)",
  ])

  const labels = buildBranchLabelLayout(
    [
      { entityId: 1, name: "Marrybrown (Thingangyun)", x: 110, y: 230 },
      { entityId: 2, name: "Marrybrown (North Dagon)", x: 126, y: 246 },
      { entityId: 3, name: "Marrybrown (Shwe Gong Daing)", x: 120, y: 270 },
      { entityId: 4, name: "The Pizza Company (South Oakkala)", x: 190, y: 252 },
    ],
    { left: 70, right: 420, top: 28, bottom: 300 }
  )

  assert.equal(labels.length, 4)
  for (const label of labels) {
    assert.ok(label.x >= 70)
    assert.ok(label.x + label.width <= 420)
    assert.ok(label.y >= 28)
    assert.ok(label.y + label.height <= 300)
  }

  for (let left = 0; left < labels.length; left += 1) {
    for (let right = left + 1; right < labels.length; right += 1) {
      const a = labels[left]
      const b = labels[right]
      const overlapWidth = Math.max(
        0,
        Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x)
      )
      const overlapHeight = Math.max(
        0,
        Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y)
      )
      assert.equal(overlapWidth * overlapHeight, 0)
    }
  }
})
