# 312 - Legible Rank Badge and Its Placement

## User Story

As the operator, I want the rank badge in the legible theme with only as
many digits as the agents need, placed where each view has room for it,
so that I can read every badge and no badge crowds a small avatar.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Theme legible everywhere**: every badge renders with
   `theme: "legible"` (`rank.js:7`, vendored rank pinned at `83295763`,
   `vendor/rank/PIN.json`).
2. **Digits from the agents**:
   `digits = max(1, ceil(log36(max rank number + 1)))` over the agents
   that exist; it replaces the fixed three digits of 309 (`rank.js:7`). Up to 35 agents show one digit, up to 1295 two.
3. **Agent detail**: the shield sits at the bottom right ON the avatar
   (`page-agent.js:180`).
4. **Agent priority list**: the badge is its own second column next to the
   avatar (`page-agent-order.js:103`, `page-queue.js:135-144`).
5. **Match head and queue cards**: a 40 px stamp avatar with the legible
   badge as an overlay at its bottom right. Rejected: a badge from 20 px
   on, no badge on cards.
6. **Small avatars**: an avatar of 26 px or less (deck token, radio,
   readers) shows its rings only, no badge; its tooltip names the rank.
7. **Stamp avatar**: on Queue and Match cards the avatar is a stamp half
   outside the card's top-left edge. Rejected: an avatar column, a header
   strip.
8. **309 superseded**: this replaces 309's "badge directly below every
   avatar" and its "below 20 px the badge still shows".
9. **Default size loses the badge** (proposal, operator may revise): the
   default avatar is 26 px (`style-base.css:326`), so task lists, kanban,
   hierarchy, prune and radio senders show no badge; the tooltip carries
   the rank.
10. **Stamp geometry** (proposal, operator may revise): the avatar's
    centre sits on the card's top edge, its left edge at the card's left
    padding, so half its height lies outside.
11. **Match head superseded by 393** (operator 2026-12-17): on Match
    cards the stamp avatar sits at 32 px inside the head bar and no longer
    hangs over the card's top-left edge (decisions 5, 7 and 10 still hold
    for Queue cards). See [393](393-match-detail-view-and-head-bar.md).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔢 A · Badge model"]
        A1["🎨 Legible theme only"] --> A2["🧮 Digits from the highest rank number"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on badge samples?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["📍 B · Placement per view"]
        B1["🛡️ Shield on the detail avatar"] --> B2["📋 Second column in the priority list"]
        B2 --> B3["🏷️ Overlay on the 40 px Match head and queue stamps"]
        B3 --> B4["🙈 No badge at 26 px or less"]
        B4 --> B5{"🧪 Node probes + E2E green?"}
        B5 -- "🔴 no: fix" --> B1
        B5 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["📮 C · Stamp avatar"]
        C1["📮 Avatar half outside the top-left edge"] --> C2["📐 Card head leaves room"]
        C2 --> C3{"🧪 E2E + 306 check green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Badge model

- [x] `grep -rn "theme:" orchestrator/templates` finds only `rank.js`,
      with the value `legible`.
- [x] With 20 agents the labels have one character; adding a 36th agent
      gives every label two characters at the next render (unit test on
      the digits function: 35 → 1, 36 → 2, 1295 → 2, 1296 → 3).
- [x] The operator's label is `0`.

### Placement

- [x] Agent detail: the shield's bounding box lies inside the avatar's
      bottom-right quadrant (E2E geometry).
- [x] Agent priority list: each row's grid has the avatar in column 1 and
      the badge in column 2 (computed style), the name after them on one
      line.
- [x] Match head and queue cards: the avatar is 40 px and the badge's
      bounding box overlaps its bottom-right quadrant.
- [x] An avatar rendered at 26 px or less has no `.rank-badge-slot`
      element; its tooltip contains the level name and the label.

### Stamp avatar

- [x] On a queue card and a Match card, the avatar's top lies above the
      card's top edge and its left edge inside the card (E2E geometry).
- [x] The stamp covers no title text: the card title's bounding box does
      not intersect the avatar's.

### Tests

- Unit: digits function with the four boundary values, legible theme in
  every `badge()` result (`rank.js`), no badge slot at 26 px with a
  negative control at 27 px; node probes for the priority list grid and
  the overlay position.
- Integration: the avatar component renders shield, column, overlay or no
  badge for the four contexts from one call (`ringedFace()`,
  `page-dom.js:263`); negative control: a context flag ignored puts the
  badge below the avatar.
- E2E: `tests/e2e/test_rank_badge_e2e.py` (CDP/BiDi driver, `make e2e`)
  extended at 900 and 1440 px: detail shield bottom right, priority list
  column, Match head and queue card overlay, no badge on radio and deck
  tokens, stamp avatar outside the card edge; 306 design check green.
