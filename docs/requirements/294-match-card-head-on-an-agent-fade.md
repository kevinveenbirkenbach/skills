# 294 - Match Card Head on an Agent Fade

## User Story

As the operator, I want each Match card to open with a clear band in its
agent's colour, carrying the agent's avatar whose ring tells me the agent's
state, so that I know at a glance whose card it is and whether that agent
is guarded, free or blocked.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Fade 1/8, avatar on the fade**: the top 1/8 of the card is a
   gradient in the agent's colour, about 4 times the height of today's
   fade. The avatar sits half on the fade, half below it; name and age
   stand in front of the fade.
   - Rejected: a fade of 1/12; a full-width solid header.
2. **Ring colour, no badge**: the avatar's ring colour shows the agent's
   state (guarded, free or blocked, requirement 283); the tooltip names
   the state. No separate badge.
   - Rejected: a badge at 45° inside the ring; a badge beside the name.
3. **Files**: `orchestrator/templates/page-match.js`, `cardtint.js`,
   `faces.js`, `style-match.css`, `style-tint.css`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the 2026-12-07 picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎨 A · Card head"]
        A1["🌈 Agent gradient over the top 1/8"] --> A2["🧑 Avatar half on the fade, name and age in front"]
        A2 --> A3["⭕ Ring colour from guarded / free / blocked"]
        A3 --> A4{"🧪 Unit + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (card screenshots, 3 agents, 3 states)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Fade

- [x] The gradient's height is 12.5 % (±1 %) of the card's height for
      cards of 3 different heights.
- [x] The gradient starts in the agent's colour from `cardtint.js` and
      fades to the card background.
- [x] Name and age render above the gradient in z-order and keep a
      contrast ratio of at least 4.5:1 against it.

### Avatar

- [x] The avatar's vertical centre lies on the gradient's lower edge
      (±2 px).
- [x] The ring colour differs for guarded, free and blocked; no badge
      element exists on the card head.
- [x] Hovering the avatar shows a tooltip naming the state.

### Tests

- Unit:
  - [x] state to ring colour mapping for all three states and an unknown
        state;
  - [x] negative control: a card without an agent colour falls back to
        the neutral tint, not a transparent head.
- Integration: n/a: the state already comes from requirement 283's API.
- E2E:
  - [x] Chromium (`tests/e2e/test_card_tint_e2e.py`): three cards with
        one agent per state; assert gradient height, avatar position, ring
        colours, tooltip text, no badge.
