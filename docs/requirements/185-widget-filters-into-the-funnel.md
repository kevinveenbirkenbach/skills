# 185 - Widget Filters into the Funnel

## User Story

As the operator, I want a widget's range and view switches to move into its
funnel menu, so that widgets such as Resources: accounts keep their space for
the content.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Resources: accounts first**: the range switch Month / Next quarter /
   Year and the date range line leave the widget head and become a section
   of the widget's funnel menu (relayed by Stage 2.0, 11:15).
2. **Pattern for every widget**: a widget registers such switches with the
   funnel (`Funnel` registry, `funnel.js`) instead of drawing them in its
   head; the funnel badge counts a non-default pick.
3. **[Symbols over text](../design-rules.md#symbols-over-text)**: the head keeps at most icons; the active range
   shows in the funnel tooltip.

Open for the operator's feedback round: which other widgets move their
switches first (Accounts view switch Used | Remaining, Auto forecast, Header
chip).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎛️ A · Accounts widget"]
        A1["🔀 range switch as funnel section"] --> A2{"🧪 Unit + E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Accounts widget

- [x] The Resources: accounts head shows no Month / Next quarter / Year switch and no date range line; the range is the calendar's tooltip (`page-account-calendar.js` accountCalendar).
- [x] The widget funnel menu has a Range section with the three picks; a pick redraws the widget and is kept in the hub settings (`accountSpanItems`, `pickAccountSpan`).
- [x] The funnel badge counts 1 while the range is not the default (the default pick is a switch).

### Tests

- [x] Unit: the funnel section items and the badge count for a non-default range (`test_hub_accounts_page.py`).
- [x] Integration: n/a: the pick already round-trips through the existing settings endpoint, covered by its tests.
- [x] E2E: pick Year in the funnel; the widget head stays without the switch and the bars span a year (`test_accounts_calendar_e2e.py`, runs after the install).
