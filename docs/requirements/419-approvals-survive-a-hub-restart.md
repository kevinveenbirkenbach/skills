# 419 - Approvals Survive a Hub Restart

## User Story

As the operator, I want a commit row I accepted to queue seconds after my
signature, also when one release signs it with many other cards, and I
want one re-approve to renew a lapsed approval and run its row again after
a hub restart, so that no commit row stays greyed as "Approval expired".

## Decisions (operator-confirmed 2026-12-21; do not re-litigate)

Context: on 2026-12-21 a hub reinstall left every pending approval of an
approved review expired (operator; Cosmos item 3, Security 2.0 item 6). The
hub state shows why: at 08:30 one Match release signed 63 items, commit
cards together with decisions, under one passkey signature. A signature
that covers anything but reviews and their rows gets the ask lifetime of
15 minutes (`client/signing.py` `lifetime()`), not the review lifetime of
two hours, and the approval payload's `expires` is fixed when the hub draws
the challenge (`kvb_orchestrator/approving.py` `challenge_for()`). The batch
then settled item by item for 15 minutes, operator rows last, so the three
handed commit rows reached the runner 2 s after the signature expired
(`refused: ... the signature has expired`), and their reviews read
`expired` at once. Any delay of that kind, a hub or runner restart above
all, does the same. The signed expiry itself is neither in memory nor
derived from the process start: it lives in the stored proof.

1. **One signature**: a Match release keeps signing every card it releases
   under one passkey signature (decision 7c86ea24). Rejected: signing
   commit cards apart (one more passkey touch on every mixed release); a
   longer lifetime for a mixed signature (the ask, decision and command
   executors cap a signature at their own lifetime, so their checks would
   loosen or refuse); a second expiry field in the approval payload (a
   signing protocol change across hub, client and page).
2. **Settle order**: a batch settles reviews first, then the rows their
   approval hands over, then every other item, then the other operator
   rows, so a handed commit row queues seconds after its signature.
3. **Re-approve and run**: the inbox's `Re-approve n and run` of a lapsed
   commit row, which sends the review and its row together, folds the row
   into the handover the re-approved review makes: the review gets a fresh
   proof, the row is added again and queued. Only the exact row folds: an
   operator entry whose signed command, directory or task differs, or that
   binds a payload or a label, stays and is refused as before.
4. **Strictness**: no signature is extended, renewed or reissued by the
   hub; every renewal is a new passkey signature, and `approval.py verify`
   still refuses a staged tree or parent other than the signed one.

5. **One card per row** (operator order 2026-12-24, message
   2698038bf57985a5): a waiting commit card or choice that hands an open row
   over again takes the row's own card out of the deck until it is decided,
   only for the agent that added the row and never while the row waits or
   runs. A release that still approves one row twice is refused as a whole
   and names the row. Why: at 05:39 five approved rows ran out of time in a
   full runner and stayed in the deck; their agent asked again, the operator
   accepted both, and the hub refused all 19 decisions without saying which.
   Rejected: folding the row into the new card at the release (the deck binds
   the row to the content it showed, the fold would drop that binding).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Hub"]
        A1["🔢 settle_rank(): reviews, handed rows, rest"] --> A2["🔁 rehanded(): fold the re-approved row"]
        A2 --> A3{"🧪 Unit + integration green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Lifetime

- [ ] After a hub restart, a commit row accepted together with other cards
  either runs or reads lapsed with `Re-approve n and run`, never only
  "Approval expired".

### Settle order

- [x] A batch of a decision, an unbound operator row, a review and its
  handed row settles the review, then its row, then the decision, then the
  unbound row.

### Re-approve

- [x] `Re-approve n and run` of a row whose job was refused as expired is
  accepted, renews the review's proof beyond the ask lifetime and queues
  the row again; its card reads handed.
- [x] An operator entry whose signed item differs from the handover, or
  that binds a payload or carries a label, does not fold into it.

### One card per row

- [x] While a card of the same agent that hands an open row over again
  waits, the deck and its count leave the row's own card out; after a reject
  it is back.
- [x] A request of another agent, a dropped or snoozed card, a choice that
  ran out and a row that waits or runs change nothing in the deck.
- [x] A release of two cards that start one row answers 400 and names the
  row.

### Tests

- Unit: `tests/test_hub_handover.py` settle order with its negative control
  (operator rows last), and the fold predicate (exact row only).
- Integration: `tests/test_hub_handover.py` Re-approve and run of a lapsed
  row against a live hub, with its negative control (without the fold the
  hub refuses the batch with 400).
- E2E: open; a hub restart between accept and run on the installed hub
  with a mixed release, then `Re-approve n and run`, and the row runs.
