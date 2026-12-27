# 142 - One Funnel Menu

## User Story

As the operator, I want one filter menu in the top bar and in every widget
head that holds the filters, legends and columns, so that widgets show only
what matters and keep their space for content.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **One funnel menu**: a funnel button in the top bar (for the current
   page) and in every widget head opens one menu with up to three sections:
   Show (filters, including sources, labels and kinds), Legend (series on
   or off) and Columns (table columns). A section shows only where it
   applies. Rejected: keeping the Match chip row next to it.
2. **Match chips move**: the Match chip row leaves the page body; its
   filters live in the funnel's Show section on the page and on the Home
   tile alike.
3. **Count on the button**: the funnel shows how many filters are active;
   "Show all" resets them.
4. **Per widget**: each widget stores its own sections in the server-synced
   view store; Accounts columns can be hidden per widget.
5. **Warn on hidden waits**: when the filter hides cards that wait on the
   operator, the funnel button turns amber with their count, and an empty
   deck says "N cards hidden by your filter" with a Show all button.
   Added 2026-11-30 after the filter hid commit and command cards twice
   unnoticed. Rejected: resetting a hidden kind after one hour.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔽 A · Funnel"]
        A1["🧩 One funnel component: Show, Legend, Columns"] --> A2["🔁 Match, charts, Accounts, boards moved onto it"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Menu

- [ ] ~~The top bar and every widget head with filterable content show a
      funnel button with the active filter count.~~ superseded by 298
      (operator pick 2026-12-09)
- [x] The Match page has no chip row in its body; its Source, Kind and
      State filters sit in the funnel's Show section, on the page and on
      the Home tile.
- [x] Chart widgets list their series in the Legend section; toggling one
      hides it in that widget only.
- [x] The Accounts widget lists its columns in the Columns section; a
      hidden column stays hidden after a reload.

### Hidden waits

- [x] With Commit hidden and one commit card waiting, the funnel button is
      amber and shows 1.
- [ ] ~~With every waiting card hidden, the deck says "1 card hidden by your
      filter" and its Show all button brings the card back.~~ superseded by
      298 (operator pick 2026-12-09)

### One spot

- [ ] ~~Every widget uses the same funnel component; the old per-widget
      legend and view toggles are gone.~~ superseded by 298 (operator pick
      2026-12-09)

### Tests

- Unit:
  - [x] Funnel sections per widget, count, Show all, storage per widget,
        negative control with a section missing.
- Integration:
  - [x] View store keeps per-widget funnel state across a reload.
- E2E:
  - [x] Match filter, a chart legend and Accounts columns through the funnel
        at 1920, 1366 and 390 without overflow.
