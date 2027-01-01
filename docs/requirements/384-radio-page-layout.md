# 384 - Radio Page Layout

## User Story

As the operator, I want the Radio page to show a frameless speak module on
top and the history filling all the remaining height, under one coherent
one-row bar, so that I read more radio at a glance and the page looks the
same in the tab and in the Home widget.

## Decisions (operator-confirmed 2026-12-15; do not re-litigate)

1. **Frameless input on top, history fills the rest** (pick a8b2f9a2): the
   speak module loses its outer card frame and heading and sits flush at
   the top; the History card stretches to the bottom of the viewport and
   only its list scrolls. Rejected: history on top with input at the
   bottom (chat style; breaks the speak-first habit); keeping the frame
   with a smaller padding (the frame itself was the complaint).
2. **One-row history bar, filters behind a button** (pick 9727fa57): the
   bar holds the tabs Sent / Received / All with counts, the search field
   and one Filter button; the four selects (Class, Sender, Recipient,
   Agent) and Clear move into a popover opened by that button. The button
   shows the number of active filters. Rejected: two rows as today
   (disjointed); chips always visible in one long row (overflows narrow
   widths).
3. **Size-driven via container query** (pick d116a96a): the page is a CSS
   size container; below a width threshold the tabs show icon plus count
   only and the search collapses to an icon that expands on focus. The
   Home widget and the tab share the same code; no widget-specific
   branch. Rejected: a separate widget layout (two codes to keep in
   step); a viewport media query (the widget is narrow on a wide screen).
4. **Counts are consistent**: All counts every row Sent and Received count,
   so All ≥ Sent and All ≥ Received always hold. Sent today counts the
   whole message ledger while All counts only radio rows of the chosen
   time range (seen: Sent 346, All 299). All becomes the union of the
   radio rows and the sent ledger rows, deduplicated by key, and every tab
   uses the same time range.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔢 A · Consistent counts"]
        A1["🧮 All = union, one time range"] --> A2{"🧪 Unit green, negative control red on base?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["📐 B · Layout and bar"]
        B1["🎨 frameless speak, full-height history, one-row bar, filter popover"] --> B2{"🧪 E2E green in tab and widget?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit card, install from local"]
```

## Acceptance Criteria

### Counts

- [ ] `RadioSet.counts` returns `all >= sent` and `all >= received` for any
      rows and ledger (unit, including a ledger longer than the radio rows).
- [ ] A sent ledger row outside the chosen time range is counted in no tab
      (unit).
- [ ] A sent message that also arrives as a radio row is counted once in
      All (unit, same key).

### Layout

- [ ] The speak module on the Radio tab has no border, no box shadow and no
      card heading (E2E computed style).
- [ ] The bottom edge of the History card is within 2 px of the bottom of
      the page area at 1366x768 and 1920x1080 (E2E).
- [x] With more rows than fit, only the history list scrolls; the page
      itself does not (E2E `scrollHeight` of the page equals its
      `clientHeight`) (`tests/e2e/test_radio_layout_e2e.py`
      `test_chromium_lays_the_radio_out_without_overflow_one_line_rows_popup_and_four_home_pins_at_four_widths`).

### History bar

- [ ] Tabs, search and the Filter button sit in one row: their bounding
      boxes share one top within 2 px (E2E).
- [ ] The four selects and Clear are not visible until the Filter button is
      pressed, and are visible after (E2E).
- [ ] With two active filters the Filter button shows `2` and its
      accessible name says two filters are active (E2E).
- [ ] Escape and a click outside close the filter popover; focus returns to
      the Filter button (E2E).

### Widget

- [ ] The page element declares `container-type: inline-size` (E2E computed
      style).
- [ ] In the Home widget at its default size, the tabs show icon and count
      without label text and the search is collapsed to an icon (E2E).
- [ ] At the Radio tab's full width the same tabs show their label text
      (E2E).
- [ ] No horizontal scrollbar in the widget or the tab at 320 px container
      width (E2E).

### Tests

- Unit: the three Counts criteria over `RadioSet.counts` and
  `RadioSet.logRows` through the node probe; a negative control proving
  the first fails on the base code.
- Integration: n/a: no server change; the counts come from state the hub
  already serves.
- E2E: one spec for layout and bar in the Radio tab, one for the Home
  widget; screenshots of tab and widget, filter popover open and closed,
  for the operator's feedback checkpoint.
