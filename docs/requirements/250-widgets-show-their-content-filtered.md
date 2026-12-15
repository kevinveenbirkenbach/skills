# 250 - Widgets Show Their Content, Filtered

## User Story

As the operator, I want each dock widget to show only its content, under
the same filter as its page, and to show exactly what its page shows, so
that a glance at the dock is as reliable as opening the page.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator screenshots 2026-12-06 ~19:20. The queue widget
   (`homeQueue`) renders the whole Queue tab, including Agent feedback,
   Load band and the learned values; the Match widget keeps its own filter
   picks (`panel:tasks/match`) apart from the Match page, gets no shared
   filter and is not redrawn when the filter changes; the queue widget is
   not filtered at all.
2. **Only the row** (operator message): the queue widget shows the card
   row and nothing else; its settings stay in Controls › Queue.
3. **The page's filter applies** (operator message, scope by card
   4a3eb430a419ce1d): a widget shows its page's cards under the page's
   Show picks and the shared filter; the tile keeps no picks of its own,
   and a filter change redraws every widget at once.
4. **Every widget audited** (operator message): each widget is checked
   against its page for the same state; every difference found is fixed in
   this requirement or named as its own requirement.
5. **Out of scope**: moving the filter button (requirement 255), Agent
   Priority versus Hierarchy (requirement 251).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Analysis"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧩 A · Widgets"]
        A1["🃏 Queue widget: only the row"] --> A2["🔗 Tiles share the page's filter state"]
        A2 --> A3["🔄 A filter change redraws every widget"]
        A3 --> A4["🔍 Audit: each widget equals its page"]
        A4 --> A5{"🧪 E2E green?"}
        A5 -- "🔴 no: fix" --> A1
        A5 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Queue widget

- [x] The `Controls: queue` widget holds the card row only; no Agent
      feedback, Load band, Slots, Disk or Learned section.

### Filter

- [x] Show picks made on the Match page hide the same cards in the Match
      widget; no `panel:tasks/match` picks remain stored.
- [x] With the shared filter `agent:Skills` the queue widget and the Match
      widget show only Skills' jobs and cards.
- [x] A filter change redraws every visible widget within one frame.

### Audit

- [x] For every registered widget an E2E check compares the widget's
      item ids with its page's item ids under the same state and filter.

### Tests

- Unit:
  - [x] a tile resolves to its page's filter key; negative control: with
        the old tile key the page picks do not apply.
- Integration:
  - n/a: no API change.
- E2E:
  - [x] Chromium at 1366 px: every widget equals its page; queue widget
        shows only the row; a filter change updates the widgets;
        screenshots of the dock.
