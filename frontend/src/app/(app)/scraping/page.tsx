"use client"

import { useMemo, useState } from "react"
import {
  ChevronLeft,
  ChevronRight,
  Play,
  RefreshCw,
  Trash2,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { useToast } from "@/components/ui/toast"
import { useApi } from "@/hooks/use-api"
import { api } from "@/lib/api"
import type {
  ScrapeReadiness,
  ScrapeRunHistory,
  ScrapeRunResponse,
  ScrapeRunStatus,
} from "@/lib/types"

const HISTORY_PAGE_SIZE = 10

type RemovalTarget = { id: string; name: string }

function validateFoodpandaUrl(value: string): string | null {
  if (!value.trim()) return null
  try {
    const url = new URL(value.trim())
    const supportedHost =
      url.hostname === "foodpanda.com.mm"
      || url.hostname.endsWith(".foodpanda.com.mm")
    if (url.protocol !== "https:" || !supportedHost) {
      return "Use a complete foodpanda.com.mm HTTPS URL."
    }
    if (!/^\/(?:[a-z]{2}\/)?restaurant\/[a-z0-9]{4}\/[^/]+(?:\/reviews)?\/?$/i.test(url.pathname)) {
      return "Use a Foodpanda restaurant listing URL."
    }
  } catch {
    return "Enter a complete Foodpanda restaurant URL."
  }
  return null
}

function runName(run: ScrapeRunHistory): string {
  const value = run.stats?.entity_name
  return typeof value === "string" && value.trim() ? value : "Branch"
}

function formatStartedAt(value: string): string {
  const normalized = value
    .replace(" ", "T")
    .replace(/([+-]\d{2})$/, "$1:00")
  const parsed = new Date(normalized)
  if (Number.isNaN(parsed.getTime())) {
    return value.slice(0, 16).replace("T", " ")
  }
  return new Intl.DateTimeFormat("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone: "Asia/Yangon",
  }).format(parsed)
}

function pipelineLabel(run: ScrapeRunHistory): string {
  if (run.stats?.etl_status === "completed") return "Published"
  if (run.stats?.etl_status === "not_requested") return "Collection only"
  if (run.status === "failed" && run.stats?.phase === "etl") return "Publish failed"
  return "—"
}

export default function ScrapingPage() {
  const [url, setUrl] = useState("")
  const [name, setName] = useState("")
  const [maxReviews, setMaxReviews] = useState(100)
  const [headless, setHeadless] = useState(true)
  const [fullPipeline, setFullPipeline] = useState(true)
  const [activeRunId, setActiveRunId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [historyPage, setHistoryPage] = useState(0)
  const [pendingRemoval, setPendingRemoval] = useState<RemovalTarget | null>(null)
  const [removing, setRemoving] = useState(false)
  const { toast } = useToast()

  const readiness = useApi<ScrapeReadiness>("/api/scraping/readiness")
  const history = useApi<ScrapeRunHistory[]>("/api/scraping/history?limit=100")
  const validation = useMemo(() => validateFoodpandaUrl(url), [url])
  const systemsReady = Boolean(
    readiness.data?.mongodb_ready
    && readiness.data?.models_ready
    && readiness.data?.postgres_ready
  )
  const unavailableSystems = [
    ["MongoDB", readiness.data?.mongodb_ready],
    ["Models", readiness.data?.models_ready],
    ["PostgreSQL", readiness.data?.postgres_ready],
  ].filter(([, ready]) => ready === false).map(([label]) => label)

  const active = useApi<ScrapeRunStatus>(
    activeRunId ? `/api/scraping/status/${activeRunId}` : "",
    {
      skip: !activeRunId,
      refetchInterval: (query) =>
        ["completed", "failed", "cancelled"].includes(
          query.state.data?.status ?? ""
        ) ? false : 2000,
    }
  )

  const historyRows = history.data ?? []
  const historyPageCount = Math.max(
    1,
    Math.ceil(historyRows.length / HISTORY_PAGE_SIZE)
  )
  const currentHistoryPage = Math.min(historyPage, historyPageCount - 1)
  const visibleHistory = historyRows.slice(
    currentHistoryPage * HISTORY_PAGE_SIZE,
    (currentHistoryPage + 1) * HISTORY_PAGE_SIZE
  )
  async function start() {
    if (!name.trim() || !url.trim() || validation) {
      setError(validation ?? "Branch name and URL are required.")
      return
    }
    setBusy(true)
    setError(null)
    try {
      const response = await api.post<ScrapeRunResponse>("/api/scraping/run", {
        source: "foodpanda",
        url: url.trim(),
        entity_name: name.trim(),
        max_reviews: maxReviews,
        headless,
        run_full_pipeline: fullPipeline,
      })
      setActiveRunId(response.run_id)
      toast({
        title: "Scrape queued",
        variant: "success",
      })
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not start scrape.")
    } finally {
      setBusy(false)
    }
  }

  async function cancelActive() {
    if (!activeRunId) return
    await api.post(`/api/scraping/cancel/${activeRunId}`, {})
    active.refetch()
  }

  async function confirmRemoval() {
    if (!pendingRemoval) return
    setRemoving(true)
    try {
      await api.delete(`/api/scraping/history/${pendingRemoval.id}`)
      if (activeRunId === pendingRemoval.id) setActiveRunId(null)
      history.refetch()
      toast({
        title: "Run removed from history",
        variant: "success",
      })
      setPendingRemoval(null)
    } catch (cause) {
      toast({
        title: "Could not remove item",
        description: cause instanceof Error ? cause.message : undefined,
        variant: "destructive",
      })
    } finally {
      setRemoving(false)
    }
  }

  return (
    <div className="space-y-6 pb-20">
      <h1 className="text-2xl font-bold tracking-tight">Scraping</h1>

      <Card>
        <CardHeader className="flex-row items-center justify-between gap-4 space-y-0 pb-4">
          <CardTitle>New scrape</CardTitle>
          <div className="flex items-center gap-1" aria-live="polite">
            <Badge variant={systemsReady ? "default" : "secondary"}>
              {readiness.loading
                ? "Checking systems"
                : systemsReady
                  ? "Systems ready"
                  : "Setup needed"}
            </Badge>
            <Button
              variant="ghost"
              size="icon"
              aria-label="Refresh system status"
              onClick={readiness.refetch}
            >
              <RefreshCw className="h-4 w-4" />
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {!readiness.loading && unavailableSystems.length > 0 && (
            <p className="text-sm text-destructive">
              {unavailableSystems.join(", ")} unavailable
            </p>
          )}
          <div className="grid gap-4 lg:grid-cols-2">
            <label className="space-y-2">
              <Label htmlFor="branch-url">Restaurant URL</Label>
              <Input
                id="branch-url"
                value={url}
                onChange={(event) => setUrl(event.target.value)}
                placeholder="foodpanda.com.mm/restaurant/…"
                aria-invalid={Boolean(validation)}
              />
              {validation && (
                <p className="text-sm text-destructive">{validation}</p>
              )}
            </label>
            <label className="space-y-2">
              <Label htmlFor="branch-name">Branch name</Label>
              <Input
                id="branch-name"
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="Marrybrown — Shwe Gong Daing"
              />
            </label>
          </div>
          <div className="flex flex-wrap items-end gap-x-6 gap-y-3 border-t pt-4">
            <label className="space-y-2">
              <Label htmlFor="review-limit">Review limit</Label>
              <Input
                id="review-limit"
                className="w-32"
                type="number"
                min={1}
                max={500}
                value={maxReviews}
                onChange={(event) => setMaxReviews(
                  Math.min(500, Math.max(1, Number(event.target.value) || 1))
                )}
              />
            </label>
            <Check label="Browser fallback" checked={headless} onChange={setHeadless} />
            <Check label="Run pipeline" checked={fullPipeline} onChange={setFullPipeline} />
          </div>
          {error && (
            <p role="alert" className="text-sm text-destructive">{error}</p>
          )}
          <Button
            onClick={() => void start()}
            disabled={busy || readiness.data?.ready === false || Boolean(validation)}
          >
            <Play className="h-4 w-4" />
            {busy ? "Starting…" : "Start scrape"}
          </Button>
        </CardContent>
      </Card>

      {activeRunId && (
        <Card>
          <CardHeader><CardTitle>Latest run</CardTitle></CardHeader>
          <CardContent>
            {active.loading ? (
              <Skeleton className="h-24 w-full" />
            ) : active.data ? (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-3">
                  <RunBadge status={active.data.status} />
                  <span className="text-sm text-muted-foreground">
                    {active.data.phase?.replaceAll("_", " ")} · {active.data.progress_percent ?? 0}%
                  </span>
                  {!['completed', 'failed', 'cancelled'].includes(active.data.status) && (
                    <Button size="sm" variant="outline" onClick={() => void cancelActive()}>
                      Cancel run
                    </Button>
                  )}
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-muted">
                  <div
                    className="h-full bg-primary transition-[width]"
                    style={{ width: `${active.data.progress_percent ?? 0}%` }}
                  />
                </div>
                <p className="text-sm">
                  {typeof active.data.stats?.reviews_scraped === "number"
                    ? `${active.data.stats.reviews_scraped} reviews saved`
                    : "Preparing collection"}
                </p>
                {active.data.error && (
                  <p className="text-sm text-destructive">{active.data.error}</p>
                )}
              </div>
            ) : null}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="flex-row items-center justify-between gap-4 space-y-0">
          <CardTitle>Run history</CardTitle>
          <Badge variant="outline">{historyRows.length} runs</Badge>
        </CardHeader>
        <CardContent>
          {history.loading ? (
            <Skeleton className="h-80 w-full" />
          ) : visibleHistory.length ? (
            <>
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Branch</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Started</TableHead>
                      <TableHead className="text-right">Reviews</TableHead>
                      <TableHead>Pipeline</TableHead>
                      <TableHead className="w-24 text-right">Actions</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {visibleHistory.map((run) => {
                      const pipeline = pipelineLabel(run)
                      return (
                        <TableRow key={run.run_id} title={run.error ?? undefined}>
                          <TableCell className="max-w-72 font-medium">
                            <span className="block truncate">{runName(run)}</span>
                          </TableCell>
                          <TableCell><RunBadge status={run.status} /></TableCell>
                          <TableCell className="whitespace-nowrap text-muted-foreground">
                            {formatStartedAt(run.started_at)}
                          </TableCell>
                          <TableCell className="text-right font-mono">
                            {typeof run.stats?.reviews_scraped === "number"
                              ? run.stats.reviews_scraped
                              : "—"}
                          </TableCell>
                          <TableCell>
                            <span className={
                              pipeline === "Published"
                                ? "text-sentiment-positive-foreground"
                                : pipeline === "Publish failed"
                                  ? "text-destructive"
                                  : "text-muted-foreground"
                            }>
                              {pipeline}
                            </span>
                          </TableCell>
                          <TableCell>
                            <div className="flex justify-end gap-1">
                              {run.removable && (
                                <Button
                                  size="icon"
                                  variant="ghost"
                                  className="text-muted-foreground hover:text-destructive"
                                  aria-label={`Remove ${runName(run)} run from history`}
                                  title="Remove from history"
                                  onClick={() => setPendingRemoval({
                                    id: run.run_id,
                                    name: runName(run),
                                  })}
                                >
                                  <Trash2 className="h-4 w-4" />
                                </Button>
                              )}
                            </div>
                          </TableCell>
                        </TableRow>
                      )
                    })}
                  </TableBody>
                </Table>
              </div>
              <div className="mt-4 flex items-center justify-between border-t pt-4">
                <p className="text-sm text-muted-foreground">
                  {currentHistoryPage * HISTORY_PAGE_SIZE + 1}–{Math.min(
                    (currentHistoryPage + 1) * HISTORY_PAGE_SIZE,
                    historyRows.length
                  )} of {historyRows.length}
                </p>
                <div className="flex gap-1">
                  <Button
                    size="icon"
                    variant="outline"
                    aria-label="Previous history page"
                    disabled={currentHistoryPage === 0}
                    onClick={() => setHistoryPage((page) => Math.max(0, page - 1))}
                  >
                    <ChevronLeft className="h-4 w-4" />
                  </Button>
                  <Button
                    size="icon"
                    variant="outline"
                    aria-label="Next history page"
                    disabled={currentHistoryPage >= historyPageCount - 1}
                    onClick={() => setHistoryPage((page) => Math.min(historyPageCount - 1, page + 1))}
                  >
                    <ChevronRight className="h-4 w-4" />
                  </Button>
                </div>
              </div>
            </>
          ) : (
            <EmptyState title="No runs" description="Completed scrapes will appear here." />
          )}
        </CardContent>
      </Card>

      <RemovalDialog
        target={pendingRemoval}
        busy={removing}
        onOpenChange={(open) => { if (!open && !removing) setPendingRemoval(null) }}
        onConfirm={() => void confirmRemoval()}
      />
    </div>
  )
}

function Check({
  label,
  checked,
  onChange,
}: {
  label: string
  checked: boolean
  onChange: (value: boolean) => void
}) {
  return (
    <label className="flex min-h-10 items-center gap-2 text-sm">
      <input
        type="checkbox"
        className="h-4 w-4 accent-primary"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
      />
      {label}
    </label>
  )
}

function RunBadge({ status }: { status: string }) {
  return (
    <Badge
      className="capitalize"
      variant={
        status === "completed"
          ? "default"
          : status === "failed"
            ? "destructive"
            : "secondary"
      }
    >
      {status}
    </Badge>
  )
}

function EmptyState({
  title,
  description,
}: {
  title: string
  description: string
}) {
  return (
    <div className="rounded-lg border border-dashed px-5 py-8 text-center">
      <p className="text-sm font-medium">{title}</p>
      <p className="mx-auto mt-1 max-w-sm text-sm text-muted-foreground">
        {description}
      </p>
    </div>
  )
}

function RemovalDialog({
  target,
  busy,
  onOpenChange,
  onConfirm,
}: {
  target: RemovalTarget | null
  busy: boolean
  onOpenChange: (open: boolean) => void
  onConfirm: () => void
}) {
  return (
    <Dialog open={Boolean(target)} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Remove run from history?</DialogTitle>
          <DialogDescription>
            This removes only the run record for {target?.name ?? "this branch"}. Published reviews and branch analytics stay unchanged.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline" disabled={busy}>Cancel</Button>
          </DialogClose>
          <Button variant="destructive" disabled={busy} onClick={onConfirm}>
            <Trash2 className="h-4 w-4" />
            {busy ? "Removing…" : "Remove"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
