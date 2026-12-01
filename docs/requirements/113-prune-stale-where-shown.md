# 113 - Prune Stale Tasks Where They Show

## User Story

As the operator, I want to prune stale tasks straight from the stale badge,
from each stale card and from its right-click menu, so that clearing old
work takes one click where I see it.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **Badge opens the prune dialog**: a click on the ⏳ Stale badge of the
   Tasks toolbar opens the grouped prune dialog of 088 with every stale
   task preselected; the stale-only filter moves into the Filter menu.
   Rejected: filtering plus a Prune all button.
2. **Broom on every stale card**: a `Prune` button with a broom icon
   prunes the task at once and shows the undo window of 043 with its
   clock. Rejected: a confirm dialog per card.
3. **Right click**: the menu of a stale card offers Prune, Keep (the
   register's `keep`, so the task stays and leaves the stale count) and
   Open.
4. **Key z** (operator-confirmed 2026-11-29): the prune dialog of the
   badge opens with z, shown as `Stale: 2 · Z`; it was p until 119 took p
   for the statistics window, and x was taken by Discard.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧹 A · Prune where shown"]
        A1["⏳ Badge opens the prune dialog"] --> A2["🧹 Broom with undo on stale cards"]
        A2 --> A3["🖱️ Prune, Keep, Open on right click"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Badge

- [ ] A click on the Stale badge opens the prune dialog with every stale
      task preselected; the Filter menu holds the stale-only filter.

### Card

- [ ] Every stale card shows the broom button; a click removes the card
      and the undo window restores it.
- [ ] A card that is not stale shows no broom and no Prune entry.

### Right click

- [ ] The right-click menu of a stale card offers Prune, Keep and Open;
      Keep lowers the badge count by one.

### Tests

- Unit:
  - [x] Which cards get the broom and the menu entries (node).
- Integration:
  - [x] Keep through the hub marks the task kept in the register.
- E2E:
  - [ ] A Tasks spec opens the dialog from the badge, prunes and undoes a
        card, and keeps one through the right-click menu.
