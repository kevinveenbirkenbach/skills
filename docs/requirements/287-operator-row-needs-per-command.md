# 287 - Learn Operator Row Needs per Command

## User Story

As the operator, I want each hub row to book the CPU and RAM its own command
needs, so that a light commit or card row no longer waits behind a 140-178 %
footprint learned from heavy deploy rows.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Real signature**: the hub runner's hold (`held()`,
   orchestrator/client/runner.py:1088, argv :1123) passes the row command's
   `history.signature` as an alias, so learning keys on the command, not on
   `runner-row <job id>`, which is unique per row and never reaches
   `MIN_RUNS` (history.py:501). Rejected: an `operator` subkind list in
   `SUBKINDS` (history.py:65) by hand (needs upkeep per new command).
   Amended (operator pick 2026-12-09): the queue derives the command alias
   itself; the runner passes nothing.
2. **Light card rows**: `approval.py request|commit|verify` count as light in
   `queue_kind_of` (operator.py:625) and run as `test-nostack`. Rejected:
   lowering the `operator` kind seed (still wrong for deploys). The hub row
   check stays the cgroup check as built. Residual (operator pick
   2026-12-09): it proves only that the hold runs inside the hub runner's
   systemd unit, not that the operator approved the command, nor its PATH,
   environment or options; every process inside that unit passes it.
3. **Cold start**: a signature with fewer than `MIN_RUNS` runs falls back to
   the layered kind share. Today an `operator` row with no learned layer
   books 100 % RAM and 100 % CPU (`queue.py list --json`: `learning.source`
   null) and can never start beside any other job; the fallback becomes the
   `operator` kind's learned share, and with none, the light seed.
4. **Live evidence (2026-12-07)**: passledger, cosmos, pkgmgr-200,
   q-ci-logs and q-scancode rows waited with "would reach 139-145 % RAM,
   165-178 % CPU" while three test jobs ran.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Signatures"]
        A1["🔑 Runner hold carries command signature"] --> A2["🪶 approval.py rows light"]
        A2 --> A3{"🧪 Unit + runner tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Learning

- [x] `history.footprint` for a runner row whose command has 5 recorded runs
      returns that command's share, not the `operator` kind share
      (`tests/test_queue_history.py`).
- [x] Two rows with the same command but different job ids share one learned
      signature.
- [x] A command with fewer than 5 runs books the layered kind share.

### Kinds

- [x] `queue_kind_of` returns `test-nostack` for an `approval.py request` row
      (`tests/test_operator_kind.py`).
- [x] A `make orchestrator-install` row still returns `operator`.

### Tests

- Unit: `tests/test_queue_history.py` signature alias cases;
  `tests/test_operator.py` kind cases; negative control on HEAD.
- Integration: real `queue.py hold` runs of a row inside and outside the
  runner unit derive the alias in the queue (`tests/test_queue_history.py`,
  `TestRowHolds`).
- E2E: n/a: the queue tab shows the reason text only.
