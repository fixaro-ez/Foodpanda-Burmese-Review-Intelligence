"use client"

import Link from "next/link"
import { AlertTriangle, ArrowDown, ArrowRight, ArrowUp } from "lucide-react"

import { DataError } from "@/components/data-error"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { useBranchPerformance } from "@/hooks/use-analytics"
import { useFilterStore } from "@/lib/stores/filters"
import { cn } from "@/lib/utils"

export function BranchPerformancePanel() {
  const entityId = useFilterStore((state) => state.entityId)
  const days = useFilterStore((state) => state.days)
  const query = useBranchPerformance(entityId, days)
  if (query.loading) return <Skeleton className="h-64 w-full" />
  if (query.error) return <DataError message={query.error} onRetry={query.refetch} />
  const data = query.data
  if (!data || (!data.leaders.length && !data.laggards.length)) {
    return <div className="flex min-h-56 flex-col items-center justify-center rounded-lg border border-dashed p-6 text-center"><p className="font-medium">No eligible mapped branches yet</p><p className="mt-2 max-w-md text-sm text-muted-foreground">A branch needs 10 distinct reviews before it can appear here.</p><Button asChild variant="outline" className="mt-4"><Link href="/scraping">Scrape a branch <ArrowRight className="h-4 w-4" /></Link></Button></div>
  }
  return <div className="space-y-4"><div className="grid gap-5 lg:grid-cols-2"><BranchList title="Leaders" icon={ArrowUp} rows={data.leaders} /><BranchList title="Needs attention" icon={ArrowDown} rows={data.laggards} /></div><div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4"><p className="flex items-center gap-2 text-xs text-muted-foreground"><AlertTriangle className="h-3.5 w-3.5" />{data.low_sample_count} low-sample branches excluded from rank</p><Button asChild variant="outline" size="sm"><Link href="/analytics">Open branch benchmark <ArrowRight className="h-4 w-4" /></Link></Button></div></div>
}

function BranchList({ title, icon: Icon, rows }: { title: string; icon: typeof ArrowUp; rows: Array<{ entity_id: number; entity_name: string; brand_name: string; review_count: number; net_aspect_sentiment: number | null }> }) {
  return <section><h3 className="mb-2 flex items-center gap-2 text-sm font-semibold"><Icon className="h-4 w-4" />{title}</h3><ol className="divide-y rounded-lg border">{rows.map((row) => <li key={row.entity_id}><Link href={`/entities/${row.entity_id}`} className="flex items-center justify-between gap-3 px-3 py-3 hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"><div className="min-w-0"><p className="truncate text-sm font-medium">{row.entity_name}</p><p className="text-xs text-muted-foreground">{row.brand_name} · {row.review_count} reviews</p></div><span className={cn("font-mono text-sm font-semibold", row.net_aspect_sentiment != null && row.net_aspect_sentiment >= 0 ? "text-sentiment-positive" : "text-sentiment-negative")}>{row.net_aspect_sentiment == null ? "—" : `${row.net_aspect_sentiment > 0 ? "+" : ""}${(row.net_aspect_sentiment * 100).toFixed(1)}%`}</span></Link></li>)}</ol></section>
}
