# 123 - Focus Mode: Swipe Through the Files of a Card

## User Story

As the operator, I want to zoom into a review card and swipe through its
files one by one inside the card, so that I judge each file quickly and
the card decision follows from it.

## Decisions (operator-confirmed 2026-11-29; do not re-litigate)

1. **Focus mode inside the card**: a click on a file or Enter opens focus
   mode; the card takes the full width, its head shrinks to one line
   (avatar, branch, score) and the button bar to a thin strip. Esc or ✕
   returns to the macro card.
2. **Files as pages**: one file per page with a dot strip `4/7 <path>`;
   Diff | File (116) works per page.
3. **Swipe decides**: swipe right or D = file fine and next file; swipe
   left or A = flag, the comment field opens on that file. ← and → only move
   between files, ↑ and ↓ scroll (micro keys of 106).
4. **Summary page**: after the last file a page lists fine and flagged
   files with their comments and offers Accept, or `Reject with N file
   comments` when any file is flagged; the card decision stays one action.
   Rejected: per-file accept that splits a commit; read-only file deck;
   accordion without zoom.
5. **Same for GitHub PRs** (124): a PR card's focus mode pages through the
   PR's files with the same keys.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔍 A · Focus mode"]
        A1["🖥️ Full-width card, compact head and bar"] --> A2["📄 Files as pages with dots"]
        A2 --> A3["👉 Swipe fine or flag, summary page"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Focus

- [ ] Enter on a 7-file card opens focus mode at full width with page
      `1/7`; Esc returns to the macro card with the deck unchanged.
- [x] D on page 1 marks it fine and shows page 2; A marks it flagged and
      opens its comment field; ← and → change the page without marking.

### Summary

- [x] After the last page the summary lists every file as fine or
      flagged; with no flag it offers Accept, with flags `Reject with N
      file comments`, which sends the comments like 121.
- [ ] Withheld files (019) stay withheld in focus mode.

### Tests

- Unit:
  - [x] Page state, fine/flag marks and the summary's decision (node).
- Integration:
  - n/a: the card endpoints stay as they are.
- E2E:
  - [ ] A Match spec opens focus on a multi-file card, swipes fine and
        flag, checks the summary and the sent decision, at desktop and
        390 px width.
