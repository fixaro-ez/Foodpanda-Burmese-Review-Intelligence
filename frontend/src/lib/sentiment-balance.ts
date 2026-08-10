import type { SentimentTrendPoint } from "./types"

export type SentimentGranularity = "week" | "month"

export interface SentimentBalancePoint {
  periodStart: string
  periodEnd: string
  periodLabel: string
  periodRange: string
  positiveCount: number
  neutralCount: number
  negativeCount: number
  negativeValue: number
  aboveTotal: number
  totalReviews: number
}

type SentimentCounts = Pick<
  SentimentBalancePoint,
  "positiveCount" | "neutralCount" | "negativeCount"
>

const monthDayFormatter = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  timeZone: "UTC",
})

const monthYearFormatter = new Intl.DateTimeFormat("en-US", {
  month: "short",
  year: "2-digit",
  timeZone: "UTC",
})

const fullMonthYearFormatter = new Intl.DateTimeFormat("en-US", {
  month: "long",
  year: "numeric",
  timeZone: "UTC",
})

function toIsoDate(date: Date) {
  return date.toISOString().slice(0, 10)
}

function formatMonthYear(date: Date) {
  return monthYearFormatter.format(date).replace(/ (\d{2})$/, " ’$1")
}

function startOfWeek(date: Date) {
  const result = new Date(date)
  const daysSinceMonday = (result.getUTCDay() + 6) % 7
  result.setUTCDate(result.getUTCDate() - daysSinceMonday)
  return result
}

function emptyCounts(): SentimentCounts {
  return { positiveCount: 0, neutralCount: 0, negativeCount: 0 }
}

function addPoint(counts: SentimentCounts, point: SentimentTrendPoint) {
  counts.positiveCount += point.positive_count
  counts.neutralCount += point.neutral_count
  counts.negativeCount += point.negative_count
}

function completePoint(
  periodStart: string,
  periodEnd: string,
  periodLabel: string,
  periodRange: string,
  counts: SentimentCounts
): SentimentBalancePoint {
  const totalReviews =
    counts.positiveCount + counts.neutralCount + counts.negativeCount
  return {
    periodStart,
    periodEnd,
    periodLabel,
    periodRange,
    ...counts,
    negativeValue: -counts.negativeCount,
    aboveTotal: counts.neutralCount + counts.positiveCount,
    totalReviews,
  }
}

export function aggregateSentimentByWeek(
  data: SentimentTrendPoint[]
): SentimentBalancePoint[] {
  const weeks = new Map<string, SentimentCounts>()

  for (const point of data) {
    const date = new Date(`${point.date.slice(0, 10)}T00:00:00Z`)
    if (Number.isNaN(date.getTime())) continue

    const weekKey = toIsoDate(startOfWeek(date))
    const counts = weeks.get(weekKey) ?? emptyCounts()
    addPoint(counts, point)
    weeks.set(weekKey, counts)
  }

  return [...weeks.entries()]
    .sort(([first], [second]) => first.localeCompare(second))
    .map(([periodStart, counts]) => {
      const start = new Date(`${periodStart}T00:00:00Z`)
      const end = new Date(start)
      end.setUTCDate(end.getUTCDate() + 6)
      return completePoint(
        periodStart,
        toIsoDate(end),
        monthDayFormatter.format(start),
        `${monthDayFormatter.format(start)}–${monthDayFormatter.format(end)}`,
        counts
      )
    })
}

export function aggregateSentimentByMonth(
  data: SentimentTrendPoint[]
): SentimentBalancePoint[] {
  const months = new Map<string, SentimentCounts>()

  for (const point of data) {
    const date = new Date(`${point.date.slice(0, 10)}T00:00:00Z`)
    if (Number.isNaN(date.getTime())) continue

    const monthStart = new Date(
      Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), 1)
    )
    const monthKey = toIsoDate(monthStart)
    const counts = months.get(monthKey) ?? emptyCounts()
    addPoint(counts, point)
    months.set(monthKey, counts)
  }

  return [...months.entries()]
    .sort(([first], [second]) => first.localeCompare(second))
    .map(([periodStart, counts]) => {
      const start = new Date(`${periodStart}T00:00:00Z`)
      const end = new Date(start)
      end.setUTCMonth(end.getUTCMonth() + 1)
      end.setUTCDate(0)
      return completePoint(
        periodStart,
        toIsoDate(end),
        formatMonthYear(start),
        fullMonthYearFormatter.format(start),
        counts
      )
    })
}
