# 118 - Accounts Calendar

## User Story

As the operator, I want a calendar of my active subscriptions with their
weekly cycles, renewals and ends, so that I see how long each account
still runs and which week is ahead of its pace.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **Table or Calendar**: a `Table | Calendar` switch in the Accounts
   head, kept in the hub settings.
2. **Timeline rows**: one row per active account (inactive ones of 111
   are hidden), the span switchable `Month | Next quarter | Year`,
   default Month. Each weekly cycle is a segment; ⟳ marks every weekly
   reset, 📅 the resubscribe date, ↻ continues past it when autorenew is
   on, ⛔ marks the end when it is off. A line marks today; the current
   account's row carries the blue highlight of 110.
3. **Colours**: the current week in the pace colour of 110, past weeks by
   their actual use, future weeks neutral, or coloured by the forecast
   while Auto forecast (069) is on.
4. **Hover**: a segment's tooltip names its dates, the used share and the
   pace.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📅 A · Calendar"]
        A1["🔀 Table and Calendar switch"] --> A2["📊 Timeline rows with cycle segments and icons"]
        A2 --> A3["🌈 Pace and forecast colours"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Calendar

- [ ] The switch flips between table and calendar and a reload keeps
      it.
- [ ] Inactive accounts have no row.
- [ ] For a fixture account the ⟳, 📅, ↻ and ⛔ marks sit at their dates.
- [ ] The spans show one, three and twelve months; Month is the
      default.

### Colour

- [ ] The current week's segment carries the pace colour; future weeks
      are neutral with Auto forecast off and forecast-coloured with it
      on.
- [ ] A segment's tooltip names dates, used share and pace.

### Tests

- Unit:
  - [ ] Cycle segments, mark dates and colours over fixture accounts
        (node).
- Integration:
  - n/a: the accounts endpoint already carries every field.
- E2E:
  - [ ] An accounts spec switches to the calendar, changes the span and
        checks marks and colours.
