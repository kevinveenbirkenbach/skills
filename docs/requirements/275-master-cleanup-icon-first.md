# 275 - Master Cleanup Sheet, Icon First

## User Story

As the operator, I want the master cleanup sheet to speak in icons with
tooltips instead of sentences, grouped and scannable, so that I see at a
glance what can go, how risky it is and how much it frees.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: operator screenshot 2026-12-07: the legend sentence "Blue and
   orange start ticked, red does not", the written-out links "Branch delete
   sheet" and "Queue cleanup schedule" and the long CLI ONLY texts make the
   sheet cluttered. Icons beat text; the table's descriptive texts stay.
2. **Risk icons as head toggles**: the legend sentence goes. The risk column
   head carries three icons (low, medium, high) with tooltips; each ticks or
   unticks all items of its class. Each row shows its class icon instead of
   the coloured dot.
3. **Owner groups collapse**: each owner is a collapsible group with icon,
   item count and size; open by default while it has ticked items.
4. **Terminal icon for sudo**: items that run on the host as CLI ONLY carry a
   terminal icon with the tooltip "runs in your terminal (sudo)"; the state
   text loses its `CLI ONLY ·` prefix.
5. **Links become icon buttons**: the branch delete sheet and the queue
   cleanup schedule are icon buttons beside Apply, named by tooltip and
   `aria-label` only.
6. **Footer bar**: the ticked size shows as a bar against the plan's total,
   with the number beside it.
7. **Planning line**: "planning ... waiting for pkgmgr, skills" becomes the
   owners' icons with a spinner each until their plan arrives.
8. **Order**: hub line, right after 274. Rejected: tiles per owner, two
   panes.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from operator screenshot"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧹 A · Sheet"]
        A1["🛡️ Risk icons, head toggles"] --> A2["📂 Collapsible owner groups"]
        A2 --> A3["⌨️ Terminal icon, icon links, size bar, planning icons"]
        A3 --> A4{"🧪 Unit + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Sheet

- [x] The sheet holds no legend sentence; the risk head shows three icons,
      each with a tooltip naming its class and its default tick
      (`page-master.js` openMaster, masterRiskHeads, MASTER_RISKS).
- [x] A click on the medium head icon unticks every medium item when all are
      ticked and ticks them all otherwise; the footer total follows
      (`page-master.js` masterToggle, drawMasterTicks).
- [x] Every row's risk cell is an icon with `role="img"` and an
      `aria-label`; no `.master-dot` remains (`page-master.js`
      masterRiskIcon; `style-master.css`).
- [x] A sudo item shows the terminal icon and its state text starts without
      `CLI ONLY` (`page-master.js` masterItem, masterRow).
- [x] Each owner group collapses and expands by its head; the head shows
      icon, count and size (`page-master.js` masterGroup, masterOpen).
- [x] The two related sheets are icon buttons with tooltip and
      `aria-label`, no visible text (`page-master.js` MASTER_LINKS,
      openMaster).
- [x] The footer shows a bar whose width is ticked size over total size
      (`page-master.js` masterShare, drawMasterTicks).
- [x] While an owner plans, its icon carries a spinner; the line reads no
      sentence (`page-master.js` masterWaiting, MASTER_PLANNERS).

### Tests

- Unit:
  - [x] the head toggle's tick rule per class and the bar ratio;
        negative control: today's sheet renders the legend sentence
        (`tests/test_hub_master_sheet.py`).
- Integration:
  n/a: the plan's data shape stays as it is; the planner no longer writes
  the unused `urgency`, `disk` and `ram` (`master.py` plan;
  `tests/test_master_cleanup.py`, `tests/test_hub_master.py`).
- E2E:
  - [x] Chromium at 1366 and 390 px with a fixture plan of three owners and
        all three risks: toggles, collapse, icon buttons, bar; screenshots
        (`tests/e2e/test_master_cleanup_e2e.py`; runs after the install).
