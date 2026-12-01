# 121 - Match Comments Survive, Edit and Delete

## User Story

As the operator, I want a comment I am writing on a Match card to stay open
while new cards arrive, and to edit or delete my saved comments before I
send the card, so that no comment gets lost and none goes out wrong.

## Decisions (operator-confirmed 2026-11-29; do not re-litigate)

1. **Draft per card**: the open comment field and its text are kept per
   card and line in memory; a deck redraw (new card, changed card, saved
   comment) restores the field, its text, caret and focus. Rejected: pausing
   the deck while typing (new cards would wait unseen); drafts in browser
   storage (not needed now).
2. **Edit and delete**: every saved comment on a Match card gets ✎ edit and
   🗑 delete until the card is sent; edit reopens the field with the text.
3. **Scope**: Match cards and the review modal share the same behaviour.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["💬 A · Comments"]
        A1["📝 Drafts survive redraws"] --> A2["✎ Edit and 🗑 delete saved comments"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Drafts

- [ ] With a comment field open and text typed, a new card arriving keeps
      the field open with the same text, caret position and focus.
- [ ] Saving another comment on the same card keeps an open draft on a
      different line.

### Edit and delete

- [ ] A saved comment shows ✎ and 🗑; ✎ reopens it with its text, saving
      replaces it; 🗑 removes it and the file head's mark count drops.
- [ ] The text sent with the card is exactly the comments left after edits
      and deletes.

### Tests

- Unit:
  - [x] Draft restore across a redraw and edit/delete of marks (node).
- Integration:
  - n/a: comments stay client side until the card is sent.
- E2E:
  - [ ] A Match spec types a comment, injects a new card, checks the field,
        then edits and deletes a saved comment and checks the sent text.
