# 176 - Release Sheet: One Line per Card

## User Story

As the operator, I want every card in the Release sheet on one line with
verdict buttons of one size, and the details on hover, so that the sheet
reads at a glance.

## Decisions (operator-confirmed 2026-12-02; do not re-litigate)

1. **One line**: avatar · kind pill · title (ellipsis) · verdict button ·
   undo, never wrapped, at every width; no horizontal scroll bar in the
   sheet.
2. **One size**: Accept, Risk accepted, Reject and a picked option share one
   fixed button width; a decision's picked option shows as "✓ Accept" plus
   the start of the pick, cut with an ellipsis inside the button.
3. **Tooltip**: hover and keyboard focus show what exactly gets released:
   the full picked option, the full command and directory, the commit
   subject and tree, the ask's command, or the feedback text of a rejection.
4. **Changing stays**: the caret keeps its dropdown to change the verdict or
   the pick, as today.
5. **Order**: implemented right after 175, before 173 and 174.
6. **Fixed columns** (operator, 2026-12-03): every row uses the same columns,
   so the eye runs straight down the list: title, verdict and undo start at
   the same x in every row, whatever the kind pill's width and whether a row
   has the feedback pencil or a note flag; an absent pencil or flag keeps
   its empty column.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📏 A · One line"]
        A1["🧩 one-line rows, fixed verdict width, tooltips"] --> A2{"🧪 Unit and E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Layout

- [x] Each row's height equals one line at 1920 and 390 px; the sheet has no
      horizontal overflow.
- [x] Every verdict button has the same rendered width.
- [x] Title, verdict and undo start at the same x in every row at 1920 and
      390 px (`test_release_sheet_e2e.py`, `lefts`).

### Content

- [x] The tooltip of each kind holds its full pick, command and directory,
      commit subject and tree, ask command, or rejection feedback.
- [x] The caret's dropdown still changes the verdict and the pick.

### Tests

- Unit:
  - [x] Page test for the tooltip text per kind.
- Integration:
  - n/a: no route changes.
- E2E:
  - [x] `test_release_sheet_e2e.py` at both widths, measuring row height,
        button widths and overflow; screenshots for the operator.
