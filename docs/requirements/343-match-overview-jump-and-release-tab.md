# 343 - Match Overview Jump, Select All and Release Tab

## User Story

As the operator, I want to jump from any file of a card straight to its summary page, mark every file fine or none there, and on the Release card step with Tab through the cards that still need a manual release, so that I finish a deck with the keyboard alone and never detour through the card view.

## Decisions (operator-confirmed 2026-12-13; do not re-litigate)

1. **Jump to the summary (M1, G1)**: C (left hand) and comma (right
   mirror) jump from a file page to the card's summary page and back to the
   file they left; on a pad, Y (requirement 344).
2. **Select all (M2)**: X marks every file fine, Shift+X clears every
   verdict; the summary page also shows both as buttons. The seen gate
   stays: a file never opened keeps Accept disabled after X.
3. **Release card Tab (M3)**: Tab moves the focus to the next card that
   still needs a manual release, Shift+Tab to the previous; Space runs the
   focused card's main action. Tab never releases by itself.
4. **Grant 0 (M4)**: the inbox's "Grant N" button is disabled and greyed at
   zero selected rows, or reads "Select" and selects the first row when the
   view has rows; it never offers "Grant 0".
5. **Summary Tab-Tab**: the hotfix focus-summary-tab-accepts (first Tab
   releases the read files, the second accepts, Shift+Tab undoes) stays as
   built; this requirement does not change it.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🃏 A · Summary"]
        A1["⌨️ C and comma: summary and back"] --> A2["✅ X all fine, Shift+X none, buttons"]
        A2 --> A3{"🧪 Unit green, negative control fails?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🚀 B · Release card and Grant"]
        B1["⇥ Tab and Shift+Tab over cards needing manual release"] --> B2["🔘 Grant 0 disabled or Select"]
        B2 --> B3{"🧪 Unit green, e2e in CI green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, own PR, merge into local"]
```

## Acceptance Criteria

### Summary

- [x] On file page 3 of a card, C shows the summary page; C again shows file page 3 (unit and e2e).
- [x] Comma does the same as C (unit).
- [x] X sets every file's verdict to fine; Shift+X removes every verdict; both buttons on the summary page do the same (unit).
- [x] After X with one file never opened, Accept stays disabled and names
      that file (unit) (`tests/e2e/test_match_overview_e2e.py`
      test_chromium_after_x_a_file_never_opened_keeps_accept_disabled_and_named_until_it_is_opened).

### Release card

- [x] With three cards needing a manual release, Tab focuses them in order and wraps; Shift+Tab goes back (e2e in CI).
- [x] Tab alone releases nothing: the release count is unchanged after three Tabs (e2e in CI).
- [x] Space on a focused card runs its main action (e2e in CI).

### Grant

- [x] With no row selected the Grant button is disabled or reads "Select"; its text never contains "Grant 0" (unit over page-inbox.js and page-grant.js).

### Tests

- Unit: key map entries, summary jump, select all, seen gate, Grant label.
- Integration: n/a: no server-side change.
- E2E: in CI only: summary jump, Release card Tab order, Grant button at zero.
