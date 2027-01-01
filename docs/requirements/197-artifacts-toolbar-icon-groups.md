# 197 - Artifacts Toolbar: Icon Groups

## User Story

As the operator, I want the Artifacts lane toolbar as tidy icon groups with
its hints in tooltips, so that the bar looks calm and the search field gets
the room.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Groups**: view modes form one segmented icon group, overlays a second;
   every icon names itself in its tooltip.
2. **Hint**: the text "Drag turns · right drag pans · wheel zooms · click
   opens the popup" moves into an ⓘ button's tooltip.
3. **Search**: the find field takes the freed width.
4. **[One control height](../design-rules.md#one-control-height)** for every control of the bar. Rejected: menus
   only (hides the view mode in use).

## Approach

```mermaid
flowchart TD
    subgraph A["🛠️ A · Implementation"]
        A1["🧩 icon groups"] --> A2["ⓘ hint tooltip"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] No visible hint sentence in the bar; the ⓘ tooltip holds it (`page-graph3d.js` layoutTools).
- [x] All bar controls share `--control-h` (`style-ancestry.css` .space-tools).
- [x] The find field grows to the free width.
- [x] A group, not its buttons, takes `--control-h`; every button stays inside its group's frame, the pressed one included (`style-ui.css` .art-head .segmented).

### Tests

- [x] Unit: n/a: layout only.
- [x] Integration: the page render test finds the ⓘ button and no hint text node.
      Proof: `tests/test_hub_graph3d_tools.py`, `test_every_lane_bar_holds_one_focusable_info_icon_whose_tooltip_carries_the_hint` and `test_no_text_node_of_the_bar_says_the_hint_or_any_other_sentence`; the whole bar in `tests/e2e/test_artifacts_head_e2e.py`, `test_chromium_shows_one_info_icon_and_no_part_of_the_hint_as_text_in_the_whole_bar_of_the_3d_view`.
- [x] E2E: a screenshot at 1280 px shows one row without wrapping and no button outside its group (`test_artifacts_head_e2e.py` protruding).
