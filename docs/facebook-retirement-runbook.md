# One-Time Facebook Retirement Runbook

This is maintenance documentation for the archived source; it is not a runtime
feature.

## Preconditions

- Stop the old backend and scheduler.
- Choose `FACEBOOK_ARCHIVE_DIR` outside the repository.
- Supply source and disposable verification database credentials.
- Run the archive utility without confirmation and review all counts first.

## Cutover

1. Run `scripts/retire_facebook.py archive` in dry-run mode.
2. Run confirmed archive mode with the exact `RETIRE_FACEBOOK` token.
3. Verify the manifest includes UTC timestamp, filenames, byte sizes, SHA-256
   checksums, and MongoDB/PostgreSQL counts.
4. Confirm both archives restored into disposable databases and archived counts
   match their sources.
5. Apply `20260809_prepare_foodpanda_branch_identity.sql`.
6. Run `scripts/reconcile_foodpanda_branches.py` dry-run. Resolve every ambiguous
   or missing vendor key before confirmation.
7. Run confirmed reconciliation and validate mappings/facts.
8. Apply `20260809_retire_facebook_and_finalize_review_schema.sql`.
9. Run the purge action against the verified manifest.
10. Deploy backend and frontend together, run smoke tests, then reopen access.

The utility deletes `cookies.json` only after a verified confirmed purge; the
credential file is never included in an archive.

## Rollback

If validation fails, keep access closed, deploy the previous application
release, restore both verified archives, and validate source counts before
reopening access.
