"use client"

import { useMemo, useState } from "react"
import Link from "next/link"
import { AlertTriangle, ArrowRight, ExternalLink, Layers, Quote } from "lucide-react"

import { DataError } from "@/components/data-error"
import { Badge } from "@/components/ui/badge"
import { Skeleton } from "@/components/ui/skeleton"
import { useApi } from "@/hooks/use-api"
import { myanmarLangProps } from "@/lib/myanmar"
import type {
  AssociationRule,
  AssociationRuleResponse,
  AssociationRuleSample,
} from "@/lib/types"
import { ASPECT_LABELS } from "@/lib/types"
import { cn } from "@/lib/utils"

interface ComplaintBundlesPanelProps {
  entityId: number | null
  compareIds: number[]
  days: number
}

interface ComplaintBundle {
  key: string
  aspects: [string, string]
  support: number
  confidence: number
  lift: number
  cooccurrenceCount: number
  samples: AssociationRuleSample[]
  direction: [string, string]
}

function percent(value: number) {
  return `${(value * 100).toFixed(1)}%`
}

function aspectLabel(value: string) {
  return ASPECT_LABELS[value] ?? value.replaceAll("_", " ")
}

function bundleKey(first: string, second: string) {
  return [first, second].sort().join("::")
}

function buildComplaintBundles(rules: AssociationRule[]): ComplaintBundle[] {
  const bundles = new Map<string, ComplaintBundle>()

  for (const rule of rules) {
    const first = rule.antecedent[0]
    const second = rule.consequent[0]
    if (!first || !second) continue

    const key = bundleKey(first, second)
    const existing = bundles.get(key)
    const samples = [...(existing?.samples ?? []), ...(rule.samples ?? [])]
      .filter(
        (sample, index, all) =>
          all.findIndex((candidate) => candidate.feedback_id === sample.feedback_id) ===
          index
      )
      .slice(0, 3)

    if (!existing || rule.confidence > existing.confidence) {
      bundles.set(key, {
        key,
        aspects: [first, second].sort() as [string, string],
        support: Math.max(existing?.support ?? 0, rule.support),
        confidence: rule.confidence,
        lift: Math.max(existing?.lift ?? 0, rule.lift),
        cooccurrenceCount: Math.max(
          existing?.cooccurrenceCount ?? 0,
          rule.cooccurrence_count ?? 0
        ),
        samples,
        direction: [first, second],
      })
    } else {
      existing.support = Math.max(existing.support, rule.support)
      existing.lift = Math.max(existing.lift, rule.lift)
      existing.cooccurrenceCount = Math.max(
        existing.cooccurrenceCount,
        rule.cooccurrence_count ?? 0
      )
      existing.samples = samples
    }
  }

  return [...bundles.values()].sort(
    (left, right) =>
      right.cooccurrenceCount - left.cooccurrenceCount || right.lift - left.lift
  )
}

function BundleDetails({ bundle, days }: { bundle: ComplaintBundle; days: number }) {
  const [source, related] = bundle.direction

  return (
    <aside className="rounded-xl border bg-background p-5 xl:sticky xl:top-24">
      <div className="flex flex-wrap gap-2">
        {bundle.aspects.map((aspect) => (
          <Badge key={aspect} variant="outline" className="border-aspect-border bg-aspect-surface">
            {aspectLabel(aspect)}
          </Badge>
        ))}
      </div>

      <h3 className="mt-4 text-lg font-semibold tracking-tight">
        {bundle.cooccurrenceCount.toLocaleString()} reviews mention both complaints
      </h3>
      <p className="mt-2 text-sm leading-6 text-muted-foreground">
        Among negative reviews mentioning {aspectLabel(source)}, {percent(bundle.confidence)}
        also mention {aspectLabel(related)}.
      </p>

      <dl className="mt-5 grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-border text-sm">
        <div className="bg-card p-3">
          <dt className="text-xs text-muted-foreground">Share of complaints</dt>
          <dd className="mt-1 font-semibold">{percent(bundle.support)}</dd>
        </div>
        <div className="bg-card p-3">
          <dt className="text-xs text-muted-foreground">More often than expected</dt>
          <dd className="mt-1 font-semibold">{bundle.lift.toFixed(2)}×</dd>
        </div>
      </dl>

      <div className="mt-6">
        <h4 className="text-sm font-semibold">Review evidence</h4>
        {bundle.samples.length ? (
          <div className="mt-3 space-y-3">
            {bundle.samples.map((sample) => {
              const href =
                sample.entity_id != null
                  ? `/entities/${sample.entity_id}?days=${days}&aspect=${encodeURIComponent(source)}&review=${encodeURIComponent(sample.feedback_id)}#reviews`
                  : `/entities?days=${days}`

              return (
                <Link
                  key={sample.feedback_id}
                  href={href}
                  className="group block rounded-lg bg-muted/45 p-3 transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <Quote className="h-4 w-4 text-sentiment-negative-foreground" aria-hidden="true" />
                  <p
                    className="mt-2 line-clamp-4 text-sm leading-6"
                    {...myanmarLangProps(sample.review_text)}
                  >
                    {sample.review_text || "Review text is unavailable."}
                  </p>
                  <span
                    className="mt-3 flex items-center gap-1 text-xs font-medium text-primary"
                    {...myanmarLangProps(sample.entity_name)}
                  >
                    {sample.entity_name || "Open review"}
                    <ExternalLink className="h-3 w-3" aria-hidden="true" />
                  </span>
                </Link>
              )
            })}
          </div>
        ) : (
          <p className="mt-2 text-sm text-muted-foreground">
            No review excerpts are available for this bundle.
          </p>
        )}
      </div>
    </aside>
  )
}

export function ComplaintBundlesPanel({
  entityId,
  compareIds,
  days,
}: ComplaintBundlesPanelProps) {
  const [selectedKey, setSelectedKey] = useState<string | null>(null)
  const entityIds = useMemo(
    () =>
      entityId == null
        ? []
        : [entityId, ...compareIds.filter((id) => id !== entityId)],
    [compareIds, entityId]
  )
  const path = useMemo(() => {
    const params = new URLSearchParams({ days: String(days) })
    if (entityIds.length) params.set("entity_ids", entityIds.join(","))
    return `/api/mining/complaint-bundles?${params}`
  }, [days, entityIds])
  const query = useApi<AssociationRuleResponse>(path)
  const bundles = useMemo(
    () => buildComplaintBundles(query.data?.rules ?? []),
    [query.data?.rules]
  )
  const selectedBundle =
    bundles.find((bundle) => bundle.key === selectedKey) ?? bundles[0] ?? null

  if (query.loading) {
    return (
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <Skeleton className="h-[32rem] w-full rounded-xl" />
        <Skeleton className="h-[32rem] w-full rounded-xl" />
      </div>
    )
  }

  if (query.error) {
    return <DataError message={query.error} onRetry={query.refetch} />
  }

  if (!bundles.length) {
    return (
      <div className="flex min-h-80 flex-col items-center justify-center rounded-xl border border-dashed p-8 text-center">
        <Layers className="h-8 w-8 text-muted-foreground" aria-hidden="true" />
        <h2 className="mt-4 text-base font-semibold">No complaint bundles yet</h2>
        <p className="mt-2 max-w-lg text-sm leading-6 text-muted-foreground">
          No pair of negative feedback aspects repeats in this selection. Widen the
          date range or include more branches to reveal recurring combinations.
        </p>
      </div>
    )
  }

  return (
    <section aria-labelledby="complaint-bundles-title" className="space-y-5">
      <div className="flex flex-col gap-3 border-b pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 id="complaint-bundles-title" className="text-lg font-semibold tracking-tight">
            Recurring complaint combinations
          </h2>
          <p className="mt-1 max-w-2xl text-sm leading-6 text-muted-foreground">
            Negative aspects found together in the same Foodpanda review, ranked by
            the number of affected reviews.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Badge variant="secondary">{bundles.length} bundles</Badge>
          <Badge variant="outline">
            {query.data?.meta?.total_transactions.toLocaleString() ?? "0"} negative reviews
          </Badge>
        </div>
      </div>

      {query.data?.meta && !query.data.meta.sufficient_data && (
        <div
          className="flex gap-3 rounded-lg border border-sentiment-neutral/30 bg-sentiment-neutral/10 p-3 text-sm"
          role="status"
        >
          <AlertTriangle
            className="mt-0.5 h-4 w-4 shrink-0 text-sentiment-neutral-foreground"
            aria-hidden="true"
          />
          <p>
            Early signal: only {query.data.meta.total_transactions} negative reviews
            match the current filters. Treat these bundles as leads to investigate.
          </p>
        </div>
      )}

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="overflow-hidden rounded-xl border bg-background">
          {bundles.map((bundle, index) => {
            const selected = bundle.key === selectedBundle?.key
            return (
              <button
                key={bundle.key}
                type="button"
                aria-pressed={selected}
                onClick={() => setSelectedKey(bundle.key)}
                className={cn(
                  "group grid w-full gap-3 border-b p-4 text-left transition-colors last:border-b-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring sm:grid-cols-[2rem_minmax(0,1fr)_auto] sm:items-center",
                  selected ? "bg-primary/10" : "hover:bg-muted/45"
                )}
              >
                <span className="text-sm font-semibold text-muted-foreground">
                  {String(index + 1).padStart(2, "0")}
                </span>
                <span className="min-w-0">
                  <span className="flex flex-wrap items-center gap-2 text-sm font-semibold">
                    <span>{aspectLabel(bundle.aspects[0])}</span>
                    <span className="text-muted-foreground">+</span>
                    <span>{aspectLabel(bundle.aspects[1])}</span>
                  </span>
                  <span className="mt-1 block text-xs text-muted-foreground">
                    {percent(bundle.support)} of negative reviews · {bundle.lift.toFixed(2)}× expected
                  </span>
                </span>
                <span className="flex items-center justify-between gap-3 sm:justify-end">
                  <span className="text-right">
                    <span className="block text-sm font-semibold">
                      {bundle.cooccurrenceCount.toLocaleString()}
                    </span>
                    <span className="block text-xs text-muted-foreground">reviews</span>
                  </span>
                  <ArrowRight
                    className={cn(
                      "h-4 w-4 transition-transform",
                      selected ? "translate-x-0 text-primary" : "text-muted-foreground group-hover:translate-x-0.5"
                    )}
                    aria-hidden="true"
                  />
                </span>
              </button>
            )
          })}
        </div>

        {selectedBundle && <BundleDetails bundle={selectedBundle} days={days} />}
      </div>

      {query.data?.meta?.assumption && (
        <details className="text-xs text-muted-foreground">
          <summary className="cursor-pointer font-medium text-foreground">
            How complaint bundles are calculated
          </summary>
          <p className="mt-2 max-w-3xl leading-5">{query.data.meta.assumption}</p>
        </details>
      )}
    </section>
  )
}
