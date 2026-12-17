# 035 - Match Full Width

## User Story

As the operator, I want to enlarge a Match card to the full width, so that I
can read long diffs and commands without scrolling sideways.

## Decisions (operator-confirmed 2026-11-25; do not re-litigate)

1. **Toggle**: a ⤢ button in the card head switches the card between its
   normal width (at most 960 px) and the full width of the Match area; ⤡
   switches back.
2. **Kept**: the choice is stored per browser, like the Next cards toggle,
   and applies to the following cards too.
3. **Widget**: in a Home widget the full width is the widget's width.
4. **No gain, no button**: where the Match area is at most 960 px wide the
   button is hidden.
5. **Timing**: as 032.
6. **Superseded in part by 393** (operator 2026-12-17): the ⤢ and ⤡
   toggle is now the Wide step of one size button that cycles Normal,
   Wide and Full. That button always shows, because it also reaches Full
   where the Match area is narrow (decision 4 no longer holds); in a Home
   widget it cycles Normal and Wide only. See
   [393](393-match-detail-view-and-head-bar.md).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔍 A · Full width"]
        A1["🧩 Toggle in the card head"] --> A2["💾 Kept in ViewStore"]
        A2 --> A3["✍️ E2E test written"]
    end
    A3 --> C1
    subgraph C["🧪 C · All of 032 to 038"]
        C1["🧪 All tests once"] --> C2{"🟢 Green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> A1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Toggle

- [x] After a click on ⤢ the card's width equals the Match area's inner
      width (within 2 px); after a click on ⤡ it is at most 960 px.
- [x] After a reload the chosen width is kept.
- [x] The deck keys (D, A and Q since requirement 106 moved them off
      → ← ↑) and swiping work unchanged at both widths.
- [x] At 390 px viewport width the button is absent.

### Tests

- [x] Unit: n/a: layout and a stored flag.
- [x] Integration: n/a: no server change.
- [x] E2E: toggle, reload and keys at 1920 and 1366, button absence at 390;
      screenshots.
