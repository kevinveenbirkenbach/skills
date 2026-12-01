# 155 - Labels and Open Threads on GitHub Cards

## User Story

As the operator, I want a GitHub card to show its labels and how many review
threads are still open, so that I see at a glance whether a PR is ready to
merge.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Labels as chips**: PR and issue cards show their current labels as
   chips in the card head, in GitHub's label colour.
2. **Blocking labels**: labels from an editable list in the hub settings
   (default `blocked`, `do not merge`, `wip`) are tinted red, and Merge
   warns naming them.
3. **Open threads**: a chip "N open threads" counts the unresolved review
   conversations (GraphQL `reviewThreads` with `isResolved` false,
   CodeRabbit included); Merge warns while N is above 0.
4. **Warn, not block**: both warnings ask before Merge and never refuse it.
   Rejected: showing labels the repository policy expects but the PR lacks.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🏷️ A · Chips"]
        A1["🔎 Sampler reads labels and open threads"] --> A2["🧩 Chips, red blocking labels, Merge warnings"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Chips

- [x] A fixture PR labelled `blocked` and `docs` shows two chips, `blocked`
      tinted red.
- [x] A fixture PR with two unresolved and one resolved review thread shows
      "2 open threads"; with none open the chip is absent.

### Merge

- [x] Merge on the `blocked` PR asks first, naming `blocked`.
- [x] Merge on the PR with open threads asks first, naming the count.

### Tests

- Unit:
  - [x] Chip building, blocking match, thread count, negative control with
        resolved threads counted.
- Integration:
  - [x] Stubbed gh: labels and thread counts reach the card data.
- E2E:
  - [ ] Chips and both Merge warnings at 1920 and 390.
