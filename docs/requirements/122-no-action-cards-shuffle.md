# 122 - Cards Without an Action Sit Behind Release and Shuffle

## User Story

As the operator, I want cards that need nothing from me (queued or running)
to stay out of my way behind the Release card, and to see them move when
nothing else waits, so that the top card is always one I must act on.

## Decisions (operator-confirmed 2026-11-29; do not re-litigate)

1. **Needs action**: a card needs action unless it is QUEUED, RUNNING or
   otherwise blocked on the runner; one `needsAction` predicate decides it.
2. **Behind Release**: no-action cards always sit behind the Release card;
   new action cards go in front of it as today (`releaseLast`).
3. **Shuffle when idle**: when no action card and no Release card exists,
   the deck shuffles the no-action cards: every few seconds the top card
   moves to the bottom with the deck motion of 086; off under reduced
   motion. The moment an action card arrives it goes on top and the
   shuffle stops.
4. Rejected: a separate waiting pile; hiding them by default.
5. **Parked cards do not stop the shuffle** (operator 2026-12-17,
   screenshot of a RUNNING card that stood still): a CLI-only card the
   operator passed with D waits in the CLI and sits parked behind the deck
   (`parkedLast`). It counts neither as an action card nor as a card of
   the rotation, so the deck still shuffles its other cards while it waits
   there; it stays last.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🃏 A · Deck order"]
        A1["🏷️ needsAction predicate"] --> A2["📦 No-action cards behind Release"]
        A2 --> A3["🔀 Shuffle when idle"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Order

- [x] With one action card, one Release card and two QUEUED cards, the
      order is action, Release, then both QUEUED cards.
- [x] A new action card arriving while QUEUED cards are on top goes on
      top.

### Shuffle

- [x] With only QUEUED/RUNNING cards, the top card changes within 10 s and
      returns to the bottom; under reduced motion the order stays still.
- [x] Swipe and keys on a no-action card behave as today (no decision is
      sent for a QUEUED card).
- [x] With a parked CLI-only card behind a QUEUED and a RUNNING card, the
      top card still changes within 10 s and the parked card stays last;
      one card beside a parked card does not shuffle
      (`tests/test_hub_match_no_action.py`).

### Tests

- Unit:
  - [x] needsAction, the order rule and the shuffle step (node).
- Integration:
  - n/a: order is client side.
- E2E:
  - [x] A Match spec with QUEUED fixtures checks the order behind Release,
        the shuffle and an arriving action card on top.
