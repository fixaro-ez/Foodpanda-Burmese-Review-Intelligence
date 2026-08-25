"use client"

import { useState } from "react"
import { Loader2, Trash2 } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { api } from "@/lib/api"
import { myanmarLangProps } from "@/lib/myanmar"
import type { DeleteEntityResponse } from "@/lib/types"

type DeleteEntityTarget = {
  entity_id: number
  entity_name: string
}

type DeleteEntityDialogProps = {
  entity: DeleteEntityTarget | null
  open: boolean
  onOpenChange: (open: boolean) => void
  onDeleted: (response: DeleteEntityResponse) => void | Promise<void>
}

export function DeleteEntityDialog({
  entity,
  open,
  onOpenChange,
  onDeleted,
}: DeleteEntityDialogProps) {
  const [confirmation, setConfirmation] = useState("")
  const [deleting, setDeleting] = useState(false)
  const [deletionError, setDeletionError] = useState<string | null>(null)

  const confirmationMatches =
    entity != null && confirmation.trim() === entity.entity_name

  function handleOpenChange(nextOpen: boolean) {
    if (deleting && !nextOpen) return
    if (!nextOpen) {
      setConfirmation("")
      setDeletionError(null)
    }
    onOpenChange(nextOpen)
  }

  async function confirmDeletion() {
    if (!entity || !confirmationMatches) return

    setDeleting(true)
    setDeletionError(null)
    try {
      const response = await api.delete<DeleteEntityResponse>(
        `/api/entities/${entity.entity_id}`,
        { confirmation: confirmation.trim() }
      )
      await onDeleted(response)
      setConfirmation("")
      setDeletionError(null)
      onOpenChange(false)
    } catch (cause) {
      setDeletionError(
        cause instanceof Error
          ? cause.message
          : "The branch could not be deleted. Try again."
      )
    } finally {
      setDeleting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Delete branch and review data?</DialogTitle>
          <DialogDescription>
            This permanently deletes{" "}
            <span
              className="font-medium text-foreground"
              {...myanmarLangProps(entity?.entity_name)}
            >
              {entity?.entity_name ?? "this branch"}
            </span>{" "}
            for every analyst using this workspace.
          </DialogDescription>
        </DialogHeader>

        <div className="mt-5 space-y-5">
          <div className="rounded-lg bg-destructive/10 p-4 text-sm">
            <p className="font-medium text-destructive">
              This action cannot be undone.
            </p>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-muted-foreground">
              <li>Branch analytics and aspect observations will be removed.</li>
              <li>Raw, cleaned, and processed feedback documents will be purged.</li>
              <li>The branch will be removed from its brand mapping.</li>
              <li>Scrape and pipeline run history will remain for audit.</li>
            </ul>
          </div>

          <label className="block space-y-2 text-sm">
            <span className="font-medium">Type the branch name to confirm</span>
            <input
              value={confirmation}
              onChange={(event) => setConfirmation(event.target.value)}
              disabled={deleting}
              autoComplete="off"
              aria-invalid={Boolean(deletionError)}
              className="h-11 w-full rounded-md border bg-background px-3 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-60 sm:text-sm"
              {...myanmarLangProps(confirmation || entity?.entity_name)}
            />
            <span
              className="block break-words text-xs text-muted-foreground"
              {...myanmarLangProps(entity?.entity_name)}
            >
              Enter exactly: {entity?.entity_name}
            </span>
          </label>

          {deletionError && (
            <p
              className="rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-sm text-destructive"
              role="alert"
            >
              {deletionError}
            </p>
          )}
        </div>

        <DialogFooter>
          <Button
            variant="outline"
            disabled={deleting}
            onClick={() => handleOpenChange(false)}
          >
            Cancel
          </Button>
          <Button
            variant="destructive"
            disabled={deleting || !confirmationMatches}
            onClick={() => void confirmDeletion()}
          >
            {deleting ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Trash2 className="h-4 w-4" aria-hidden="true" />
            )}
            {deleting ? "Deleting…" : "Delete branch permanently"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
