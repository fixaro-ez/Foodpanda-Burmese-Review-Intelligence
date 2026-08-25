"use client"

import { useState } from "react"
import Link from "next/link"
import { useQueryClient } from "@tanstack/react-query"
import { Trash2 } from "lucide-react"

import { BrandMappingSettings } from "@/components/analytics/brand-mapping-settings"
import { DeleteEntityDialog } from "@/components/entities/delete-entity-dialog"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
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
import { useEntitySentiments } from "@/hooks/use-analytics"
import { myanmarLangProps } from "@/lib/myanmar"
import { paginate } from "@/lib/pagination"
import { useFilterStore } from "@/lib/stores/filters"
import type { DeleteEntityResponse, EntitySentimentOverview } from "@/lib/types"

const ENTITY_PAGE_SIZE = 5

export default function EntitiesPage() {
  const { data, loading, error } = useEntitySentiments()
  const queryClient = useQueryClient()
  const { toast } = useToast()
  const activeEntityId = useFilterStore((state) => state.entityId)
  const setEntity = useFilterStore((state) => state.setEntity)
  const [requestedPage, setRequestedPage] = useState(0)
  const [pendingDeletion, setPendingDeletion] =
    useState<EntitySentimentOverview | null>(null)

  const entities = data?.entities ?? []
  const pagination = paginate(entities, requestedPage, ENTITY_PAGE_SIZE)

  async function handleDeleted(response: DeleteEntityResponse) {
    if (activeEntityId === pendingDeletion?.entity_id) setEntity(null)
    await queryClient.invalidateQueries({ queryKey: ["api"] })
    toast({
      title: "Branch deleted",
      description: `${response.deleted_fact_rows.toLocaleString()} analytics observations and ${response.deleted_source_documents.toLocaleString()} pipeline documents removed.`,
      variant: "success",
    })
  }

  return (
    <div className="space-y-6 pb-20">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Branches</h1>
        <p className="text-muted-foreground">
          Review Foodpanda branch evidence and maintain brand membership.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>All branches</CardTitle>
          <CardDescription>
            One branch per stable Foodpanda restaurant listing
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="space-y-2">
              {Array.from({ length: 5 }).map((_, index) => (
                <Skeleton key={index} className="h-12 w-full" />
              ))}
            </div>
          ) : error ? (
            <div className="flex h-48 items-center justify-center rounded-md border border-dashed">
              <p className="text-sm text-destructive">{error}</p>
            </div>
          ) : entities.length > 0 ? (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Branch</TableHead>
                    <TableHead className="text-right">Reviews</TableHead>
                    <TableHead className="text-right">Positive %</TableHead>
                    <TableHead className="text-right">Negative %</TableHead>
                    <TableHead className="w-20 text-right">Manage</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {pagination.items.map((entity) => (
                    <TableRow key={entity.entity_id} className="hover:bg-muted/40">
                      <TableCell
                        className="min-w-52 font-medium"
                        {...myanmarLangProps(entity.entity_name)}
                      >
                        <Link
                          href={`/entities/${entity.entity_id}`}
                          className="inline-flex min-h-11 max-w-md items-center break-words text-primary underline-offset-4 hover:underline focus-visible:rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        >
                          {entity.entity_name}
                        </Link>
                      </TableCell>
                      <TableCell className="text-right">
                        {entity.total_reviews.toLocaleString()}
                      </TableCell>
                      <TableCell className="text-right text-sentiment-positive-foreground">
                        {entity.positive_ratio != null
                          ? `${(entity.positive_ratio * 100).toFixed(1)}%`
                          : "—"}
                      </TableCell>
                      <TableCell className="text-right text-sentiment-negative-foreground">
                        {entity.negative_ratio != null
                          ? `${(entity.negative_ratio * 100).toFixed(1)}%`
                          : "—"}
                      </TableCell>
                      <TableCell className="text-right">
                        <Button
                          type="button"
                          variant="outline"
                          size="icon"
                          className="border-destructive/30 text-destructive hover:bg-destructive/10 hover:text-destructive"
                          aria-label={`Delete ${entity.entity_name}`}
                          title="Delete branch"
                          onClick={() => setPendingDeletion(entity)}
                        >
                          <Trash2 className="h-4 w-4" aria-hidden="true" />
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>

              {pagination.pageCount > 1 && (
                <nav
                  aria-label="Branch pages"
                  className="flex flex-wrap items-center justify-between gap-3 border-t pt-4"
                >
                  <p className="text-sm text-muted-foreground" aria-live="polite">
                    {pagination.rangeStart}
                    {"–"}
                    {pagination.rangeEnd} of {pagination.total}
                  </p>
                  <div className="flex gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={pagination.page === 0}
                      onClick={() => setRequestedPage(pagination.page - 1)}
                    >
                      Previous
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={pagination.page >= pagination.pageCount - 1}
                      onClick={() => setRequestedPage(pagination.page + 1)}
                    >
                      Next
                    </Button>
                  </div>
                </nav>
              )}
            </div>
          ) : (
            <div className="flex h-48 items-center justify-center rounded-md border border-dashed">
              <p className="text-sm text-muted-foreground">
                No Foodpanda branches found
              </p>
            </div>
          )}
        </CardContent>
      </Card>

      <BrandMappingSettings entities={entities} />

      <DeleteEntityDialog
        entity={pendingDeletion}
        open={pendingDeletion != null}
        onOpenChange={(open) => !open && setPendingDeletion(null)}
        onDeleted={handleDeleted}
      />
    </div>
  )
}
