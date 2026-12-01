# 139 - Match Deck Motion

## User Story

As the operator, I want the Match deck to keep moving slowly, so that I see
at a glance that its cards are in process.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **1 s shuffle, 2 s rest**: every 3 s the front card of an idle deck
   glides slowly (1 s, ease-in-out) to the back while the next card rises.
   Rejected: a continuous drift without rest; 1.5 s shuffle with 1.5 s rest.
2. **Slow over fast**: the move is one smooth transition, never a jump;
   reduced motion (`prefers-reduced-motion`) still turns it off.
3. **Scope unchanged**: the shuffle still runs only over no-action cards
   (req 122); a card needing action stays on top.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎞️ A · Motion"]
        A1["⏱️ 3 s cycle: 1 s glide, 2 s rest"] --> A2{"🧪 Unit and E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback on a screen recording?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Motion

- [x] An idle deck moves its front card to the back every 3 s (±0.2 s).
- [ ] The move is a 1 s ease-in-out transition of the old and new front
      card; no frame shows the deck empty.
- [x] With reduced motion the deck does not move.
- [x] A card needing action is never shuffled away from the front.

### Tests

- Unit:
  - [x] Cycle timing (1 s move, 2 s rest) on a fake clock; reduced motion
        off; action cards stay; negative control with the old 6 s rest.
- Integration:
  - n/a: page-only change.
- E2E:
  - [ ] An idle deck of 3 cards changes its front at least twice within
        7 s; the computed transition duration of the moving card is 1 s.
