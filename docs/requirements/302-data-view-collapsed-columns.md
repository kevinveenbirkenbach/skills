# 302 - Data View With Collapsed Columns

## User Story

As the operator, I want each data table to show its three key columns and
fold the rest into narrow labels, with a row's full record in a side
drawer, so that a table fits the screen without horizontal scrolling and I
still reach every field.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Collapsed columns, row drawer**: every table shows 3 key columns in
   full. Every other column collapses to a 24 px strip with a vertical
   label that widens on click. By default there is no horizontal scroll.
   A row click opens a side drawer with all fields.
   - Key columns, operator-confirmed (operator pick 2026-12-09: keep these
     picks) for the nine tables that had none: audit: ts, kind, item ·
     review records: section, key, at · gates rules: branch, action,
     level · gates parents: branch, parent, source · security-accepted:
     date, path, rule · aware commits: sha, subject, ts · aware paths:
     sha, path, status · aware tips: repo, ref, tip · aware answers: key,
     at, value.
   - Rejected: a column picker; a card list.
2. **Filters out of the header**: column headers carry no filter
   controls; filtering goes through the one filter (requirement 298).
3. **Relation**: refines requirements 242 and 268 (data tab).
4. **Files**: `orchestrator/templates/page-data.js`, `datagrid.js`,
   `datalinks.js`, `style-ui.css`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the 2026-12-07 picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗃️ A · Columns"]
        A1["🔑 3 key columns per table"] --> A2["📏 Others as 24 px vertical labels, widen on click"]
        A2 --> A3["🚫 No header filters, no default horizontal scroll"]
        A3 --> A4{"🧪 Unit + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🗄️ B · Drawer"]
        B1["👉 Row click opens a side drawer with all fields"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback (data view screenshots)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Columns

- [x] Every table of the data view declares exactly 3 key columns; they
      render at full width.
- [x] Every other column renders 24 px wide (±1 px) with a vertical
      label.
- [x] Clicking a collapsed column widens it to show its values; clicking
      it again collapses it.
- [x] At 1366×768 with no column widened, no table has
      `scrollWidth > clientWidth`.
- [x] No column header contains a filter input or menu.

### Drawer

- [x] Clicking a row opens a side drawer listing every field of that row
      with its name and value.
- [x] Esc or the close button closes the drawer; the table keeps its
      state.

### Tests

- Unit:
  - [x] every table definition names 3 existing key columns;
  - [x] negative control: a table with 4 key columns fails the check.
- Integration: n/a: the data API stays unchanged.
- E2E:
  - [x] Chromium (`tests/e2e/test_data_tab_e2e.py`): measure key and
        collapsed widths, widen and collapse a column, check no horizontal
        overflow, open and close the drawer, check all fields.
