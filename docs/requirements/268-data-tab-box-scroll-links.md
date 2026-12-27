# 268 - Data Tab in One Box, Live Scroll and Links Out

## User Story

As the operator, I want the Data tab framed in one box that fits the window,
scrolling that follows new rows without jumping, and every id in a row
linked to where it lives, so that I can read the audit log calmly and jump
between it and the cards, jobs and agents it names.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: operator screenshot 2026-12-07 08:00 of `#data`, audit store.
   The page has no frame. The table runs into the sky and footer band. The
   ts column shows epoch seconds. The item column shows cut raw JSON. Only
   the newest 200 of 4684 rows load. Nothing in a row links anywhere. The
   store list shows `no such column: rowid` for the review store.
2. **One box**: the store list on the left and the table on the right share
   one box. Its height fills the window between the top and the bottom bar,
   with the same margin above and below. Only the table scrolls, and its
   head with the filters stays put. Rejected: two boxes side by side.
3. **Live follow**: at the top, new rows appear in place. Scrolled down, the
   table never jumps; a pill `N new ↑` appears and scrolls to the top on
   click.
4. **Load older**: reaching the end loads the next 200 rows. Filters and the
   search run on the server over the whole table, not only the loaded rows.
5. **Jump to a row**: `#data/<store>/<table>/<key>` opens the store, scrolls
   to the row, highlights it and expands its JSON.
6. **Links out**: an id in a row links to its view:
   - card or approval → its Match card
   - `operator/…` → its operator row
   - job → Jobs
   - decision → its decision card
   - `file:` → the file diff
   - queue job → its queue row

   An actor that names an agent links to it in Agents, with its face. An id
   whose target is gone stays grey and plain.
7. **View options**: two switches in the page's view settings, off by
   default:
   - readable time: `08:00:12` or `2 min ago`, the exact time in the hub
     tooltip, and a click opens the Stream at that moment;
   - item short form: the main fields (id, code, status) as chips in place
     of the cut JSON.

   The expanded JSON stays in both cases.
8. **Store errors**: a store the tab cannot read shows why in its row, and
   the review store loads without `no such column: rowid`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from screenshot + choices"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗂️ A · Box and scroll"]
        A1["📦 One box, window height, sticky head"] --> A2["🔄 Live follow + new-rows pill"]
        A2 --> A3["⬇️ Load older, server-side filter"]
        A3 --> A4["🎯 Row deep link"]
        A4 --> A5{"🧪 Unit green?"}
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> B1
    subgraph B["🔗 B · Links and options"]
        B1["🔗 Ids and actors link out"] --> B2["⚙️ Readable time, item chips switches"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Box and scroll

- [x] At 1366 × 768 and 390 × 844 the box's top and bottom margins are
      equal; no row shows outside the box.
- [x] The table head with its filters stays visible while the rows scroll.
- [x] Scrolled 20 rows down, a new audit row adds the pill `1 new ↑`, and the
      first visible row stays where it was.
- [x] Scrolling to the end of the audit table loads rows 201 to 400.
- [x] A filter on `kind` = `decision.created` finds rows outside the first
      200.
- [x] `#data/audit/audit/4680` opens with row 4680 highlighted and expanded.

### Links and options

- [x] An `approval` row's id opens its Match card, a `run` row's job opens
      Jobs, and a `decision.created` row opens the decision card.
- [x] An actor `Skills` links to the Skills agent; `operator` has no link.
- [x] An id whose target is gone renders grey, without a link.
- [x] Both view switches are off by default and survive a reload.
- [x] The review store shows its rows or a reason, never `no such column:
      rowid`.

### Tests

- Unit:
  - [x] the id-to-target table for every kind, with a gone target; negative
        control: a plain id renders as text without the mapping.
  - [x] the pill counter and the keep-position rule while scrolled.
  - [x] the server-side paging and filtering of `/api/data` (offset, filter
        over all rows).
- Integration:
  - [x] `/api/data` against a real audit store of more than 400 rows: pages 1
        and 2 differ, and a filter finds a row of page 3.
- E2E:
  - [x] Chromium at 1366 and 390 px: box fits, new-rows pill, load older,
        deep link, a link out to a Match card and back; screenshots.
