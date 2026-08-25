export type DetectedScrapeUrl = {
  source: "foodpanda" | null
  name: string
}

type PipelineRun = {
  status: string
  stats: Record<string, unknown> | null
}

export function scrapePipelineLabel(run: PipelineRun): string {
  if (run.stats?.etl_status === "completed") return "Published"
  if (run.stats?.etl_status === "not_requested") return "Collection only"
  if (run.status !== "failed") return "—"

  const phase = typeof run.stats?.phase === "string" ? run.stats.phase : ""
  if (phase === "cleaning_reviews") return "Cleaning failed"
  if (phase === "loading_models_and_absa") return "Analysis failed"
  if (phase === "exporting_to_postgres" || phase === "finalizing") {
    return "Publish failed"
  }

  // Legacy runs recorded only "etl". Infer the stage from their last progress.
  if (phase === "etl") {
    const progress = run.stats?.progress_percent
    if (typeof progress !== "number") return "Pipeline failed"
    if (progress >= 92) return "Publish failed"
    if (progress >= 78) return "Analysis failed"
    return "Cleaning failed"
  }
  return "Pipeline failed"
}

export function detectScrapeUrl(value: string): DetectedScrapeUrl {
  try {
    const url = new URL(value)
    if (url.protocol !== "https:") return { source: null, name: "" }
    const hostname = url.hostname.toLowerCase()
    const source = hostname.includes("foodpanda.") ? "foodpanda" : null
    if (!source) return { source: null, name: "" }
    if (
      !/^\/(?:[a-z]{2}\/)?restaurant\/[a-z0-9]{4}\/[^/]+(?:\/reviews)?\/?$/i.test(
        url.pathname
      )
    ) {
      return { source: null, name: "" }
    }
    const ignored = new Set([
      "restaurant",
      "restaurants",
    ])
    const parts = decodeURIComponent(url.pathname)
      .split("/")
      .filter((part) => part && !ignored.has(part.toLowerCase()))
    const normalizedSlug = parts.at(-1) ?? ""
    const name = normalizedSlug
      .replaceAll(/[-_.]+/g, " ")
      .replace(/\b\w/g, (letter) => letter.toUpperCase())
      .trim()
    return { source, name }
  } catch {
    return { source: null, name: "" }
  }
}

export function splitSseBuffer(buffer: string): {
  data: string[]
  remainder: string
} {
  const blocks = buffer.replaceAll("\r\n", "\n").split("\n\n")
  const remainder = blocks.pop() ?? ""
  const data = blocks.flatMap((block) => {
    const lines = block
      .split("\n")
      .filter((line) => line.startsWith("data:"))
      .map((line) => line.slice(5).trimStart())
    return lines.length ? [lines.join("\n")] : []
  })
  return { data, remainder }
}
