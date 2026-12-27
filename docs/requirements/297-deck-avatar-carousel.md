# 297 - Deck Avatar Carousel

## User Story

As the operator, I want the Match deck shown as a strip of agent avatars
with the current card big in the middle, so that I see whose cards I
handled, whose come next and where the release card waits, without reading
numbers.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Centred avatar carousel**: a full-width strip under the buttons. The
   current card's avatar sits big in the centre; done and skipped cards
   lie left, coming cards right.
   - Rejected: today's left-aligned dots; bigger dots.
2. **Rings**: green for accepted, red for rejected, grey for open. The
   release card is a 🔑 token. No numbers; counts only in the tooltip.
3. **Click jumps** to that card.
4. **Motion**: moving on slides the strip left; the leftmost token leaves
   at the left edge. A skipped card's avatar leaves left, fades in at the
   right edge and glides behind the 🔑 token.
5. **Buttons**: bigger, centred, spreading out from the middle.
6. **Relation**: replaces the deck dots of requirement 244; motion follows
   requirement 139.
7. **Files**: `orchestrator/templates/deckdots.js`, `page-match.js`,
   `faces.js`, `style-match.css`.
8. **Superseded in part by 393** (operator 2026-12-17, screenshot of cut
   tokens): the strip spans the full width of the Match page, not only
   the deck's width, and never shows a token cut at its edges; a token
   that does not fit whole is left out, the newest decided and the next
   coming ones stay nearest the centre. See
   [393](393-match-detail-view-and-head-bar.md).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the 2026-12-07 picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎠 A · Strip"]
        A1["🧑‍🤝‍🧑 Avatars left / centre / right, 🔑 token"] --> A2["⭕ Ring by verdict, counts in tooltip"]
        A2 --> A3["👆 Click jumps to the card"]
        A3 --> A4{"🧪 Unit green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🎬 B · Motion and buttons"]
        B1["⬅️ Slide left, leftmost leaves, skipped re-enters behind 🔑"] --> B2["🔘 Bigger centred buttons spreading from the middle"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (screen recording of a deck walk)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Layout

- [x] The strip spans the deck's full width directly under the buttons.
- [x] The current card's avatar is the largest token, centred within
      ±2 px.
- [x] Done and skipped cards lie left of it, coming cards right; the
      release card is a 🔑 token.
- [x] The strip renders no digits; its tooltip names the done, skipped
      and coming counts.

### Rings

- [x] Accepted tokens have a green ring, rejected a red one, open a grey
      one.

### Interaction

- [x] Clicking a token shows that card as the current one.
- [x] Moving on shifts every token left; the leftmost token leaves the
      strip at the left edge.
- [x] Skipping a card moves its avatar out left; it fades in at the right
      edge and ends behind the 🔑 token.

### Buttons

- [x] The action buttons are centred as a group and larger than today's;
      adding a button grows the group symmetrically.

### Tests

- Unit:
  - [x] token order and ring colour from a deck fixture with accepted,
        rejected, skipped, open and release cards;
  - [x] negative control: a deck without a release card shows no 🔑
        token.
- Integration: n/a: the deck state comes from the existing card API.
- E2E:
  - [x] Chromium (`tests/e2e/test_match_dots_e2e.py`): walk a 5-card deck
        with accept, reject and skip; assert positions, rings, the
        skipped avatar behind 🔑, click jump, no digits.
