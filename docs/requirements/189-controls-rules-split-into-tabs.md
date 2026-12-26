# 189 - Controls: Rules Split into Tabs (draft)

Status: draft, brainstorm with the operator pending. Source: operator request of
2026-12-03 ~11:20, relayed by Stage 2.0 (`agents-shared/briefs/hub-redesign-20261203.md`).

## User Story

As the operator, I want the Rules page split into an overview and one tab per
module under Controls, so that each place holds one thing and the design stays
simple.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Simplicity is the design element**: not too much in one place; an
   overview first, a drill-down per module.
2. **[Symbols over text](../design-rules.md#symbols-over-text)**, hints in tooltips (design rule of 2026-12-03).

3. **Overview first** (operator pick 2026-12-04): a new first tab
   Overview shows one tile per other tab with its icon, name and a status
   line (a count where the page holds the data, else what the tab holds);
   a tile opens its tab. 182's Diffs becomes a tab; GitHub skips and the hub
   rules stay under Rules. Rejected: every module its own tab (too many
   tabs), Diffs alone without an Overview.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm + questions"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1["🗂️ Tabs + overview"] --> A2{"🧪 Tests green?"}
    A2 -- "🔴 no: fix" --> A1
    A2 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Overview

- [x] Controls opens on Overview, the first of its tabs (`page-firewall.js` CONTROL_TABS).
- [x] Each other tab has a tile with icon, name and a status line: rules, timers, running and waiting jobs and the diff modes as counts, the rest as their hint (`controlsoverview.js`).
- [x] A tile opens its tab; the Overview tab leads back (`controlsOverview`).
- [x] Diffs (182) is a tab of its own.

### Tests

- [x] Unit: the status lines from loaded data and the hints without it, one line per tab (`test_controls_overview.py`).
- [x] Integration: n/a: the page reads only snapshot fields other tests cover.
- [x] E2E: the overview links to each module tab and back at 1366 and 390 (`test_controls_overview_e2e.py`, runs after the install).
