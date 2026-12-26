# 291 - Quiet Tooltips With a Copy Key

## User Story

As the operator, I want every tooltip to appear only when my pointer rests,
as faint glass on the side away from where my pointer came from, and to
copy its text with Ctrl+C, so that tooltips never block my way and never
need a click.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Quiet tooltip, away from motion**: a tooltip opens after 600 ms of
   pointer rest as glass at about 30 % opacity. It sits in the quadrant
   farthest from the pointer's last movement direction; near a screen edge
   it falls back to left or right. It is clamped on screen, never covers
   the hovered element and has `pointer-events: none`.
   - Rejected: a status line instead of tooltips; tooltips only after a
     long rest (1.5 s); tooltips only while a key (Alt) is held.
2. **Copy by key**: Ctrl+C while a tooltip shows copies its full text. A ⧉
   icon in the tooltip corner hints at it and turns ✓ for 1 s after the
   copy. A text selection on the page or in a field wins over the tooltip.
   - Rejected: a clickable ⧉ (a click target contradicts a tooltip that
     stays away from motion and takes no pointer events); copy only from
     a right-click menu.
3. **State**: the copy key is implemented in
   `orchestrator/templates/fulltext.js` (600 ms `DELAY`, ⧉ `ICON`, ✓
   `DONE`, selection check). This requirement adds the quadrant rule and
   the glass look, and supersedes the side rule of requirement 264. It
   extends requirement 158 (full-text tooltip).
4. **Files**: `orchestrator/templates/fulltext.js`, `glossary.js`,
   `style-base.css`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the 2026-12-07 picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🪟 A · Placement and look"]
        A1["🧭 Track the last pointer movement vector"] --> A2["📐 Pick the farthest quadrant, edge fallback, clamp"]
        A2 --> A3["🫥 30 % glass, pointer-events none, 600 ms rest"]
        A3 --> A4{"🧪 Unit + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["📋 B · Copy key"]
        B1["⌨️ Verify Ctrl+C, ⧉ hint, ✓ for 1 s"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback (tooltip screenshots)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Timing and look

- [x] A tooltip appears 600 ms (±50 ms) after the pointer stops on an
      element with a tooltip, and not while the pointer keeps moving.
- [x] The tooltip's computed background alpha is between 0.25 and 0.35.
- [x] The tooltip's computed `pointer-events` is `none`.

### Placement

- [x] Pointer arriving from the top left (moving down and right): the
      tooltip's centre lies above and left of the hovered element's centre;
      from the bottom right (moving up and left): below and right, the
      quadrant farthest from the movement direction (decision 1, requirement
      264) (operator pick 2026-12-09: decisions win, box 69 rewritten).
- [x] The tooltip's rectangle never intersects the hovered element's
      rectangle, measured for 20 elements across 5 pages.
- [x] Next to the left or right screen edge, the tooltip opens on the
      opposite side; its rectangle lies fully inside the viewport.

### Copy key

- [x] Ctrl+C with a tooltip shown puts its full text on the clipboard and
      turns the corner ⧉ into ✓ for 1 s.
- [x] With a text selection present, Ctrl+C copies the selection and the
      icon stays ⧉.

### Tests

- Unit:
  - [x] quadrant choice for 8 movement directions, edge fallback, clamp,
        no overlap with the hovered rectangle;
  - [x] negative control: a zero movement vector keeps the previous
        quadrant.
- Integration: n/a: the tooltip is browser-only; no server path changes.
- E2E:
  - [x] Chromium (`tests/e2e/test_fulltext_e2e.py`,
        `tests/e2e/test_tooltip_side_e2e.py`): approach from two
        directions, assert quadrant, alpha, pointer-events, Ctrl+C
        clipboard content and the ✓ swap.
