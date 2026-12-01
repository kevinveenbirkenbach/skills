# 152 - Drag Writes Status

## User Story

As the operator, I want dragging a PR, issue or work package to another
board column to change its status at the source, so that the board is not
only a view but the place where I move work.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Mapped write-back**: a drop writes the status its column maps to: the
   OpenProject status through the editable table of req 145, PR draft or
   ready for review, issue open or closed.
2. **Signed as a save**: a drop is a signed job like a Save of req 151;
   closing an issue needs the host Allow.
3. **No way back, no drop**: a column without a write path refuses the
   drop and says why; the board has no Merged column, so Done is one-way
   for PRs: a PR is merged through Merge, never by drag (operator decision
   2026-11-30).
4. **Collectors**: dragging a collector card (req 146) moves its work
   package only.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["↔️ A · Drag"]
        A1["🧲 Drop maps to a source status"] --> A2["🔐 Signed job, refusal for one-way columns"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on a screen recording?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Drag

- [x] Dropping a draft PR on Review sends a signed job that marks it ready
      for review.
- [x] Dropping a PR on Done is refused with a reason.
- [x] Dropping a work package sets the OpenProject status its column maps
      to.
- [x] Dropping a collector card changes only its work package.
- [x] The undo window of the hub applies to a drop.

### Tests

- Unit:
  - [x] Column to status per source, refusal of one-way columns, collector
        drop, negative control without the mapping.
- Integration:
  - [x] Stubbed gh and OpenProject API receive the mapped status.
- E2E:
  - [ ] Drag a PR and a work package at 1920; drop refusal shown.
