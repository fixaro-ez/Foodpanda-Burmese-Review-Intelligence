"use client"

import { KpiCard } from "@/components/dashboard/kpi-card"
import { useKpis } from "@/hooks/use-analytics"
import { useFilterStore } from "@/lib/stores/filters"

function sentimentHealthPresentation(score: number | null | undefined) {
  if (score == null) return { className: undefined, caption: undefined }
  if (score < 50) {
    return {
      className: "text-sentiment-negative-foreground",
      caption: "Low sentiment health",
    }
  }
  if (score < 70) {
    return {
      className: "text-sentiment-neutral-foreground",
      caption: "Moderate sentiment health",
    }
  }
  return {
    className: "text-sentiment-positive-foreground",
    caption: "Healthy sentiment",
  }
}

/** Smooth-scroll to a dashboard panel by element id. */
export function scrollToPanel(id: string) {
  document
    .getElementById(id)
    ?.scrollIntoView({ behavior: "smooth", block: "start" })
}

/** Review Volume and Sentiment Health cards with links to detail panels. */
export function KpiStrip() {
  const entityId = useFilterStore((s) => s.entityId)
  const days = useFilterStore((s) => s.days)

  const { data: kpis, loading } = useKpis(entityId, days)
  const sentimentHealth = sentimentHealthPresentation(kpis?.sentiment_health)
  return (
    <div
      className="grid gap-4 md:grid-cols-2"
      aria-label="Key performance indicators"
    >
      <KpiCard
        label="Review Volume"
        value={kpis?.total_reviews?.toLocaleString() ?? "—"}
        loading={loading}
        delta={kpis?.volume_delta_pct}
        sparkline={kpis?.daily_volumes}
        onClick={() => scrollToPanel("panel-trends")}
        clickLabel="Review Volume: jump to sentiment trend"
      />
      <KpiCard
        label="Sentiment Health"
        value={
          kpis?.sentiment_health != null
            ? `${kpis.sentiment_health.toFixed(0)}/100`
            : "—"
        }
        loading={loading}
        delta={kpis?.sentiment_health_delta}
        formatDelta={(d) => `${d >= 0 ? "+" : ""}${d} pts`}
        valueClassName={sentimentHealth.className}
        caption={sentimentHealth.caption}
        onClick={() => scrollToPanel("panel-aspects")}
        clickLabel="Sentiment Health: jump to aspect breakdown"
      />
    </div>
  )
}
