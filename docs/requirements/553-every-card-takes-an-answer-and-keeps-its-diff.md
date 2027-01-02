# 553 - Every Card Takes an Answer and Keeps Its Diff

## User Story

As the operator, I want every card that asks me something to accept my answer and to show the
change it is about, so that I never have to refuse a card only because it does not work.

Evidence: on 2026-12-25, 20:45 UTC, a card could not be approved in the Match view and its diff
was gone (`ac76f8d1dcb55b62`). The card had to be refused.

## Decisions (operator-confirmed 2027-01-01, answer `3251829888344308`; do not re-litigate)

1. **Every card that asks can be answered**, in every view that shows it.
2. **The diff of a card is stored** and still readable after the hub starts anew.

## Norms

- **WCAG 2.2 level AA**, as for every card.

## Decisions of the agent (not confirmed)

1. **First the test, then the repair.** A test shows a card that fails in the reported way; without
   it nothing counts as repaired. The card of that evening itself was not at hand, see Cause.
2. **The stored diff belongs to the hash that is signed.** When the text on disk does not fit the
   hash, the card says so and takes no approval. It can still be refused.
3. **A card without its diff says why** and names the agent that has to send it again. It never
   shows an empty space.
4. **Secrets are hidden before storing**, by the same rule as in the preview of a card.
5. **A stored diff goes with its card** when the card leaves the history.

## Cause

Two faults of the hub, each shown by a test that is red without the repair:

- A review that ships no diff gets it from the runner. The hub threw that diff away while the
  card was out of the list, which it is during the undo time of a release. After the undo the
  digest was bound already, so no second diff was taken: the card said "Loading the diff …" for
  good, and the page refused the approval because it had drawn nothing.
- A card without its diff could not be refused in Match either. The page compared the missing
  diff with the digest for every answer, called the agent and left the card open.

The list had a fault of its own: it never drew a diff that came from the runner, and so it
could not approve such a card.

The card of that evening lies in no file of this repository. That it went this way is the
likely reading, since every sign of the report fits; it is not proven.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Cause"]
        P1["🧪 Test shows the broken card"] --> P2{"🔴 Red for the reported reason?"}
        P2 -- "✏️ no" --> P1
    end
    P2 -- "🟢 yes" --> A1
    subgraph A["🛠️ A · Repair"]
        A1["💾 Diff stored with its hash"] --> A2["📇 Card answers in every view"]
        A2 --> A3{"🧪 Tests green?"}
        A3 -- "🔴 no" --> A1
        A3 -- "🟢 yes" --> A4{"💬 Operator tries one card"}
        A4 -- "✏️ changes" --> A1
    end
    A4 -- "👍 fits" --> D1["🏁 Review, upload card"]
```

## Acceptance Criteria

### Answer

- [x] A test reproduces a card that fails in the reported way and is red before the repair
      (`test_a_commit_card_whose_diff_the_runner_drew_keeps_it_over_an_undo_and_is_approved_then`).
- [x] Approving that card works in the Match view and in the list (`TestCardDiff` in
      `tests/e2e/test_card_diff_e2e.py`, whose commit card comes back from an undo).
- [x] Every kind of card that asks has one test that approves it and one that refuses it
      (`tests/test_hub_card_answers.py`; a session card in `tests/test_hub_callers.py` and
      `tests/test_hub_rebind.py`). A decision has no Reject: it is refused by its other option
      or in words.

### Diff

- [x] The diff of a card is readable after the hub was started anew
      (`test_the_diff_of_each_card_is_read_and_approved_after_a_new_start_of_the_hub`,
      `test_a_command_that_merges_keeps_its_diff_over_an_undo_and_a_new_start_and_is_approved_then`).
- [x] A stored diff that does not fit the signed hash blocks the approval and names the reason,
      on the page and in the hub, and the card can be refused
      (`test_a_stored_diff_that_does_not_fit_the_signed_hash_blocks_every_way_to_approve_and_can_be_refused`;
      Retry after a failed run: `test_a_retry_without_the_diff_it_would_sign_approves_nothing`).
- [x] A card whose diff is missing says so and names the agent that has to send it again
      (`test_a_card_whose_stored_diff_is_gone_says_so_and_names_the_agent`,
      `test_a_card_whose_diff_the_runner_could_not_draw_names_the_agent`).
- [x] A diff with a made-up key shows and stores the key hidden
      (`test_a_made_up_key_is_hidden_on_the_card_and_in_the_store`). The clear lines lie apart,
      as 019 has it, until the card is decided.
- [x] A stored diff leaves with its card (`test_the_stored_diff_of_the_runner_leaves_with_its_card`).

### Tests

- [x] **Unit**: storing, reading and the comparison with the hash
      (`tests/test_hub_card_diff.py`).
- [x] **Integration**: a card, a new start of the hub, then the approval (`TestStoredDiff`).
- [x] **E2E**: approve and refuse by mouse and by keyboard, at 390 and 1920 pixels, in Match and
      in the list (`tests/e2e/test_card_diff_e2e.py`).
