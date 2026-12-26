# 269 - Every Widget's Open Button Lands on Its Own View

## User Story

As the operator, I want the Open (maximise) button of every Home widget to
show that widget's own full view, so that I never land on the wrong page.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: operator report 2026-12-07 with a screenshot of the
   "Controls: queue" tile. Its Open button leads to the Stream instead of
   Controls → Queue.
   - Cause 1: `homeLink()` in `page-home.js` builds `#<panel id>`, here
     `#stream/queue`, and `Nav.place()` has no route for it, so it falls back
     to the Stream.
   - Cause 2: no Controls tab except Schedules has a hash at all
     (`page-firewall.js` `controlsPage()` writes a hash only for
     `schedules`).
2. **Bug first**: a fix before the features of the hub line, right after
   261.
3. **Every Controls tab addressable**: `#stream/rules/<tab>` opens that
   tab, tab clicks write it, and `#stream/schedules` stays as an alias.
4. **One place for panel routes (SPOT)**: `nav.js` holds the one table of
   panel id → hash (`Nav.panelHash()`), and `homeLink()` and every other
   Open link read it. The special cases in `HOME_LINKS` move there.
5. **A test closes the class**: a unit test walks every `data-panel` id
   declared in the templates. Each one must resolve through
   `Nav.route(Nav.panelHash(id))` to the screen and view that hosts it, and
   a new panel without a route fails the test.
6. **Refactor scope**: only the routing of Open links and Controls tabs, by
   the `kvb-code-refactor` rules: behaviour stays apart from the fixed
   links.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Bug note from operator report"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔗 A · Routes"]
        A1["🗺️ Nav.panelHash table, Controls tab hashes"] --> A2["🏠 homeLink and Open links read it"]
        A2 --> A3{"🧪 Every data-panel resolves?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🖱️ B · Live"]
        B1["🖱️ Click Open on every Home tile"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> A1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Routes

- [x] The Open button of a "Controls: queue" tile opens Controls with the
      Queue tab selected.
- [x] `#stream/rules/queue`, `#stream/rules/models` and
      `#stream/rules/diffs` open their tab; `#stream/schedules` still opens
      Schedules.
- [x] A tab click writes its hash, and a reload keeps the tab.
- [x] `HOME_LINKS` is gone from `page-home.js`; `Nav.panelHash()` is the
      only panel-to-hash table.

### Tests

- Unit:
  - [x] every `data-panel` id in `orchestrator/templates` resolves through
        `Nav.route(Nav.panelHash(id))` to its hosting screen and view;
        negative control: `stream/queue` on the old `homeLink()` resolves to
        the Stream.
  - [x] a template copy with a planted panel id without a route fails the
        test.
- Integration:
  n/a: routing is pure browser code.
- E2E:
  - [x] Chromium at 1366 px: pin every panel to Home, click each Open
        button, and assert the screen, the view and the visible panel.
