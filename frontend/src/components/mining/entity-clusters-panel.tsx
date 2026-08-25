"use client"

import { useMemo, useState } from "react"
import Link from "next/link"
import { AlertTriangle, ExternalLink, ScatterChart } from "lucide-react"

import { DataError } from "@/components/data-error"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { useApi } from "@/hooks/use-api"
import { myanmarLangProps } from "@/lib/myanmar"
import { buildBranchLabelLayout } from "@/lib/mining-visuals"
import type {
  EntityCluster,
  EntityClusterMember,
  EntityClusterResponse,
} from "@/lib/types"
import { cn } from "@/lib/utils"

interface BranchSegmentsPanelProps {
  entityId: number | null
  compareIds: number[]
  days: number
}

interface Segment {
  cluster: EntityCluster
  label: string
  description: string
  color: string
}

interface Scale {
  min: number
  max: number
  map: (value: number) => number
}

const SEGMENT_COLORS = {
  healthy: "var(--sentiment-positive)",
  mixed: "var(--sentiment-neutral)",
  pressure: "var(--sentiment-negative)",
}

function percent(value: number) {
  return `${(value * 100).toFixed(1)}%`
}

function makeScale(
  values: number[],
  outputStart: number,
  outputEnd: number,
  boundedRatio = false
): Scale {
  const min = Math.min(...values)
  const max = Math.max(...values)
  const padding = max === min ? Math.max(Math.abs(max) * 0.1, 0.1) : 0
  const domainMin = boundedRatio ? Math.max(0, min - padding) : Math.max(0, min - padding)
  const domainMax = boundedRatio ? Math.min(1, max + padding) : max + padding

  return {
    min: domainMin,
    max: domainMax,
    map: (value) =>
      outputStart +
      ((value - domainMin) / Math.max(domainMax - domainMin, Number.EPSILON)) *
        (outputEnd - outputStart),
  }
}

function tickValues(scale: Scale) {
  return Array.from({ length: 5 }, (_, index) => {
    const ratio = index / 4
    return scale.min + (scale.max - scale.min) * ratio
  })
}

function describeSegments(clusters: EntityCluster[]): Segment[] {
  const ordered = [...clusters].sort(
    (left, right) => left.centroid.negative_ratio - right.centroid.negative_ratio
  )

  return ordered.map((cluster, index) => {
    if (ordered.length === 1) {
      return {
        cluster,
        label: "Selected branches",
        description: "Branches with similar complaint share and review volume.",
        color: SEGMENT_COLORS.mixed,
      }
    }

    if (index === 0) {
      return {
        cluster,
        label: "Healthier sentiment",
        description: "Lower complaint share relative to this branch set.",
        color: SEGMENT_COLORS.healthy,
      }
    }

    if (index === ordered.length - 1) {
      return {
        cluster,
        label: "Higher complaint pressure",
        description: "Higher complaint share relative to this branch set.",
        color: SEGMENT_COLORS.pressure,
      }
    }

    return {
      cluster,
      label: "Mixed sentiment",
      description: "Sits between the healthier and higher-pressure groups.",
      color: SEGMENT_COLORS.mixed,
    }
  })
}

function BranchSegmentMap({
  segments,
  selectedEntityId,
  onSelect,
}: {
  segments: Segment[]
  selectedEntityId: number | null
  onSelect: (entity: EntityClusterMember) => void
}) {
  const width = 780
  const height = 440
  const margin = { left: 74, right: 28, top: 28, bottom: 64 }
  const entities = segments.flatMap((segment) => segment.cluster.entities)
  const xScale = makeScale(
    entities.map((entity) => entity.negative_ratio),
    margin.left,
    width - margin.right,
    true
  )
  const yScale = makeScale(
    entities.map((entity) => entity.total_reviews),
    height - margin.bottom,
    margin.top
  )
  const labelLayouts = buildBranchLabelLayout(
    entities.map((entity) => ({
      entityId: entity.entity_id,
      name: entity.entity_name,
      x: xScale.map(entity.negative_ratio),
      y: yScale.map(entity.total_reviews),
    })),
    {
      left: margin.left + 4,
      right: width - margin.right - 4,
      top: margin.top + 4,
      bottom: height - margin.bottom - 4,
    }
  )
  const labelByEntityId = new Map(
    labelLayouts.map((label) => [label.entityId, label])
  )

  return (
    <div className="overflow-x-auto rounded-xl border bg-background">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="block min-h-[25rem] min-w-[42rem] w-full"
        role="img"
        aria-label="Branch segment map comparing negative aspect share and review volume"
      >
        {tickValues(xScale).map((tick) => {
          const x = xScale.map(tick)
          return (
            <g key={`x-${tick}`}>
              <line
                x1={x}
                x2={x}
                y1={margin.top}
                y2={height - margin.bottom}
                stroke="var(--border)"
                strokeDasharray="3 5"
              />
              <text
                x={x}
                y={height - margin.bottom + 22}
                textAnchor="middle"
                fill="var(--muted-foreground)"
                className="text-[11px]"
              >
                {percent(tick)}
              </text>
            </g>
          )
        })}

        {tickValues(yScale).map((tick) => {
          const y = yScale.map(tick)
          return (
            <g key={`y-${tick}`}>
              <line
                x1={margin.left}
                x2={width - margin.right}
                y1={y}
                y2={y}
                stroke="var(--border)"
                strokeDasharray="3 5"
              />
              <text
                x={margin.left - 12}
                y={y + 4}
                textAnchor="end"
                fill="var(--muted-foreground)"
                className="text-[11px]"
              >
                {Math.round(tick).toLocaleString()}
              </text>
            </g>
          )
        })}

        {segments.flatMap((segment) =>
          segment.cluster.entities.map((entity) => {
            const x = xScale.map(entity.negative_ratio)
            const y = yScale.map(entity.total_reviews)
            const selected = entity.entity_id === selectedEntityId
            const label = labelByEntityId.get(entity.entity_id)

            return (
              <g
                key={entity.entity_id}
                transform={`translate(${x} ${y})`}
                role="button"
                tabIndex={0}
                aria-label={`${entity.entity_name}, ${percent(entity.negative_ratio)} negative aspect share, ${entity.total_reviews} reviews, ${segment.label}`}
                onMouseEnter={() => onSelect(entity)}
                onFocus={() => onSelect(entity)}
                onClick={() => onSelect(entity)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault()
                    onSelect(entity)
                  }
                }}
                className="cursor-pointer outline-none"
              >
                {label && (
                  <line
                    x1="0"
                    y1="0"
                    x2={label.anchorX - x}
                    y2={label.anchorY - y}
                    stroke={selected ? "var(--foreground)" : "var(--muted-foreground)"}
                    strokeOpacity={selected ? 0.55 : 0.3}
                    strokeWidth="1"
                  />
                )}
                <circle
                  r={selected ? 14 : 10}
                  fill={segment.color}
                  fillOpacity={selected ? 1 : 0.82}
                  stroke={selected ? "var(--foreground)" : "var(--card)"}
                  strokeWidth={selected ? 3 : 2}
                />
                {label && (
                  <g transform={`translate(${label.x - x} ${label.y - y})`}>
                    <rect
                      width={label.width}
                      height={label.height}
                      rx="4"
                      fill="var(--background)"
                      fillOpacity={selected ? 0.98 : 0.88}
                      stroke={selected ? "var(--border)" : "none"}
                    />
                    <text
                      x={label.width / 2}
                      y="14"
                      textAnchor="middle"
                      fill="currentColor"
                      className={cn(
                        "text-[10px]",
                        selected ? "font-semibold" : "font-medium"
                      )}
                      {...myanmarLangProps(entity.entity_name)}
                    >
                      {label.lines.map((line, index) => (
                        <tspan
                          key={`${entity.entity_id}-${line}-${index}`}
                          x={label.width / 2}
                          dy={index === 0 ? 0 : 12}
                        >
                          {line}
                        </tspan>
                      ))}
                    </text>
                  </g>
                )}
              </g>
            )
          })
        )}

        <text
          x={(margin.left + width - margin.right) / 2}
          y={height - 14}
          textAnchor="middle"
          fill="var(--foreground)"
          className="text-xs font-medium"
        >
          Negative aspect share
        </text>
        <text
          transform={`translate(18 ${(margin.top + height - margin.bottom) / 2}) rotate(-90)`}
          textAnchor="middle"
          fill="var(--foreground)"
          className="text-xs font-medium"
        >
          Reviews analyzed
        </text>
      </svg>

      <div className="flex flex-wrap gap-x-5 gap-y-2 border-t px-4 py-3">
        {segments.map((segment) => (
          <span key={segment.cluster.cluster_id} className="flex items-center gap-2 text-xs">
            <span
              className="h-2.5 w-2.5 rounded-full"
              style={{ backgroundColor: segment.color }}
              aria-hidden="true"
            />
            {segment.label} · {segment.cluster.entities.length}
          </span>
        ))}
      </div>
    </div>
  )
}

function BranchDetails({
  entity,
  segment,
  days,
}: {
  entity: EntityClusterMember
  segment: Segment
  days: number
}) {
  return (
    <aside className="rounded-xl border bg-background p-5 xl:sticky xl:top-24">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3
            className="text-lg font-semibold tracking-tight"
            {...myanmarLangProps(entity.entity_name)}
          >
            {entity.entity_name}
          </h3>
          <p className="mt-1 text-xs capitalize text-muted-foreground">{entity.platform}</p>
        </div>
        <Badge
          variant="outline"
          style={{ borderColor: segment.color, color: segment.color }}
        >
          {segment.label}
        </Badge>
      </div>

      <p className="mt-4 text-sm leading-6 text-muted-foreground">
        {segment.description} Segments are relative to the branches in the current
        filter, not a universal performance grade.
      </p>

      <dl className="mt-5 space-y-3 text-sm">
        <div className="flex items-center justify-between gap-4 border-b pb-3">
          <dt className="text-muted-foreground">Negative aspect share</dt>
          <dd className="font-semibold text-sentiment-negative-foreground">
            {percent(entity.negative_ratio)}
          </dd>
        </div>
        <div className="flex items-center justify-between gap-4 border-b pb-3">
          <dt className="text-muted-foreground">Positive aspect share</dt>
          <dd className="font-semibold text-sentiment-positive-foreground">
            {percent(entity.positive_ratio)}
          </dd>
        </div>
        <div className="flex items-center justify-between gap-4 border-b pb-3">
          <dt className="text-muted-foreground">Reviews analyzed</dt>
          <dd className="font-semibold">{entity.total_reviews.toLocaleString()}</dd>
        </div>
        <div className="flex items-center justify-between gap-4">
          <dt className="text-muted-foreground">Model confidence</dt>
          <dd className="font-semibold">{percent(entity.avg_confidence)}</dd>
        </div>
      </dl>

      <Button asChild variant="outline" className="mt-6 w-full">
        <Link href={`/entities/${entity.entity_id}?days=${days}#reviews`}>
          View branch reviews
          <ExternalLink className="h-4 w-4" aria-hidden="true" />
        </Link>
      </Button>
    </aside>
  )
}

export function BranchSegmentsPanel({
  entityId,
  compareIds,
  days,
}: BranchSegmentsPanelProps) {
  const [selectedEntityId, setSelectedEntityId] = useState<number | null>(null)
  const entityIds = useMemo(
    () =>
      entityId == null
        ? []
        : [entityId, ...compareIds.filter((id) => id !== entityId)],
    [compareIds, entityId]
  )
  const path = useMemo(() => {
    const params = new URLSearchParams({
      days: String(days),
      algorithm: "kmeans",
      k: "3",
      x_axis: "negative_ratio",
      y_axis: "total_reviews",
    })
    if (entityIds.length) params.set("entity_ids", entityIds.join(","))
    return `/api/mining/clusters?${params}`
  }, [days, entityIds])
  const query = useApi<EntityClusterResponse>(path)
  const segments = useMemo(
    () => describeSegments(query.data?.clusters ?? []),
    [query.data?.clusters]
  )
  const selectedEntity =
    segments
      .flatMap((segment) => segment.cluster.entities)
      .find((entity) => entity.entity_id === selectedEntityId) ??
    segments[0]?.cluster.entities[0] ??
    null
  const selectedSegment = selectedEntity
    ? segments.find((segment) =>
        segment.cluster.entities.some(
          (entity) => entity.entity_id === selectedEntity.entity_id
        )
      ) ?? null
    : null

  if (query.loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-32 w-full rounded-xl" />
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
          <Skeleton className="h-[30rem] w-full rounded-xl" />
          <Skeleton className="h-[30rem] w-full rounded-xl" />
        </div>
      </div>
    )
  }

  if (query.error) {
    return <DataError message={query.error} onRetry={query.refetch} />
  }

  if (query.data?.meta && !query.data.meta.sufficient_data) {
    return (
      <div
        className="flex min-h-80 flex-col items-center justify-center rounded-xl border border-sentiment-neutral/30 bg-sentiment-neutral/5 p-8 text-center"
        role="status"
      >
        <AlertTriangle
          className="h-8 w-8 text-sentiment-neutral-foreground"
          aria-hidden="true"
        />
        <h2 className="mt-4 text-base font-semibold">Add more branches to form segments</h2>
        <p className="mt-2 max-w-lg text-sm leading-6 text-muted-foreground">
          This selection contains {query.data.meta.total_entities} eligible branches.
          Branch Segments needs at least three. Add comparison branches or clear the
          branch filter to segment all branches.
        </p>
      </div>
    )
  }

  if (!segments.length || !selectedEntity || !selectedSegment) {
    return (
      <div className="flex min-h-80 flex-col items-center justify-center rounded-xl border border-dashed p-8 text-center">
        <ScatterChart className="h-8 w-8 text-muted-foreground" aria-hidden="true" />
        <h2 className="mt-4 text-base font-semibold">No branches to segment</h2>
        <p className="mt-2 max-w-md text-sm leading-6 text-muted-foreground">
          Widen the date range to include branches with analyzed Foodpanda reviews.
        </p>
      </div>
    )
  }

  return (
    <section aria-labelledby="branch-segments-title" className="space-y-5">
      <div className="flex flex-col gap-3 border-b pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 id="branch-segments-title" className="text-lg font-semibold tracking-tight">
            Branches with similar review pressure
          </h2>
          <p className="mt-1 max-w-2xl text-sm leading-6 text-muted-foreground">
            Groups branches by negative aspect share and review volume so operating
            teams can scan comparable branch conditions.
          </p>
        </div>
        <Badge variant="outline">
          {query.data?.meta?.total_entities ?? 0} branches analyzed
        </Badge>
      </div>

      <div className="grid overflow-hidden rounded-xl border bg-background md:grid-cols-3">
        {segments.map((segment) => (
          <button
            key={segment.cluster.cluster_id}
            type="button"
            onClick={() => {
              const firstEntity = segment.cluster.entities[0]
              if (firstEntity) setSelectedEntityId(firstEntity.entity_id)
            }}
            className={cn(
              "p-4 text-left transition-colors hover:bg-muted/45 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring md:border-r md:last:border-r-0",
              selectedSegment.cluster.cluster_id === segment.cluster.cluster_id &&
                "bg-muted/45"
            )}
          >
            <span className="flex items-center gap-2 text-sm font-semibold">
              <span
                className="h-2.5 w-2.5 rounded-full"
                style={{ backgroundColor: segment.color }}
                aria-hidden="true"
              />
              {segment.label}
            </span>
            <span className="mt-2 block text-2xl font-semibold tracking-tight">
              {segment.cluster.entities.length}
            </span>
            <span className="mt-1 block text-xs text-muted-foreground">
              branches · {percent(segment.cluster.centroid.negative_ratio)} average negative share
            </span>
          </button>
        ))}
      </div>

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <BranchSegmentMap
          segments={segments}
          selectedEntityId={selectedEntity.entity_id}
          onSelect={(entity) => setSelectedEntityId(entity.entity_id)}
        />
        <BranchDetails entity={selectedEntity} segment={selectedSegment} days={days} />
      </div>

      <details className="text-xs text-muted-foreground">
        <summary className="cursor-pointer font-medium text-foreground">
          How branch segments are calculated
        </summary>
        <p className="mt-2 max-w-3xl leading-5">
          Three groups are generated from negative aspect share and distinct review
          count after normalization. Labels describe each group relative to the current
          selection. {query.data?.meta?.assumption}
        </p>
      </details>
    </section>
  )
}
