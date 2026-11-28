# 105 - Resources Overview and Panel Switcher

## User Story

As the operator, I want to switch Resources between an overview of all
panels and one panel at a time, stepping through them with one button, so
that I can see everything at once or one chart in full size.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **Overview toggle**: an `Overview` toggle in the Resources toolbar; on,
   every panel picked in the Panels menu shows at once (today's layout);
   off, exactly one panel fills the page.
2. **Stepping**: beside it, `‹` and `›` step to the previous and next
   picked panel and wrap around; the `←` and `→` keys do the same while no
   field has focus; the toolbar shows the current panel and its place, for
   example `Hardware 1/5`. Rejected: a segmented bar of all panels; a
   dropdown.
3. **Panels menu stays**: it chooses which panels the overview holds and
   the switch steps through.
4. **Kept per browser**: the mode and the current panel stay in the
   ViewStore.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗂️ A · Overview and switcher"]
        A1["🔀 Overview toggle"] --> A2["⏭️ Step buttons and arrow keys"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Switcher

- [ ] With Overview off exactly one `.res-panel` is visible; with it on,
      every picked panel is.
- [ ] `›` on the last picked panel shows the first, `‹` on the first the
      last; the label reads `<panel> <n>/<count>`.
- [ ] `←` and `→` step while no field has focus and do nothing while an
      input has it.
- [ ] A reload keeps the mode and the current panel.
- [ ] Unpicking the current panel in the Panels menu shows the next picked
      one.

### Tests

- Unit:
  - [ ] The step order with wrap and the move after unpicking (node).
- Integration:
  - n/a: the ViewStore round trip is covered by its existing tests.
- E2E:
  - [ ] A Resources spec toggles the overview, steps with the buttons and
        the keys, and reloads.
