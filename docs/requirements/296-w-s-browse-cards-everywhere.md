# 296 - W and S Browse Cards Everywhere

## User Story

As the operator, I want W and S to always step to the previous and next
Match card, wherever a card deck shows, so that one pair of keys moves me
through my cards without thinking about which view I am in.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **W previous, S next, always**: on the Match screen, in the Home Match
   widget, in the expanded or widened Match view and while the deck is
   idle. W steps back one card, S moves on; neither accepts nor rejects.
2. **File-head jumps on PageUp/PageDown**: jumping between file heads of
   the front card uses only PageUp and PageDown.
3. **Today** (`orchestrator/templates/shortcuts.js`): `match-card-before`
   (w) and `match-card-after` (s) already cover the Match screen, the Home
   Match tile and the idle deck; `match-head-before`/`-after` already sit
   on PageUp/PageDown. The focus mode (`focus-skip` on w, `focus-undo` on
   s) still binds W/S to file moves and is the gap this requirement
   closes. The focus mode's file skip moves to PageDown and its verdict
   take-back to Backspace, like `match-undo` (operator pick 2026-12-07,
   card 84db19db).
4. **Relation**: extends requirements 055 (WASD in Match) and 106 (macro
   and micro keys).
5. **Files**: `orchestrator/templates/shortcuts.js`, `keymap.js`,
   `page-match.js`, `idledeck.js`, `page-home.js`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the 2026-12-07 picks"] --> P2{"✅ Operator approves, incl. focus mode keys?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⌨️ A · Key map"]
        A1["🗺️ W/S bound to card before/after in every deck context"] --> A2["📄 Focus mode file moves off W/S"]
        A2 --> A3["📑 Help sheet and tooltips show the new keys"]
        A3 --> A4{"🧪 Unit + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (try the keys in each view)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Contexts

- [x] On the Match screen, S shows the next card and W the previous one;
      no card is accepted or rejected by either.
- [x] The same holds in the Home Match widget, in the expanded or widened
      Match view and in an idle deck.
- [ ] ~~In focus mode, W and S change the card, not the file.~~ superseded by
      321 (operator pick 2026-12-09)

### File heads

- [x] PageUp and PageDown jump to the previous and next file head of the
      front card; W and S never do.

### Key map

- [x] `shortcuts.js` holds no binding of `w` or `s` on a Match or focus
      context other than card before/after.

### Tests

- Unit:
  - [x] the binding table: every Match deck context maps w and s to card
        before and after;
  - [x] negative control: the current `focus-skip` binding fails it.
- Integration: n/a: keys are client-side; no API changes.
- E2E:
  - [x] Chromium (`tests/e2e/test_match_ws_keys_e2e.py`): press W/S in each
        of the four contexts, assert the shown card id and that nothing is
        decided; press PageDown and PageUp, assert the file head moved. The
        keys of the focus mode belong to 321 and are tested there.
