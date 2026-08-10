import assert from "node:assert/strict"
import test from "node:test"

import { DATE_RANGE_PRESETS, filtersFromSearchParams } from "./stores/filters.ts"

test("date presets include the extended analysis windows", () => {
  assert.deepEqual(DATE_RANGE_PRESETS, [30, 90, 120, 180, 360])
})

test("URL filters clamp days and discard unknown aspects", () => {
  const highDays = filtersFromSearchParams(
    new URLSearchParams("days=9999&aspect=not-a-real-aspect&entity=-4")
  )
  assert.deepEqual(highDays, { entityId: null, days: 365, aspect: null })

  const valid = filtersFromSearchParams(
    new URLSearchParams("days=120&aspect=staff_and_service&entity=26")
  )
  assert.deepEqual(valid, {
    entityId: 26,
    days: 120,
    aspect: "staff_and_service",
  })
})
