# 292 - Icon Navigation Rows

## User Story

As the operator, I want the hub's navigation as attached rows of symbol
buttons that grow out of the module icon, level by level, so that I reach
any view in a few clicks and always see where I am.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Attached button rows**: the active module icon grows into a tab that
   flows into a row of its sub-views. The next level opens as a row below,
   attached to the active button above, up to 4 levels deep. A breadcrumb
   shows the path.
   - Rejected: a left sidebar tree; a mega menu.
2. **Only symbols**: every navigation button shows only its symbol; its
   name and description come from the quiet tooltip (requirement 291).
   Breadcrumb segments are symbols too. (Operator addition.)
3. **Relation**: builds on the top bar (requirement 252) and the tab
   sub-views (requirement 253); where they conflict, these rows win. Leaf
   pages are requirement 293.
4. **Files**: `orchestrator/templates/nav.js`, `pagebar.js`,
   `page-tabflyout.js`, `style-tabs.css`, `style-frame.css`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the 2026-12-07 picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗂️ A · Navigation model"]
        A1["🌳 One tree of modules and sub-views, max depth 4"] --> A2["🔣 Symbol and tooltip text per node"]
        A2 --> A3{"🧪 Unit green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🧩 B · Rows"]
        B1["🪄 Module icon grows into a tab, row attached"] --> B2["⬇️ Next level as a row below, breadcrumb"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (navigation screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Structure

- [x] Opening a module turns its icon into a tab joined to a row holding
      one button per sub-view; no gap separates tab and row.
- [x] Choosing a sub-view with children adds a row directly below, joined
      to the chosen button; at most 4 rows exist at any time.
- [x] The navigation tree contains no node deeper than level 4 (checked
      over the whole tree).
- [x] A breadcrumb of symbols shows the active path; clicking a segment
      opens that level.

### Symbols

- [x] No navigation button or breadcrumb segment renders visible text;
      each has a non-empty tooltip naming it.
- [x] Every navigation button has an accessible name equal to its tooltip
      title.

### Tests

- Unit:
  - [x] the navigation tree: depth ≤ 4, every node has a symbol and a
        tooltip text, no duplicate route;
  - [x] negative control: a 5-level fixture fails the depth check.
- Integration: n/a: navigation is client-side; routes stay unchanged.
- E2E:
  - [x] Chromium: walk the deepest module branch (level 3 today, level 4
        once the tree holds such a node), assert the joined rows, the
        breadcrumb and that a breadcrumb click returns to level 2; no
        visible text inside the navigation rows.
        Proof: `tests/e2e/test_tab_flyout_e2e.py`,
        `test_chromium_walks_the_deepest_branch_by_clicks_on_rows_joined_to_the_tab_without_visible_text_and_a_crumb_returns_to_level_2`.
