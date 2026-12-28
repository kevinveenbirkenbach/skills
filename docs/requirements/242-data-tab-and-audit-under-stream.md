# 242 - Data tab and Audit under Stream

## User Story

As the operator, I want the hub's data in its own clear tab and the audit
log next to the other streams, so that I find every store in one place and
the top menu holds only what I use as a destination.

## Decisions (operator-confirmed 2026-12-05; do not re-litigate)

1. **Own data tab** (card 28bcf3710baa86ff): a top-menu tab showing only a
   database icon, out of Controls. Left: every hub store (audit, gates,
   review, security-accepted, aware, flows, people, jobs, register), each
   with its row count and last change; a store that does not exist yet says
   which tool creates it. Right: one table with a sticky header, long cells
   cut, a click on a row expands it to formatted JSON, a search and a filter
   per column. Read-only. Rejected: a Stream sub-tab, staying in Controls
   with bug fixes only.
2. **Audit as a Stream sub-tab** (card cd961685c562ff58): Stream has the
   sub-tabs Radio, Audit and Controls; the top menu loses its audit icon;
   old `#stream/audit` links keep working. Rejected: audit rows merged into
   the Stream timeline behind a filter.
3. **No stray text**: an absent value renders nothing, never the word
   `null`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛢️ A · Data and navigation"]
        A1["🗄️ Store list with counts, creators, row JSON"] --> A2["🧭 Data tab, Audit under Stream, null removed"]
        A2 --> A3{"🧪 Unit, integration and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Data

- [x] `/api/data` lists every store of decision 1 with `rows`, `changed`
      and, when absent, `created_by` (`audit.py` Auditing.stores and
      store_list, read-only connections; `tests/test_hub_data_stores.py`).
- [x] The data tab is a top-menu entry with only a database icon and an
      accessible name; Controls no longer holds a data panel (`nav.js`
      TABS and ICONS, `page-data.js` dataScreen, `page-firewall.js`
      CONTROL_TABS; `tests/test_hub_nav.py`).
- [x] A row click expands it to formatted JSON; search and the column
      filters narrow the visible rows (`datagrid.js`, `page-data.js`;
      `tests/test_hub_data_view.py`).
- [x] No data view renders the text `null` for an absent value
      (`datagrid.js` shown and rowObject; the old Controls panel with its
      `replaceChildren(null, …)` is gone; `tests/test_hub_data_view.py`
      with a negative control).

### Navigation

- [x] Stream shows the sub-tabs Radio, Audit and Controls; the top menu
      has no audit icon (`nav.js` STREAM_TABS, `page-filters.js`
      streamTabs on the Stream, Audit and Controls screens;
      `tests/test_hub_nav.py`).
- [x] `#stream/audit` opens the Audit sub-tab (`tests/test_hub_nav.py`).

### Tests

- Unit:
  - [x] `tests/test_hub_nav.py`: Audit is a Stream sub-tab, the data tab
        a top tab, old hashes route.
- Integration:
  - [x] `tests/test_hub_data_stores.py`: every store listed, an absent one
        with `created_by`, row counts match a fixture.
- E2E:
  - [x] `tests/e2e/test_data_tab_e2e.py`: open the data tab, pick a store,
        expand a row, no `null` text on the page.
