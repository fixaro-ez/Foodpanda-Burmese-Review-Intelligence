import assert from "node:assert/strict"
import test from "node:test"
import {
  AUTH_UNAVAILABLE_MESSAGE,
  getAuthErrorMessage,
} from "./auth-errors.ts"

test("turns transport failures into a recovery message", () => {
  assert.equal(getAuthErrorMessage(new TypeError("Failed to fetch")), AUTH_UNAVAILABLE_MESSAGE)
  assert.equal(getAuthErrorMessage(new DOMException("Timed out", "TimeoutError")), AUTH_UNAVAILABLE_MESSAGE)
})

test("preserves actionable authentication errors", () => {
  assert.equal(getAuthErrorMessage(new Error("Invalid login credentials")), "Invalid login credentials")
})

test("uses a safe fallback for unknown failures", () => {
  assert.equal(getAuthErrorMessage(null), "Authentication failed. Please try again.")
})
