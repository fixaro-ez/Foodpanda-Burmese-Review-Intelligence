"use client"

import Link from "next/link"
import { useMemo, useState } from "react"
import { AlertTriangle, ArrowRight, Info } from "lucide-react"

import { BranchSelector, BrandSelect, DaysSelect } from "./brand-analysis-selectors"
import { DataError } from "@/components/data-error"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { useBrandBenchmark, useBranchBenchmark, useBrands } from "@/hooks/use-analytics"
import { ASPECT_LABELS, type BenchmarkAspectCell } from "@/lib/types"
import { cn } from "@/lib/utils"

const ASPECTS = Object.keys(ASPECT_LABELS)

export function BenchmarkPanel() {
  return (
    <Tabs defaultValue="brands" className="space-y-5">
      <TabsList aria-label="Benchmark mode">
        <TabsTrigger value="brands">Brand vs brand</TabsTrigger>
        <TabsTrigger value="branches">Branches within brand</TabsTrigger>
      </TabsList>
      <TabsContent value="brands" className="mt-0"><BrandBenchmark /></TabsContent>
      <TabsContent value="branches" className="mt-0"><BranchBenchmark /></TabsContent>
    </Tabs>
  )
}

function BrandBenchmark() {
  const brandsQuery = useBrands()
  const brands = useMemo(() => brandsQuery.data?.brands ?? [], [brandsQuery.data])
  const [brandAId, setBrandAId] = useState<number | null>(null)
  const [brandBId, setBrandBId] = useState<number | null>(null)
  const [branchAIds, setBranchAIds] = useState<number[]>([])
  const [branchBIds, setBranchBIds] = useState<number[]>([])
  const [days, setDays] = useState(30)
  const aId = brandAId ?? brands[0]?.brand_id ?? null
  const bId = brandBId ?? brands[1]?.brand_id ?? null
  const brandA = brands.find((brand) => brand.brand_id === aId)
  const brandB = brands.find((brand) => brand.brand_id === bId)
  const selectedA = branchAIds.length ? branchAIds : brandA?.branches.map((branch) => branch.entity_id) ?? []
  const selectedB = branchBIds.length ? branchBIds : brandB?.branches.map((branch) => branch.entity_id) ?? []
  const ready = aId != null && bId != null && aId !== bId && selectedA.length > 0 && selectedB.length > 0
  const query = useBrandBenchmark(aId, bId, selectedA, selectedB, days, { skip: !ready })

  if (brandsQuery.loading) return <Skeleton className="h-[32rem] w-full" />
  if (brandsQuery.error) return <DataError message={brandsQuery.error} onRetry={brandsQuery.refetch} />
  if (brands.length < 2) return <MappingEmpty message="Map at least two brands to compare them." />

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader>
          <CardTitle>Comparison set</CardTitle>
          <CardDescription>Exactly two brands. Include only the branches that belong in this decision.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-5 lg:grid-cols-[1fr_1fr_180px]">
          <div className="space-y-4 rounded-xl border p-4">
            <BrandSelect label="Brand A" brands={brands} value={aId} exclude={bId} onChange={(id) => { setBrandAId(id); setBranchAIds([]) }} />
            <BranchSelector brand={brandA} selected={selectedA} onChange={setBranchAIds} />
          </div>
          <div className="space-y-4 rounded-xl border p-4">
            <BrandSelect label="Brand B" brands={brands} value={bId} exclude={aId} onChange={(id) => { setBrandBId(id); setBranchBIds([]) }} />
            <BranchSelector brand={brandB} selected={selectedB} onChange={setBranchBIds} />
          </div>
          <DaysSelect value={days} onChange={setDays} />
        </CardContent>
      </Card>
      {query.error ? <DataError message={query.error} onRetry={query.refetch} /> : query.loading ? (
        <Skeleton className="h-[28rem] w-full" />
      ) : query.data ? (
        <>
          <Card>
            <CardHeader><CardTitle>Review intelligence scorecard</CardTitle><CardDescription>Low-sample brands stay visible without winner claims.</CardDescription></CardHeader>
            <CardContent><MetricTable rows={query.data.brands.map((brand) => ({
              id: brand.brand_id, name: brand.brand_name, reviews: brand.review_count,
              observations: brand.observation_count, net: brand.net_aspect_sentiment,
              share: brand.review_share, confidence: brand.avg_confidence,
              eligible: brand.eligible, warning: brand.warning,
            }))} /></CardContent>
          </Card>
          <AspectMatrix owners={query.data.brands.map((brand) => ({ id: brand.brand_id, name: brand.brand_name }))} cells={query.data.aspects} />
          <Insights insights={query.data.insights.map((insight) => ({ ...insight, leader: query.data!.brands.find((brand) => brand.brand_id === insight.leader_id)?.brand_name ?? "Leader", laggard: query.data!.brands.find((brand) => brand.brand_id === insight.laggard_id)?.brand_name ?? "Laggard" }))} assumptions={query.data.meta.assumptions} />
        </>
      ) : null}
    </div>
  )
}

function BranchBenchmark() {
  const brandsQuery = useBrands()
  const brands = useMemo(() => brandsQuery.data?.brands ?? [], [brandsQuery.data])
  const [brandId, setBrandId] = useState<number | null>(null)
  const [branchIds, setBranchIds] = useState<number[]>([])
  const [days, setDays] = useState(30)
  const [focus, setFocus] = useState<number[]>([])
  const selectedBrandId = brandId ?? brands[0]?.brand_id ?? null
  const brand = brands.find((item) => item.brand_id === selectedBrandId)
  const selected = branchIds.length ? branchIds : brand?.branches.map((branch) => branch.entity_id) ?? []
  const query = useBranchBenchmark(selectedBrandId, selected, days, { skip: selected.length < 2 })

  if (brandsQuery.loading) return <Skeleton className="h-[32rem] w-full" />
  if (brandsQuery.error) return <DataError message={brandsQuery.error} onRetry={brandsQuery.refetch} />
  if (!brands.length) return <MappingEmpty message="Scrape branches, then create a brand mapping to compare them." />

  const eligible = query.data?.branches.filter((branch) => branch.eligible) ?? []
  const lowSample = query.data?.branches.filter((branch) => !branch.eligible) ?? []
  const focused = eligible.filter((branch) => focus.includes(branch.entity_id))
  function toggleFocus(id: number) {
    setFocus((current) => current.includes(id) ? current.filter((item) => item !== id) : [...current.slice(-1), id])
  }

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader><CardTitle>Branch comparison set</CardTitle><CardDescription>All mapped branches are included initially. At least two are required.</CardDescription></CardHeader>
        <CardContent className="grid gap-5 lg:grid-cols-[1fr_1fr_180px]">
          <BrandSelect label="Brand" brands={brands} value={selectedBrandId} onChange={(id) => { setBrandId(id); setBranchIds([]); setFocus([]) }} />
          <BranchSelector brand={brand} selected={selected} onChange={(ids) => { setBranchIds(ids); setFocus([]) }} />
          <DaysSelect value={days} onChange={setDays} />
        </CardContent>
      </Card>
      {selected.length < 2 ? <MappingEmpty message="Select at least two mapped branches." /> : query.error ? (
        <DataError message={query.error} onRetry={query.refetch} />
      ) : query.loading ? <Skeleton className="h-[32rem] w-full" /> : query.data ? (
        <>
          <Card>
            <CardHeader><CardTitle>Eligible branch leaderboard</CardTitle><CardDescription>Select exactly two rows for a focused head-to-head. Ranking requires 10 distinct reviews.</CardDescription></CardHeader>
            <CardContent>
              {eligible.length ? <div className="overflow-x-auto"><Table><TableHeader><TableRow><TableHead className="w-16">Rank</TableHead><TableHead>Branch</TableHead><TableHead className="w-24">Focus</TableHead><TableHead className="text-right">Reviews</TableHead><TableHead className="text-right">Observations</TableHead><TableHead className="text-right">Net sentiment</TableHead><TableHead className="text-right">Review share</TableHead></TableRow></TableHeader><TableBody>
                {eligible.map((branch) => <TableRow key={branch.entity_id} className={cn(focus.includes(branch.entity_id) && "bg-primary/10")}><TableCell>#{branch.rank}</TableCell><TableCell className="font-medium"><Link href={`/entities/${branch.entity_id}?days=${days}`} className="rounded underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">{branch.entity_name}</Link></TableCell><TableCell><Button type="button" size="sm" variant={focus.includes(branch.entity_id) ? "default" : "outline"} aria-pressed={focus.includes(branch.entity_id)} aria-label={`${focus.includes(branch.entity_id) ? "Remove" : "Add"} ${branch.entity_name} ${focus.includes(branch.entity_id) ? "from" : "to"} focused comparison`} onClick={() => toggleFocus(branch.entity_id)}>{focus.includes(branch.entity_id) ? "Selected" : "Select"}</Button></TableCell><TableCell className="text-right font-mono">{branch.review_count}</TableCell><TableCell className="text-right font-mono">{branch.observation_count}</TableCell><TableCell className={cn("text-right font-mono", tone(branch.net_aspect_sentiment))}>{percent(branch.net_aspect_sentiment, true)}</TableCell><TableCell className="text-right font-mono">{percent(branch.review_share)}</TableCell></TableRow>)}
              </TableBody></Table></div> : <p className="rounded-lg border border-dashed p-8 text-center text-sm text-muted-foreground">No branch has reached 10 reviews yet. Metrics remain available below.</p>}
            </CardContent>
          </Card>
          {focused.length === 2 && <Card><CardHeader><CardTitle>Focused head-to-head</CardTitle><CardDescription>{focused[0].entity_name} vs {focused[1].entity_name}</CardDescription></CardHeader><CardContent><MetricTable rows={focused.map((branch) => ({ id: branch.entity_id, name: branch.entity_name, reviews: branch.review_count, observations: branch.observation_count, net: branch.net_aspect_sentiment, share: branch.review_share, confidence: branch.avg_confidence, eligible: true, warning: null }))} /></CardContent></Card>}
          <AspectMatrix owners={query.data.branches.map((branch) => ({ id: branch.entity_id, name: branch.entity_name }))} cells={query.data.aspects.map((cell) => ({ ...cell, owner_id: cell.entity_id }))} days={days} />
          {lowSample.length > 0 && <Card><CardHeader><CardTitle>Low-sample branches</CardTitle><CardDescription>Visible for monitoring, intentionally unranked.</CardDescription></CardHeader><CardContent><MetricTable rows={lowSample.map((branch) => ({ id: branch.entity_id, name: branch.entity_name, reviews: branch.review_count, observations: branch.observation_count, net: branch.net_aspect_sentiment, share: branch.review_share, confidence: branch.avg_confidence, eligible: false, warning: branch.warning }))} /></CardContent></Card>}
          <Insights insights={query.data.insights.map((insight) => ({ ...insight, leader: query.data!.branches.find((branch) => branch.entity_id === insight.leader_entity_id)?.entity_name ?? "Leader", laggard: query.data!.branches.find((branch) => branch.entity_id === insight.laggard_entity_id)?.entity_name ?? "Laggard" }))} assumptions={query.data.meta.assumptions} />
        </>
      ) : null}
    </div>
  )
}

type MetricRow = { id: number; name: string; reviews: number; observations: number; net: number | null; share: number; confidence: number | null; eligible: boolean; warning: string | null }

function MetricTable({ rows }: { rows: MetricRow[] }) {
  return <div className="overflow-x-auto"><Table><TableHeader><TableRow><TableHead>Name</TableHead><TableHead className="text-right">Reviews</TableHead><TableHead className="text-right">Observations</TableHead><TableHead className="text-right">Net sentiment</TableHead><TableHead className="text-right">Review share</TableHead><TableHead className="text-right">Confidence</TableHead></TableRow></TableHeader><TableBody>{rows.map((row) => <TableRow key={row.id}><TableCell><div className="font-medium">{row.name}</div>{row.warning && <div className="mt-1 flex items-center gap-1 text-xs text-alert-warning"><AlertTriangle className="h-3 w-3" />{row.warning}</div>}</TableCell><TableCell className="text-right font-mono">{row.reviews}</TableCell><TableCell className="text-right font-mono">{row.observations}</TableCell><TableCell className={cn("text-right font-mono", tone(row.net))}>{percent(row.net, true)}</TableCell><TableCell className="text-right font-mono">{percent(row.share)}</TableCell><TableCell className="text-right font-mono">{percent(row.confidence)}</TableCell></TableRow>)}</TableBody></Table></div>
}

function AspectMatrix({ owners, cells, days }: { owners: Array<{ id: number; name: string }>; cells: BenchmarkAspectCell[]; days?: number }) {
  return <Card><CardHeader><CardTitle>Five-aspect heatmap</CardTitle><CardDescription>Cells with fewer than five observations are muted and excluded from claims.</CardDescription></CardHeader><CardContent><div className="overflow-x-auto"><Table><TableHeader><TableRow><TableHead className="sticky left-0 bg-card">Aspect</TableHead>{owners.map((owner) => <TableHead key={owner.id} className="min-w-40 text-right">{owner.name}</TableHead>)}</TableRow></TableHeader><TableBody>{ASPECTS.map((aspect) => <TableRow key={aspect}><TableCell className="sticky left-0 bg-card font-medium">{ASPECT_LABELS[aspect]}</TableCell>{owners.map((owner) => { const cell = cells.find((item) => item.owner_id === owner.id && item.aspect === aspect); const value = cell?.net_aspect_sentiment ?? null; const content = <div className={cn("rounded-md px-3 py-2 text-right font-mono", cell?.eligible ? heat(value) : "bg-muted text-muted-foreground")}><div>{percent(value, true)}</div><div className="text-[10px] opacity-70">n={cell?.observation_count ?? 0}</div></div>; return <TableCell key={owner.id}>{days ? <Link href={`/entities/${owner.id}?days=${days}&aspect=${aspect}`} className="block rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">{content}</Link> : content}</TableCell> })}</TableRow>)}</TableBody></Table></div></CardContent></Card>
}

function Insights({ insights, assumptions }: { insights: Array<{ kind: "advantage" | "vulnerability"; aspect: string; leader: string; laggard: string; delta: number }>; assumptions: string[] }) {
  return <Card><CardHeader><CardTitle>Evidence-guarded gaps</CardTitle><CardDescription>Only eligible samples and gaps of at least 10 points appear.</CardDescription></CardHeader><CardContent className="space-y-4">{insights.length ? <div className="grid gap-3 md:grid-cols-2">{insights.map((insight) => { const vulnerability = insight.kind === "vulnerability"; return <article key={`${insight.kind}-${insight.aspect}-${insight.leader}-${insight.laggard}`} className={cn("rounded-xl border p-4", vulnerability ? "border-sentiment-negative/30 bg-sentiment-negative/[0.04]" : "border-sentiment-positive/30 bg-sentiment-positive/[0.04]")}><Badge variant="outline">{vulnerability ? "Vulnerability" : "Advantage"}</Badge><p className="mt-3 font-medium">{ASPECT_LABELS[insight.aspect] ?? insight.aspect}</p><p className="mt-1 text-sm text-muted-foreground">{vulnerability ? `${insight.laggard} trails ${insight.leader}` : `${insight.leader} leads ${insight.laggard}`}</p><p className={cn("mt-3 font-mono text-xl font-semibold", vulnerability ? "text-sentiment-negative" : "text-sentiment-positive")}>{percent(insight.delta, true)}</p></article> })}</div> : <p className="rounded-lg border border-dashed p-8 text-center text-sm text-muted-foreground">No eligible aspect gap reaches the claim threshold.</p>}<details className="rounded-lg border px-4 py-3 text-sm"><summary className="cursor-pointer font-medium">Metric assumptions</summary><ul className="mt-3 space-y-2 text-xs text-muted-foreground">{assumptions.map((item) => <li key={item} className="flex gap-2"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />{item}</li>)}</ul></details></CardContent></Card>
}

function MappingEmpty({ message }: { message: string }) { return <Card><CardContent className="flex min-h-64 flex-col items-center justify-center p-8 text-center"><p className="font-medium">Benchmark setup needed</p><p className="mt-2 max-w-lg text-sm text-muted-foreground">{message}</p><Button asChild className="mt-5"><Link href="/entities#brand-mappings">Open brand mapping <ArrowRight className="h-4 w-4" /></Link></Button></CardContent></Card> }
function percent(value: number | null, signed = false) { if (value == null) return "—"; return `${signed && value > 0 ? "+" : ""}${(value * 100).toFixed(1)}%` }
function tone(value: number | null) { return value == null ? "text-muted-foreground" : value >= 0 ? "text-sentiment-positive" : "text-sentiment-negative" }
function heat(value: number | null) { return value == null ? "bg-muted" : value >= 0.35 ? "bg-sentiment-positive/20 text-sentiment-positive" : value >= 0 ? "bg-sentiment-positive/10" : value <= -0.35 ? "bg-sentiment-negative/20 text-sentiment-negative" : "bg-sentiment-negative/10" }
