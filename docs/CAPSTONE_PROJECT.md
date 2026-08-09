# Foodpanda Burmese Review Intelligence

This capstone is an end-to-end review-intelligence platform for Foodpanda
restaurant branches in Myanmar. It collects reviews, normalizes Burmese and
Zawgyi text, applies five-aspect sentiment analysis, and turns the results into
guarded brand and branch comparisons.

## What makes the demo distinctive

- Stable branch identity from the Foodpanda vendor code, independent of mutable
  display names.
- Two comparison levels: brand vs brand and branches within one brand.
- Net aspect sentiment as the headline measure, with neutral observations kept
  in the denominator.
- Evidence guards that keep low-volume results visible without presenting them
  as winners or business conclusions.
- Five-aspect heatmap, deterministic branch leaderboard, focused two-branch
  comparison, and review-level drilldown.
- Chat with Data questions for best/worst eligible branches, aspect gaps, and
  supporting review evidence.

## End-to-end flow

```mermaid
flowchart LR
  A["Foodpanda restaurant URL"] --> B["API collector"]
  B -->|fallback| C["Playwright review surface"]
  B --> D["MongoDB raw branch metadata + reviews"]
  C --> D
  D --> E["Burmese-aware cleaning"]
  E --> F["Five-aspect detection"]
  F --> G["Aspect sentiment classification"]
  G --> H["PostgreSQL review fact"]
  H --> I["FastAPI analytics"]
  I --> J["Dashboard, benchmarks, mining, chat"]
```

## Scope

Included: Foodpanda branch scraping, review ETL, manual brand mapping,
authenticated analytics, branch/brand benchmarking, mining, and operational
health. Excluded: additional sources, automatic brand inference, physical
location matching, new NLP training, and mining-algorithm redesign.
