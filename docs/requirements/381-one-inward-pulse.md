# 381 - One Inward Pulse

## User Story

As the operator, I want every working card in the hub to pulse inside its
own border, the same way everywhere, so that no pulse spills over its
neighbours or seems to move a card.

## Decisions (operator-confirmed 2026-12-15; do not re-litigate)

1. **One inward pulse everywhere** (card e21db299): `lub-dub-glow` becomes
   the inset pulse the queue uses today and is the only working pulse;
   `queue-pulse` is deleted and the queue uses the shared one. Rejected: a
   steady glow with only a beating border colour (less visible beat).
2. **Nothing pulses outside its border**: no working animation uses an
   outer shadow, an outline, a scale or a border-width change.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["💓 A · One pulse"]
        A1["🎨 Inset lub-dub-glow, queue-pulse removed"] --> A2{"🧪 E2E box probe green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Pulse

- [x] `grep -rn 'queue-pulse' orchestrator/templates` finds nothing.
- [x] Every `box-shadow` in `@keyframes lub-dub-glow` is `inset`.
- [x] No keyframes applied to `.is-working` change `outline`, `transform`,
      `border-width` or an outer `box-shadow` (`tests/test_inward_pulse_css.py`
      `test_no_keyframes_applied_to_a_working_card_outline_move_or_outgrow_it`).

### Board, queue and every other view

- [x] On the board, the queue and the home view, a working card's
      `getBoundingClientRect()` and those of its neighbours stay equal over
      a full 1.2 s beat (`tests/e2e/test_inward_pulse_e2e.py`, one test each
      for the board, the queue and the home view).

### Tests

- Unit: n/a: CSS only; the static checks above run as a lint test.
- Integration: n/a: no server change.
- E2E: the box probe on the board, the queue and the home view; Chromium
  and Firefox.
