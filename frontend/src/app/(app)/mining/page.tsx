"use client"

import { useState } from "react"
import { Building2, Layers } from "lucide-react"

import { EntityComparisonPicker } from "@/components/analytics/entity-comparison-picker"
import { ComplaintBundlesPanel } from "@/components/mining/association-rules-panel"
import { BranchSegmentsPanel } from "@/components/mining/entity-clusters-panel"
import {
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/components/ui/tabs"
import { useFilterStore } from "@/lib/stores/filters"

export default function MiningPage() {
  const entityId = useFilterStore((state) => state.entityId)
  const days = useFilterStore((state) => state.days)
  const [comparison, setComparison] = useState<{
    primaryEntityId: number | null
    ids: number[]
  }>({ primaryEntityId: null, ids: [] })
  const compareIds =
    comparison.primaryEntityId === entityId ? comparison.ids : []

  return (
    <div className="mx-auto w-full max-w-[96rem] space-y-5 pb-20">
      <header className="flex flex-col gap-3 border-b pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Feedback Patterns</h1>
          <p className="mt-1 max-w-2xl text-sm leading-6 text-muted-foreground">
            Find recurring complaint combinations and branches facing similar
            review pressure.
          </p>
        </div>
        <p className="shrink-0 text-xs text-muted-foreground">
          Last {days}d ·{" "}
          {entityId == null
            ? "all branches"
            : `${1 + compareIds.length} selected ${1 + compareIds.length === 1 ? "branch" : "branches"}`}
        </p>
      </header>

      {entityId != null && (
        <EntityComparisonPicker
          primaryEntityId={entityId}
          selectedIds={compareIds}
          onChange={(ids) => setComparison({ primaryEntityId: entityId, ids })}
          label="Compare branches"
        />
      )}

      <Tabs defaultValue="complaints" className="space-y-5">
        <TabsList
          className="grid w-full grid-cols-2"
          aria-label="Feedback pattern view"
        >
          <TabsTrigger value="complaints" className="gap-2">
            <Layers className="h-4 w-4" aria-hidden="true" />
            Complaint Bundles
          </TabsTrigger>
          <TabsTrigger value="branches" className="gap-2">
            <Building2 className="h-4 w-4" aria-hidden="true" />
            Branch Segments
          </TabsTrigger>
        </TabsList>

        <TabsContent value="complaints" className="mt-0">
          <ComplaintBundlesPanel
            entityId={entityId}
            compareIds={compareIds}
            days={days}
          />
        </TabsContent>
        <TabsContent value="branches" className="mt-0">
          <BranchSegmentsPanel
            entityId={entityId}
            compareIds={compareIds}
            days={days}
          />
        </TabsContent>
      </Tabs>
    </div>
  )
}
