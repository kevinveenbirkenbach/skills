# 360 - Agent Priority Order on Home

## User Story

As the operator, I want to reorder the agents in the Home view's "Agents:
priority" widget, so that I change the order without opening the Agent
priority page.

## Decisions (operator-confirmed 2026-12-14; do not re-litigate)

1. **Same handling as the page** (card 821ff693): the Home widget "Agents:
   priority" gets drag and Alt+↑/↓, the dashed unsaved rows, ✓ Save and ↺
   of 305 decision 6.
2. **One list**: the widget renders the Agent priority page's list
   (`page-agent-order.js`) instead of its own read-only list in
   `page-home.js` `homeOrder()`.
3. **One signed order**: ✓ signs the order once, as on the page; widget
   and page show the same signed order.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Implementation"]
        A1["↕️ Home widget uses the page's list"] --> A2{"🧪 Unit, integration, E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Widget

- [x] Dragging an agent row in the Home widget to another place marks the
      moved rows dashed and shows ✓ and ↺.
- [x] Alt+↑ and Alt+↓ on a focused row move it.
- [x] ✓ signs the order once; the Agent priority page then shows the same
      order (owner 2026-12-29, issue 70).
      Proof: `tests/test_hub_agent_priority_cycle.py`
      `test_save_asks_the_passkey_for_exactly_the_shown_order_and_hands_its_proof_over`,
      `test_the_home_widget_is_the_page_list_kept_in_one_box_with_drag_keys_save_and_reset`.
- [x] ↺ or a reload drops an unsaved order.
- [x] `homeOrder()` in `page-home.js` builds no list of its own.

### Tests

- Unit:
  - [x] The shared list renders in the widget with drag handles and keys.
- Integration:
  - [x] An order saved from the widget is the order the hub returns.
- E2E:
  - [x] Drag in the Home widget, save, and the Agent priority page shows
        the new order.
