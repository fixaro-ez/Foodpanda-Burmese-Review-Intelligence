"use client"

import { useMemo, useState } from "react"
import { Link2, Loader2, Pencil, Plus, Trash2 } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useBrands } from "@/hooks/use-analytics"
import { api } from "@/lib/api"
import { myanmarLangProps } from "@/lib/myanmar"
import type { Brand, BrandWrite, EntitySentimentOverview } from "@/lib/types"

function brandMappingError(cause: unknown, fallback: string) {
  if (
    cause instanceof TypeError &&
    /fetch|load failed|network/i.test(cause.message)
  ) {
    return "The brand mapping service did not respond. Refresh the page and try again."
  }
  return cause instanceof Error ? cause.message : fallback
}

export function BrandMappingSettings({ entities }: { entities: EntitySentimentOverview[] }) {
  const query = useBrands()
  const [editing, setEditing] = useState<Brand | "new" | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const brands = query.data?.brands ?? []

  async function remove(brand: Brand) {
    if (!window.confirm(`Delete the mapping for ${brand.brand_name}?`)) return
    setBusy(true); setError(null)
    try { await api.delete(`/api/brands/${brand.brand_id}`); query.refetch() }
    catch (cause) { setError(brandMappingError(cause, "Could not delete mapping.")) }
    finally { setBusy(false) }
  }

  return <Card id="brand-mappings" className="scroll-mt-24"><CardHeader className="gap-4 sm:flex-row sm:items-start sm:justify-between"><div><CardTitle className="flex items-center gap-2"><Link2 className="h-5 w-5 text-primary" />Brand mapping</CardTitle><CardDescription className="mt-1">Group scraped Foodpanda branches under a shared brand. Each branch can belong to only one brand.</CardDescription></div><Button onClick={() => setEditing("new")} disabled={busy}><Plus className="h-4 w-4" />Add brand</Button></CardHeader><CardContent>
    {error && <p className="mb-4 rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-sm text-destructive">{error}</p>}
    {query.loading ? <div className="flex h-28 items-center justify-center"><Loader2 className="h-5 w-5 animate-spin" /></div> : query.error ? <p className="rounded-lg border border-dashed p-6 text-center text-sm text-destructive">{query.error}</p> : brands.length ? <div className="divide-y rounded-xl border">{brands.map((brand) => <article key={brand.brand_id} className="p-4"><div className="flex items-start justify-between gap-3"><div><h3 className="font-semibold" {...myanmarLangProps(brand.brand_name)}>{brand.brand_name}</h3><p className="mt-1 text-xs text-muted-foreground">{brand.branches.length} mapped {brand.branches.length === 1 ? "branch" : "branches"}</p></div><div className="flex gap-1"><Button variant="ghost" size="icon" aria-label={`Edit ${brand.brand_name}`} onClick={() => setEditing(brand)}><Pencil className="h-4 w-4" /></Button><Button variant="ghost" size="icon" aria-label={`Delete ${brand.brand_name}`} onClick={() => void remove(brand)}><Trash2 className="h-4 w-4" /></Button></div></div><div className="mt-3 flex flex-wrap gap-2">{brand.branches.map((branch) => <Badge key={branch.entity_id} variant="secondary" {...myanmarLangProps(branch.entity_name)}>{branch.entity_name}</Badge>)}</div></article>)}</div> : <p className="rounded-xl border border-dashed p-8 text-center text-sm text-muted-foreground">No brands mapped yet. Scrape branches first, then group them here.</p>}
    {editing && <BrandDialog key={editing === "new" ? "new" : editing.brand_id} editing={editing} entities={entities} brands={brands} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); query.refetch() }} />}
  </CardContent></Card>
}

function BrandDialog({ editing, entities, brands, onClose, onSaved }: { editing: Brand | "new"; entities: EntitySentimentOverview[]; brands: Brand[]; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(editing === "new" ? "" : editing.brand_name)
  const [branchIds, setBranchIds] = useState<number[]>(editing === "new" ? [] : editing.branches.map((branch) => branch.entity_id))
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const assignment = useMemo(() => new Map(brands.flatMap((brand) => brand.branches.map((branch) => [branch.entity_id, { id: brand.brand_id, name: brand.brand_name }] as const))), [brands])
  const editingId = editing === "new" ? null : editing.brand_id

  async function save() {
    if (!name.trim() || !branchIds.length) { setError("Brand name and at least one branch are required."); return }
    setSaving(true); setError(null)
    const body: BrandWrite = { brand_name: name.trim(), branch_entity_ids: branchIds }
    try { if (editing === "new") await api.post("/api/brands", body); else await api.put(`/api/brands/${editing.brand_id}`, body); onSaved() }
    catch (cause) { setError(brandMappingError(cause, "Could not save mapping.")) }
    finally { setSaving(false) }
  }

  return <Dialog open onOpenChange={(open) => !open && onClose()}><DialogContent><DialogHeader><DialogTitle>{editing === "new" ? "Add brand" : "Edit brand"}</DialogTitle><DialogDescription>Mappings are manual and shared across analysts after a branch has been exported.</DialogDescription></DialogHeader><div className="mt-5 space-y-5"><label className="block space-y-2 text-sm"><span className="font-medium">Brand name</span><input value={name} onChange={(event) => setName(event.target.value)} className="h-10 w-full rounded-md border bg-background px-3 outline-none focus:ring-2 focus:ring-ring" placeholder="e.g. Acme Burger" /></label><fieldset className="space-y-2"><legend className="text-sm font-medium">Foodpanda branches</legend><div className="max-h-64 space-y-1 overflow-y-auto rounded-lg border p-2">{entities.length ? entities.map((entity) => { const owner = assignment.get(entity.entity_id); const disabled = !!owner && owner.id !== editingId; return <label key={entity.entity_id} className={`flex items-start gap-3 rounded-md px-2 py-2 text-sm ${disabled ? "cursor-not-allowed opacity-55" : "cursor-pointer hover:bg-muted"}`}><input type="checkbox" className="mt-0.5 h-4 w-4 accent-primary" disabled={disabled} checked={branchIds.includes(entity.entity_id)} onChange={() => setBranchIds((current) => current.includes(entity.entity_id) ? current.filter((id) => id !== entity.entity_id) : [...current, entity.entity_id])} /><span><span {...myanmarLangProps(entity.entity_name)}>{entity.entity_name}</span>{disabled && <span className="block text-xs text-muted-foreground">Assigned to {owner.name}</span>}</span></label> }) : <p className="p-3 text-sm text-muted-foreground">No exported Foodpanda branches are available.</p>}</div></fieldset>{error && <p className="text-sm text-destructive">{error}</p>}</div><DialogFooter><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={() => void save()} disabled={saving}>{saving && <Loader2 className="h-4 w-4 animate-spin" />}Save mapping</Button></DialogFooter></DialogContent></Dialog>
}
