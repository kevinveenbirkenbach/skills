# 383 - One Confirmation per Action

## User Story

As the operator, I want every action to need exactly one confirmation, on
its Match card, so that I never confirm the same commit, install or push a
second time as a CLI row and the CLI stays the backup for runs that need
typed input.

## Decisions (operator-confirmed 2026-12-15; do not re-litigate)

1. **Bound action on decision options** (pick 750ac6e1): an option of
   `decision_request` may carry a `row` (the `handover.row_spec()` of a
   review). Picking that option signs the choice and the row under one
   passkey signature, the way `handover_item()` does for commit cards; the
   hub adds and queues the row. Rejected: a separate operator row after
   the decision (two confirmations, the problem itself); free-text
   commands in the answer (unsigned, unpinnable).
2. **Progress on the approved card** (picks 5dee1657 and b05f86f3): a
   handed-over row never shows as its own Command card. The approved card
   stays in place, greyed, with a live stamp (APPROVED, RUNNING, DONE);
   DONE fades out after about 3 s; a failed run turns it red with the last
   output lines and Retry. Rejected: a progress strip (a second place to
   look); DONE staying until clicked away (more clicks, fuller deck); only
   rewording the extra card (still two cards for one action).
3. **Separate commit rows are refused** (pick 09be3eb0): `operator.py add`
   of a row whose command runs `approval.py commit` is refused unless the
   hub adds it as the handover of an approved review. Rejected: a warning
   only (agents keep doing it); deduplicating after the fact (the operator
   has already seen two cards).
4. **CLI is the backup**: a CLI row appears only when a run waits for
   typed input (`needs_you`, `cli`), with the stamp "NEEDS YOU IN CLI".
   The reason text "CLI ONLY: commits the approved bundle" goes.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔗 A · Bound decision actions"]
        A1["🧩 row on decision options, one signature"] --> A2{"🧪 Unit + integration green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🃏 B · Progress on the approved card"]
        B1["🎨 stamps on the card, no row card"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🛡️ C · Enforcement"]
        C1["🚫 refuse separate commit rows"] --> C2{"🧪 Negative controls green?"}
        C2 -- "🔴 no: fix" --> C1
    end
    C2 -- "🟢 yes" --> D1["🏁 Review, commit card, install from local"]
```

## Acceptance Criteria

### Bound decision actions

- [x] `decision_request` accepts an optional `row` per option, validated by
      `handover.row_spec()`; any other shape is refused with a ToolError.
      (`tests/test_hub_one_confirmation.py`)
- [x] The card shows each bound option's command and directory before the
      pick.
      (`tests/e2e/test_multi_decision_card_e2e.py`)
- [x] Picking a bound option produces one passkey signature that covers
      the choice and the row command's sha256; the hub then adds the row
      through `operator.py add` and queues it, with no further operator
      step.
      (`tests/test_hub_one_confirmation.py`,
      `test_one_pick_signs_choice_and_row_and_the_hub_adds_and_queues_the_row`)
- [x] Picking an option without a `row` behaves as today.
      (`tests/test_hub_one_confirmation.py`)
- [x] A bound row whose decision has expired is never added.
      (`tests/test_hub_one_confirmation.py`)

### Progress on the approved card

- [x] A row handed over from an approved review or decision never renders
      as its own card in the Match deck.
      (`tests/test_hub_one_confirmation.py` and
      `tests/e2e/test_match_one_confirmation_e2e.py`)
- [x] The approved card stays, greyed, with the stamp APPROVED, then
      RUNNING with elapsed time, then DONE with the result (commit sha,
      exit code); DONE fades out of the deck after about 3 s.
      (`tests/e2e/test_match_one_confirmation_e2e.py`)
- [x] A failed run turns the card red with the last output lines and a
      Retry button; Retry asks for the passkey again (a new run is a new
      action) and never replays the first signature, which
      `approval.py commit --replay` refuses.
      (`tests/e2e/test_match_one_confirmation_e2e.py` and
      `tests/test_hub_one_confirmation.py`)
- [x] A run waiting for typed input shows "NEEDS YOU IN CLI" on the card.
      (`tests/test_hub_match_cli_only.py` for a row the runner hands to the
      terminal; since 277 a run whose question the hub can answer reads NEEDS
      YOU, `tests/test_needs_you_prompts.py`)
- [x] No row reason contains "CLI ONLY" (`grep -rn 'CLI ONLY'` over
      `orchestrator/` and the row scripts returns nothing).
      (that grep, run on 2026-12-28, returns nothing)

### Enforcement

- [x] `operator.py add` of a command running `approval.py commit` without
      the hub's handover marker exits non-zero with a message naming the
      review flow.
      (`tests/test_operator_handover.py`)
- [x] The hub's own handover (`approving.hand_over`) still adds the row.
      (`tests/test_hub_handover.py`)

### Tests

- **Unit**: `row_spec` validation on decision options; signature covers
  choice and row digest; refusal of an agent-added commit row; acceptance
  of the hub handover; negative control for each (fails without the
  change).
- **Integration**: decision with a bound row end to end against a test hub:
  pick, signature, `operator.py add`, queued job; expired decision adds
  nothing.
- **E2E**: Match deck after approving a commit card shows one card whose
  stamp walks APPROVED, RUNNING, DONE and leaves; a forced failure shows
  red, output and Retry; no Command card for the handed row appears.
