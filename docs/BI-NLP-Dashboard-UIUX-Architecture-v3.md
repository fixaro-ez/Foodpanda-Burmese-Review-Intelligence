# BI/NLP Dashboard Architecture — Foodpanda Branch Edition

## Information architecture

```mermaid
flowchart TD
  S["Scraping"] --> E["Branches"]
  E --> M["Manual brand mapping"]
  M --> D["Dashboard"]
  M --> A["Analytics"]
  A --> O["Overview"]
  A --> BB["Brand vs brand"]
  A --> BW["Branches within brand"]
  BW --> R["Filtered review evidence"]
  D --> P["Branch Performance"]
  C["Chat with Data"] --> BB
  C --> BW
```

## Dashboard

- KPI strip, sentiment trends, five-aspect health, negative drivers, and
  eligible Branch Performance leaders/laggards.
- Global entity/date/aspect filters remain URL-backed.
- Branch Performance links into branch benchmarking and reports the number of
  low-sample branches separately.

## Benchmarks workspace

### Brand vs brand

- Exactly two brands.
- Optional branch inclusion for each side.
- Review count, observation count, review share, net aspect sentiment, and
  observation-weighted confidence.
- Five-aspect matrix and claims only when sample guards pass.

### Branches within brand

- One brand and at least two mapped branches; all branches selected by default.
- Ranked eligible leaderboard first and a separate unranked low-sample area.
- Horizontally scrollable five-aspect heatmap.
- Exactly two eligible rows can be focused for a head-to-head comparison.
- Branch rows and aspect cells deep-link to the review browser with date and
  aspect filters.

## Scraping and mapping

- `/scraping` is the only control center: URL, branch name, max reviews,
  headless fallback, full pipeline, saved targets, history, and schedules.
- A branch is mapped to a brand only after successful scrape/export.
- Mapping controls expose assignment conflicts and prevent one branch from
  belonging to multiple brands.

## Interaction and accessibility

- Dark-first semantic design tokens; sentiment meaning never relies on color
  alone.
- Tables retain headers and counts, heatmap columns scroll horizontally, and
  every interactive element has visible keyboard focus.
- Burmese text uses Noto Sans Myanmar; English and Burglish use Geist.
- Loading, empty, error, and low-sample states explain the next safe action.

## Evidence contract

```mermaid
flowchart LR
  V["Visible metric"] --> Q{"Minimum sample met?"}
  Q -->|No| U["Show value + warning; no rank or claim"]
  Q -->|Yes| K["Eligible for ranking"]
  K --> G{"Both aspect cells ≥ 5 and |delta| ≥ 0.10?"}
  G -->|No| N["No gap claim"]
  G -->|Yes| I["Advantage or vulnerability insight"]
```
