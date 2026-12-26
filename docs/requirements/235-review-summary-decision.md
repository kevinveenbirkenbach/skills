# 235 - Review Summary Decision

Source: operator 2026-12-04 ~20:40, screenshot of the file review's summary
page: a green Accept inside the body, Flag · Back · Next · Fine below, no
Cancel, no plain way back to the card.

## User Story

As the operator, I want to decide on the summary page of a file review with
the deck's own buttons and to reach the card view from every file page, so
that deciding looks the same everywhere and I never hunt for the way back.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Deck buttons in the usual spot** (card 78fdf01d): on the summary page
   the Accept inside the body goes; the bottom bar becomes the deck's three
   round buttons in their usual places: ✕ Cancel left, ↑ Skip centre,
   ✓ Accept right, with the deck's keys and swipes. Rejected: a centred
   "Back to the card" only, Cancel and Accept in the bar in place of Flag
   and Fine.
2. **⤢ at the step dots** (card f41cd817): on every file page and the
   summary a small ⤢ icon sits left of the step dots, tooltip "Card view",
   no label; Esc does the same. Rejected: the dots alone, the summary only.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm cards"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["🧾 A · Summary"]
        A1["🔘 Deck buttons on the summary page"] --> A2["⤢ Card view icon and Esc"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] The summary page shows no Accept inside its body; its bottom bar
      shows ✕ Cancel, ↑ Skip and ✓ Accept at the deck's positions, and
      they act like the deck's buttons.
- [x] Every file page and the summary show ⤢ left of the step dots with the
      tooltip "Card view"; a click or Esc returns to the card.

### Tests

- Unit:
  - [x] the summary bar's buttons and the ⤢ control, with a negative
        control (an Accept inside the summary body is found).
- Integration:
  - n/a: page only.
- E2E:
  - [x] Chromium at 1366 and 390: open a commit card's file review, step to
        the summary, the three deck buttons sit in place, ⤢ and Esc return
        to the card.
