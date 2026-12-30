# 221 - Hidden Eye

## User Story

As the operator, I want hidden cards shown as a slashed eye with their count
top right, so that one click brings everything back and another shows only
what I hid.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Eye and count** (operator pick): cards hidden: a slashed eye with the
   count beside it, tooltip "Unhide". A click on the eye unhides all (the
   filter resets); a click on the count shows only the hidden cards, a
   second click returns. Nothing hidden: a plain grey eye, no count,
   tooltip "Nothing hidden". Rejected: the control disappears; one click
   target with the hidden-only view in the filter menu.
2. **Top right** next to the filter funnel (219); the "21 hidden" text pill
   goes away.
3. Same control wherever cards hide (Match, Tasks). **Replaced by
   [480](480-the-board-steers-all-work.md) for the board:** its columns fold
   and hide no card, so the board of Tasks has no eye.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["👁️ A · Eye"]
        A1["👁️ Eye + count, two click targets"] --> A2{"🧪 Unit and E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] With hidden cards the header shows a slashed eye and the count; both
      carry the tooltip "Unhide" (`hiddeneye.js` HiddenEye.look,
      `page-frame.js` hiddenEye, handed to `#page-hidden` through
      `PageBar.hidden()` by `page-match.js` matchScreen and `page-tasks.js`
      tasksScreen for the board; the "N hidden" and "N in hidden columns"
      pills are gone). For the board
      replaced by [480](480-the-board-steers-all-work.md)
- [x] A click on the eye unhides every card; the count disappears
      (`page-match.js` unhideAll: the Show filter, the shared agent: and
      repo: values and the eye-hidden cards; ~~`page-tasks-views.js` boardEye:
      every column until the next Columns pick~~).
      replaced by [480](480-the-board-steers-all-work.md)
- [x] A click on the count shows only the hidden cards; a second click shows
      the normal deck again (`page-match.js` dealt and showHiddenOnly,
      ~~`kanban.js` flowBoard hiddenOnly; Shift+C on the board~~).
      replaced by [480](480-the-board-steers-all-work.md)
- [x] Without hidden cards a plain grey eye shows with "Nothing hidden"
      (`hiddeneye.js` HiddenEye.look, `style-frame.css` .hidden-eye).

### Tests

- Unit:
  - [x] the three states and both click routes, with a negative control
        (a count click that also unhides is caught)
        (`tests/test_hub_hidden_eye.py`, `tests/test_hub_board_views_page.py`,
        `tests/test_hub_board_flow.py`).
- Integration:
  - n/a: hiding is per browser.
- E2E:
  - [ ] ~~Chromium: hide two cards, count 2; count click shows two; eye click
        shows all and the grey eye (`tests/e2e/test_hidden_eye_e2e.py`, runs
        after the install).~~ superseded by 255 (operator pick 2026-12-09)
