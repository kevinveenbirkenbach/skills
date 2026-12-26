# 320 - Maximize Opens the Origin

## User Story

As the operator, I want the maximize button of every Home widget to open
the exact view the widget came from, so that one click takes me from the
summary to the full place where I can act, and no widget leads nowhere.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Declared origin**: every widget declares its origin hash where it is
   registered; maximize navigates there. Today the hash is guessed from
   the panel id (`page-home.js:289-297` `homeLink()`, `HOME_LINKS` and
   `HOME_SCREENS` at `:278-280`), and `Panels.panel()`
   (`panels.js:80`) takes no origin.
2. **Known broken**: the Controls › Queue widget and the Agents views.
   The queue widget is registered as `stream/queue`
   (`page-home.js:197`), so `homeLink()` returns `#stream/queue`, a view
   Stream does not have (`nav.js:17` `STREAM_VIEWS`); the queue lives at
   `#rules/queue` (`nav.js:19`), and at `#tasks/queue` once 316 lands.
3. **Proof**: an E2E spec clicks maximize on every registered widget and
   asserts the resulting hash.

4. **Agents views pinned by the spec** (proposal, operator may revise):
   their ids map to `#agents/orbit` and the like, which `nav.js` `VIEWS`
   holds; the E2E spec of decision 3 pins the cause down first.
5. **Schedules like the queue** (proposal, operator may revise):
   `stream/schedules` maps to `#stream/schedules` today while schedules
   live at `#rules/schedules` (`nav.js` `MOVED`); it declares that origin.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔍 A · Spec first"]
        A1["🧪 E2E clicks maximize on every widget"] --> A2["📋 List of wrong hashes"]
        A2 --> AF{"💬 Operator feedback on the failure list?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🧭 B · Declared origins"]
        B1["🧩 Panels.panel and item take an origin"] --> B2["🔁 Every registration declares it"]
        B2 --> B3["🗑️ homeLink guesses removed"]
        B3 --> B4{"🧪 Unit + E2E green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots of queue and agents?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Declared origins

- [x] `Panels.panel()` and `Panels.item()` take an origin; registering a
      widget without one throws in a unit test.
- [x] `HOME_LINKS` and `HOME_SCREENS` are gone; `homeLink()` returns the
      declared origin (plus `?open=<pin key>` for items).
- [x] The queue widget's maximize opens the queue view (`#rules/queue`,
      or `#tasks/queue` after 316).
- [x] Each Agents view widget's maximize opens that view with its content
      shown.

### Proof

- [x] The E2E spec pins every widget of the registry, clicks its
      maximize, and asserts `location.hash` equals the declared origin
      and the target view rendered (its `data-panel` or leaf present).
- [x] The spec reads the widget list from the registry, so a new widget
      is covered without editing the spec.

### Tests

- Unit: registry refuses a widget without origin; `homeLink()` returns the
  declared origin for a panel and an item; negative control: a guessed
  hash from the id fails.
- Integration: n/a: maximize is pure client navigation with no server
  side.
- E2E: `tests/e2e/test_home_tile_open_e2e.py` (`make e2e`) extended to
  every registered widget, read from the registry: maximize lands on the
  declared hash and the view renders; the queue and Agents widgets
  included.
