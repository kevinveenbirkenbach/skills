# 158 - Full Text Tooltip

## User Story

As the operator, I want a well-designed tooltip that shows the whole text of
anything the hub shortens, so that I see exactly what an agent says and
nothing gets lost.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Hub-wide**: one tooltip component replaces the native `title` on every
   shortened text: the 120-character headline cap, CSS ellipsis, shortened
   paths and commands. Rejected: the Match headline only.
2. **Whole text, readable**: it wraps, is at most 60 % of the window wide,
   scrolls beyond 50 % of the window height, sets commands and code in
   monospace and follows the hub design (card, border, shadow, light and
   dark).
3. **Stays usable**: it opens after 300 ms of hover or on focus, stays open
   while the pointer is over it so text can be selected, has a Copy
   button, closes on Esc; on touch a long press opens it.
4. **From the data, not the DOM**: its content comes from the full data
   field, never from the shortened text on screen.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["💬 A · Tooltip"]
        A1["🧩 One tooltip component"] --> A2["🔁 Every shortened text uses it"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Tooltip

- [x] A decision card with a 1200-character question shows all 1200
      characters in the tooltip (`fulltext.js`).
- [x] The pointer can move into the tooltip and select text; Copy copies
      the whole text; Esc closes it (`fulltext.js`).
- [x] At 1920 and 390 the tooltip stays inside the window
      (`test_hub_fulltext.py` placement).

### Coverage

- [x] A static check finds no shortened text that keeps a native `title`
      without the tooltip.

### Tests

- Unit:
  - [x] Full text from data, placement inside the window, the static
        check with a negative control.
- Integration:
  - n/a: page-only change.
- E2E:
  - [x] Hover, select, Copy and Esc on a Match headline and a shortened
        path at 1920 and 390 (`test_fulltext_e2e.py`, runs after the
        install).
