# 177 - Hidden Deck: Hourglass Keeps Turning

## User Story

As the operator, I want the Match deck to show the turning refresh hourglass
also when my filter hides every waiting card, so that I see it still loads
and waits for new cards I have not hidden.

## Decisions (operator-confirmed 2026-12-02; do not re-litigate)

1. **Hourglass with an eye badge**: the empty deck's refresh hourglass, same
   place, size and behaviour (flips after every fetch, click fetches,
   right-click sets the interval), with an eye-slash badge and the hidden
   count docked on its lower-right edge. Rejected: the count only in the
   button (hidden state too quiet), a separate hidden chip row (two focal
   points).
2. **Short text**: heading "Waiting for new cards", one line "Your filter
   hides N cards."; the full explanation moves into the tooltips of the
   badge and of "Show all N". Rejected: keeping the long paragraph.
3. **Order**: implemented right after 176, before 173 and 174.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⏳ A · Hourglass with badge"]
        A1["🧩 glass, badge, short text, Show all N"] --> A2{"🧪 E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Deck

- [x] With every waiting card hidden, `#main .match-all-hidden` holds the
      large refresh hourglass button with running animations.
- [x] Its eye-slash badge overlaps the hourglass and is labelled "N cards
      hidden by your filter".
- [x] The heading reads "Waiting for new cards" and the button "Show all N";
      a click shows every card again.

### Tests

- Unit:
  - n/a: layout only; the hidden count words keep their test in
    `tests/test_hub_match_show_filter.py`.
- Integration:
  - n/a: no route changes.
- E2E:
  - [x] `tests/e2e/test_match_show_filter_e2e.py` asserts glass, running
        animations, docked badge, heading and button.
  - [x] `tests/e2e/test_funnel_menu_e2e.py` asserts heading and button.
