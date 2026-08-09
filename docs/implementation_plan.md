# Foodpanda Branch Intelligence Implementation

## Implemented vertical slices

1. **Safe retirement tooling** — external archive validation, dry-run/confirm
   gates, checksums, disposable restore checks, manifest-gated purge, and a
   rollback runbook.
2. **Stable branch model** — Foodpanda vendor-code identity, reconciliation and
   split handling, generalized brand membership, final-schema bootstrap, and
   forward-only migrations.
3. **Review-only pipeline** — Foodpanda CLI/API/browser collection,
   `max_reviews`, stable-key propagation, cleaning, five-aspect ABSA, and
   idempotent review export.
4. **Guarded benchmark API** — brand and branch comparisons, branch performance,
   deterministic ranks, aspect gaps, explicit thresholds, and selected-set
   review share.
5. **Branch-focused UX** — Branch Performance dashboard, dual benchmark modes,
   leaderboard, heatmap, two-branch focus, review drilldown, branch mapping,
   and a single scrape control center.
6. **Regression and documentation** — review-only tests, frontend build/lint,
   browser/a11y smoke test, architecture, schema, runbook, and demo script.

## Required deployment sequence

```mermaid
flowchart TD
  A["Stop old application"] --> B["Archive + disposable restore verification"]
  B --> C["Add stable identity schema"]
  C --> D["Dry-run and confirm branch reconciliation"]
  D --> E["Apply retirement migration + purge"]
  E --> F["Deploy backend and frontend together"]
  F --> G["Smoke tests"]
  G -->|pass| H["Reopen access"]
  G -->|fail| I["Restore archives + previous release"]
```

## Acceptance gates

- Every review fact resolves to exactly one Foodpanda vendor code.
- Same-name, different-code branches remain separate and retain brand mapping.
- Both collection strategies obey the 1–500 requested review limit.
- Review counts stay distinct from aspect observation counts.
- Low-sample data remains visible but cannot receive ranks or claims.
- All authenticated routes, RLS policies, uniqueness, and invoker views pass.
- Python compile, scraper tests, backend pytest, frontend tests/lint/build, and
  browser accessibility smoke checks pass before cutover.
