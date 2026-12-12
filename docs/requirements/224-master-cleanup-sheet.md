# 224 - Master Cleanup Sheet

## User Story

As the operator, I want the master cleanup sheet to plan as soon as I open it
and show one clear table grouped by owner, so that I see what can go, how big
it is and how risky, and tick it without broken rows.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Fix + plan on open** (operator pick): opening the sheet asks the host to
   plan at once and shows a spinner with "planning ..." until the list
   arrives; the "nullnullnullnull" rows and the two links glued into one
   ("Branch delete sheetQueue cleanup schedule") are fixed. Rejected: bug
   fixes only, moving the list into Controls → Data.
2. **One table grouped by owner**: per owner a header with count and size,
   per item a tick, the risk colour (blue, orange, red as 198), name, state
   and size. Apply only when something is ticked.
3. The two links stand as separate links under the table.
4. Follows the [design rules](../design-rules.md).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["♻️ A · Sheet"]
        A1["🐞 Null rows and glued links"] --> A2["⏳ Plan on open, spinner"]
        A2 --> A3["🗂️ Table grouped by owner"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] Opening the sheet requests a plan; until it arrives a spinner with
      "planning ..." shows instead of the red "not planned yet" text
      (`page-master.js` openMaster, masterWaiting, masterFollow;
      `mastercleanup.py` master_plan; `kvb-orchestrator-master.path`).
- [x] No row renders the text "null"; each link is its own element
      (`page-master.js` drawMasterList drops empty parts before
      replaceChildren; `style-master.css` .master-links).
- [x] Items group by owner with count and size; each item shows tick, risk
      colour, name, state and size (`page-master.js` masterGroups,
      masterTable, masterRow).
- [x] Apply is disabled while nothing is ticked (`page-master.js`
      drawMasterTotal).

### Tests

- Unit:
  - [x] grouping and the row fields from a fixture plan, items with missing
        fields render a dash, never "null"; negative control
        (`tests/test_hub_master_sheet.py`).
- Integration:
  - [x] the plan request on open reaches the host trigger (path or spool)
        (`tests/test_hub_master.py` request tests;
        `tests/test_master_cleanup.py` partial plans).
- E2E:
  - [x] Chromium: open the sheet without a plan, spinner; with a plan, the
        grouped table, no "null", two separate links
        (`tests/e2e/test_master_cleanup_e2e.py`; runs after the install).
