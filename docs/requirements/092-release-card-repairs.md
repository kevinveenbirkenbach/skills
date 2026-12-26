# 092 - Release Card Repairs

## User Story

As the operator, I want the release card to name and drop the rows that can
no longer be released, to let me change a decision right in its row and to
send a card back behind the release card, so that one expired card never
blocks the whole release.

## Decisions (operator-confirmed 2026-11-27; do not re-litigate)

1. **Hotfix** (operator): lands before 085 to 091. Cause found 2026-11-27: an
   Ask accepted while pending expired before the release; the hub refused the
   whole batch with `409 {"id": "b63ce250…", "status": "expired"}` and the
   toast showed that raw JSON.
2. **Check first, name the row** (operator): before signing, every row is
   checked. A row that cannot be released (an accepted card that expired, a
   card blocked now, a row the hub refused last time) turns red with a plain
   reason, for example "expired 20:41: can no longer be granted; reject or
   drop it". Release stays greyed with the reasons as its tooltip. When the
   hub still refuses, the toast names the card's title and the reason, never
   raw JSON, and marks that row. Rejected: releasing the rest silently.
3. **Cancel drops the unreleasable** (operator): a red Cancel button on the
   left of the release card's action row removes every unreleasable row from
   the release and its card from the deck in this browser; the remaining
   rows release normally. Greyed while no row is unreleasable. Rejected:
   dropping every reject too; clearing every decision.
4. **Verdict pill opens a menu** (operator): a click on a row's verdict pill
   opens a menu with each option of a decision card, Accept, Reject (opens
   the feedback box) and Back to the stack; an impossible entry is greyed
   with its reason, for example Accept on an expired card. Rejected: only
   the row buttons of today.
5. **Back to the stack goes last** (operator): Back to the stack puts the
   card behind the release card, as the last card of the deck, instead of
   opening it at once.
6. **Reached means shown** (operator, 2026-12-03): new cards queue before
   the release card until it is reached; once it is the card the operator
   sees in front, no new card appears before it, also while cards the Show
   filter hides still precede it in the deck order. Skipping the release
   card to the back lets new cards queue before it again. Cause: 040's rule
   read "reached" from the deck order, where hidden undecided cards ahead of
   the release card made a visible release card count as not reached.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🚑 A · Hotfix"]
        A1["🔍 Row check and named refusal"] --> A2["🗑️ Cancel drops the unreleasable"]
        A2 --> A3["📋 Verdict menu"]
        A3 --> A4["🔚 Back to the stack goes last"]
        A4 --> A5{"🧪 Unit and E2E green?"}
        A5 -- "🔴 no: fix" --> A1
        A5 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Check and refusal

- [x] A release card holding an accepted, now expired Ask shows that row red
      with its expiry time and greys Release with the reason as tooltip.
- [x] A 409 from `/api/inbox/approve` shows a toast naming the card's title
      and status, and the row turns red.

### Cancel

- [x] Cancel is enabled only while a row is unreleasable; a click removes
      those rows and their cards, and Release is enabled for the rest.

### Verdict menu

- [x] A click on a verdict pill opens the menu; picking another option of a
      decision changes the row's label; Accept on an expired card is greyed
      with its reason.

### Back to the stack

- [x] After Back to the stack the release card stays in front, and the
      card is the last id of the deck order, after the release card.

### New cards and a reached release card

- [x] A card arriving while the release card is shown in front queues
      behind it, also with a hidden card before it in the deck order
      (`test_a_visible_release_card_keeps_new_cards_behind_it_even_after_a_hidden_card`).
- [x] Before the release card is reached, and again after it was skipped,
      new cards queue before it (`test_until_the_release_card_is_reached_new_cards_queue_before_it`,
      `test_a_skipped_release_card_takes_new_cards_before_it_again`).

### Tests

- Unit:
  - [x] Row check reasons and the order after Back to the stack (node).
- Integration:
  - n/a: no server change; the hub's 409 stays the backstop.
- E2E:
  - [x] `tests/e2e/test_match_release_repairs_e2e.py`: expired accepted Ask
        row red, Release greyed, Cancel drops it, verdict menu, Back to the
        stack order.
