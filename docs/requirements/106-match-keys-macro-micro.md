# 106 - Match Keys: WASD Macro, Arrows Micro

## User Story

As the operator, I want WASD to decide and switch cards and the arrow keys
to move inside a card, so that reading a diff with the keyboard never
decides a card by accident.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **WASD is macro**: D accepts, A rejects, W puts the card back (later),
   S undoes the last step; the arrow keys no longer decide. This changes
   055 and decision 3 of 040: on the release card D starts the passkey
   release and A returns to the stack.
2. **Arrows are micro**: inside the front card, ↑ and ↓ scroll its
   content; while a file of the card is open, ← and → open the previous
   and next file; Tab closes the open file and Shift+Tab reopens the last
   closed one.
3. **Accept all only on the release card**: Shift+D on the release card
   sets every listed decision that still needs approval to accept (green).
   It never releases: the Release button with the passkey stays a manual
   step, and the release card is never skipped. Rejected: an accept-all
   on the deck that passes the release card.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⌨️ A · Match keys"]
        A1["🎮 WASD decides, arrows stop deciding"] --> A2["🧭 Arrows scroll and switch files, Tab closes"]
        A2 --> A3["✅ Shift+D on the release card"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Macro

- [ ] → or ← on a front card decides nothing; D, A, W and S act as
      before.
- [ ] On the release card D starts the passkey release and A returns to
      the stack; the arrows do neither.

### Micro

- [ ] ↓ and ↑ scroll the front card's content.
- [ ] With file 2 of 3 open, → opens file 3 and ← opens file 1.
- [ ] Tab closes the open file; Shift+Tab reopens it.

### Accept all

- [ ] Shift+D outside the release card does nothing.
- [ ] Shift+D on the release card turns every listed decision that needs
      approval to accept and sends no release request; the Release button
      stays enabled for the manual release.

### Tests

- Unit:
  - [ ] The key map: arrows are micro only, WASD macro only (node).
- Integration:
  - n/a: no server change.
- E2E:
  - [ ] A Match spec covers the arrows, the file switch, Tab and Shift+D
        on the release card.
