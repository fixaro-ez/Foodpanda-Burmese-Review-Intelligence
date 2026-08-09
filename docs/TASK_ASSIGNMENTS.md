# Foodpanda Branch Cutover Ownership

Use this as a maintenance-window checklist; one person may own multiple roles.

| Role | Responsibility | Exit condition |
|---|---|---|
| Data safety | Run archive/restore verification and retain the manifest | Both disposable restores match source counts |
| Database | Apply additive migration, reconcile keys, apply retirement migration | Zero ambiguous facts; constraints and RLS verified |
| Pipeline | Validate API and browser collection plus review-only ETL | Requested limits and idempotency tests pass |
| Backend | Deploy contracts and authenticated services | Backend pytest and API smoke tests pass |
| Frontend/demo | Deploy branch UX and run the demo route | Test/lint/build and responsive smoke checks pass |

Do not overlap the destructive database step with an active scheduler or the old
application release. The release coordinator reopens access only after every
exit condition is recorded.
