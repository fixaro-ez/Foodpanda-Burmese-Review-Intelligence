import type { BrandBenchmarkResponse } from "@/lib/types"

export type BenchmarkResponseState =
  | "empty"
  | "insufficient"
  | "partial"
  | "ready"

export function benchmarkResponseState(
  response: BrandBenchmarkResponse | undefined
): BenchmarkResponseState {
  if (!response || response.brands.length === 0) return "empty"
  if (response.meta.eligible_count === 0) return "insufficient"
  if (response.meta.eligible_count < 2) return "partial"
  return "ready"
}
