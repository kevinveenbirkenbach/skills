# 345 - Grouped Context Menu with a Radial Pad Mode

## User Story

As the operator, I want one hub-wide right-click menu in fixed groups with key hints and type-to-filter, and the same menu as a radial wheel on a gamepad, so that every object's actions are easy to find with mouse, keyboard or pad.

## Decisions (operator-confirmed 2026-12-13; do not re-litigate)

1. **Form (C1)**: a list in fixed groups with a heading each, in this
   order: actions on the object, navigation, view and filter, share and
   copy, dangerous (last, red). Each row has an icon and its key hint;
   typing filters the rows; at most one submenu level; the three most
   recently used actions of that object type sit on top. Rejected: radial
   only (crowded with many actions), and the command palette prefiltered
   (less spatial).
2. **Pad and touch**: L3 on a gamepad (requirement 344) or a long press
   opens the same groups as a radial menu of 6 to 8 segments, picked with
   the stick. A long press on a tab with sub-views opens its flyout
   instead (253).
3. **Hub-wide refactor**: every existing right-click menu (Match deck and
   show filter of requirement 097, board, agents, funnel menu of 142, field
   history, Harbour objects of 346) moves onto this one component; their
   actions keep their behaviour.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📋 A · Component"]
        A1["🧩 One menu: groups, icons, key hints, filter, recent"] --> A2["🎡 Radial mode for pad and long press"]
        A2 --> A3{"🧪 Unit green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🔁 B · Migration"]
        B1["🔀 Every right-click menu onto the component"] --> B2{"🧪 Existing menu tests green, e2e in CI green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, own PR, merge into local"]
```

## Acceptance Criteria

### Component

- [x] A menu built from actions of all five groups renders the group headings in the fixed order with the dangerous group last and red (unit).
- [x] Typing "pau" leaves only rows whose label contains it (unit).
- [x] After using "Pause" on a task, the next menu on a task lists it in the recent group (unit).
- [x] A submenu inside a submenu is refused by the builder (unit).
- [x] A long press of 500 ms on touch, or L3 on a stubbed pad, opens the radial form with the same actions (unit).

### Migration

- [x] No module outside the component builds its own context menu element (grep test over orchestrator/templates).
- [x] The existing menu tests of the Match show filter, funnel menu and board pass unchanged (unit).

### Tests

- Unit: builder, order, filter, recent, depth, radial mode.
- Integration: n/a: client-side only.
- E2E: in CI only: right-click on a Match card, a board task and an agent shows the grouped menu.
