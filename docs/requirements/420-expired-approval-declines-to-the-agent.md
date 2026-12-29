# 420 - Expired Approval Declines to the Agent

## User Story

As the operator, I want a commit row whose approval expired to keep its
place in the Match deck until I decline it, and Decline to send my feedback
to its agent at once, so that a lapsed card never vanishes unseen and the
agent learns what to do without a radio message of mine.

## Decisions (operator-confirmed 2026-12-22; do not re-litigate)

1. **Stays in place** (operator, pick e10abe71): a card stamped
   `APPROVAL EXPIRED` (172 decision 3) keeps its position in the deck; the
   hub neither reorders it nor removes it on its own. Rejected: handing it
   back on expiry so it leaves the deck (option A, the operator wants to see
   it); a re-approve-first main button (option B, not picked); running
   handed commit rows ahead of the queue (option C, jumps the shared queue).
2. **Decline gives feedback** (operator): Decline, ←, A or a left swipe on
   such a card opens the usual feedback box; on release the hub sends the
   row's agent one radio call `declined: <slug> (review <id>, tree <tree>),
   approval expired <time>; feedback: <text>` and drops the row from
   `operator.py list`. An empty feedback box still sends the call, with
   `feedback: -`. This differs from 096, whose silent reject covers expired
   asks and decisions only.
3. **Re-approve stays**: Accept on the card re-approves the review as 172
   decision 3 allows; nothing about that path changes.
4. **Out of scope**: closing cards whose tree already landed on its branch
   (Cosmos's option C of the brainstorm) is its own requirement.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Hub"]
        A1["📌 Deck keeps approval_expired cards in place"] --> A2["💬 Decline opens the feedback box"]
        A2 --> A3["📡 Release sends declined: call, drops the row"]
        A3 --> A4{"🧪 Unit + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback, screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit card, hand-over"]
```

## Acceptance Criteria

### Deck

- [x] A card whose state is `approval_expired` keeps its index in the deck
      across three hub polls (E2E probe reads the card order before and
      after).
      (`tests/e2e/test_match_expired_decline_e2e.py`, over three polls and
      7 seconds beside a row that waits for the runner).
- [x] No hub code path removes an `approval_expired` card without an
      operator decline or re-approve (unit test over `handover.py`).
      (`tests/test_hub_expired_decline.py`,
      `test_nothing_but_the_operator_takes_the_card_away`).

### Decline

- [x] Decline on an `approval_expired` card opens the feedback box (E2E).
      (`tests/e2e/test_match_expired_decline_e2e.py` at 1366 and 660).
- [x] After the release the row's agent receives exactly one radio call
      starting `declined: <slug>` with the feedback text, or `feedback: -`
      when empty (unit test on the release handler).
      (`tests/test_hub_expired_decline.py`, with the negative control).
- [x] `operator.py list` no longer shows the declined row (unit test).
      (`tests/test_hub_expired_decline.py`; a queued job of it ends refused,
      a running one keeps the row).
- [x] Decline on an expired ask or decision still follows 096: no box, no
      call (existing 096 tests stay green).
      (`tests/test_hub_match_silent_drop.py`,
      `tests/e2e/test_match_expired_e2e.py`).

### Tests

- Unit: release handler sends the `declined:` call and drops the row; no
  automatic removal of `approval_expired` rows; negative control: the call
  test fails with the change reverted.
- Integration: n/a: hub, runner and radio meet only inside the E2E kit.
- E2E: Chromium at 1366 and 660: card keeps its place, Decline opens the
  box, the release card lists it as "Decline (expired)".
