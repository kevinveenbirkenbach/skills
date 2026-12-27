# 298 - One Filter in the Bottom Bar

## User Story

As the operator, I want exactly one filter funnel, always in the same spot
of the bottom status bar, whose menu holds both the hub-wide filters and
the current page's own entries, so that I never hunt for a second funnel
and never read filter state scattered over the page.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Bottom bar, context sub-entries**: ONE orange funnel in the bottom
   status bar on every page; the bottom design is the base. Its menu has
   an "Everywhere" group (agents, silent > 1 d, expired, kinds) and a
   "This page: <section>" group. Pages register their own entries.
   - Rejected: the funnel top right; two tabs in the menu.
2. **Removed**: the top-right funnel and every per-widget funnel.
3. **Badge**: the funnel's badge counts the active filters.
4. **Filter state only in the filter menu**: no "N agents hidden · Show
   all" line anywhere; the menu is the one place that shows what is
   filtered.
5. **Relation**: refines requirements 255 (one global filter, bottom
   left) and 185 (widget filters into the funnel); the status bar is
   requirement 220.
6. **Files**: `orchestrator/templates/funnel.js` (today builds the "Show
   all" line and `funnel-widget`), `page-funnel.js`, `page-filters.js`,
   `page-artfilter.js`, `style-funnel.css`, `index.html.j2`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the 2026-12-07 picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧮 A · Filter model"]
        A1["🌍 Everywhere group: agents, silent > 1 d, expired, kinds"] --> A2["📄 Page registry: This page: section entries"]
        A2 --> A3["🔢 Badge = active filter count"]
        A3 --> A4{"🧪 Unit green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🟧 B · One funnel"]
        B1["⬇️ Orange funnel in the bottom bar on every page"] --> B2["🗑️ Remove top-right, widget funnels, hidden-count lines"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (menu screenshots on 3 pages)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### One funnel

- [x] Every page has exactly one funnel element, inside the bottom status
      bar, coloured orange.
- [x] No funnel exists in the top bar or inside any widget.

### Menu

- [x] The menu's first group is "Everywhere" with agents, silent > 1 d,
      expired and kinds.
- [x] The second group is titled "This page: <section>" and lists only
      entries the open page registered; a page without entries shows no
      second group (operator pick 2026-12-09).
- [x] A filter set in "Everywhere" still applies after switching pages.

### Badge and state

- [x] The badge shows the number of active filters and hides at zero.
- [x] No page renders a "hidden" or "Show all" line outside the filter
      menu (operator pick 2026-12-09); the hidden eye of 221 and 266
      decision 7 (a slashed eye with a bare count, no text line) stays in
      `#page-hidden` (robot decision 2026-12-11: the code ships it).

### Tests

- Unit:
  - [x] page entry registration and removal on page change; badge count;
  - [x] negative control: a widget asking for its own funnel gets none.
- Integration:
  - [x] the hub's rendered `index.html.j2` holds one funnel anchor.
- E2E:
  - [x] Chromium (`tests/e2e/test_funnel_menu_e2e.py`,
        `tests/e2e/test_filter_panel_e2e.py`): on Home, Match and Queue
        count funnels, open the menu, check both groups, set an agent
        filter, switch pages, check it holds and the badge reads 1.
