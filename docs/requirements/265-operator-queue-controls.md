# 265 - Operator Queue Controls: Jump, Start Now, Barrier

## User Story

As the operator, I want to put a queued job first, start it at once, or
stop every other job from overtaking it, for one job or for several at
once, so that no job starves behind a stream of priority grants and my own
order always wins.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: operator order relayed by Main 2.0 on 2026-12-07 07:12, picks
   07:2x. Normal-ranked jobs starve behind a stream of IAM-line priority
   grants: Avatar test-6266 has waited since 23:47. Today the only operator
   levers are Start now (`queue.py override`), which still waits for the
   RAM and CPU band, and drag (`queue.py move`).
2. **Three actions per waiting job**: Jump to position 1, Start now and
   Barrier, each one an icon button with the hub tooltip (requirement 264),
   no text label. Rejected: one combined Start now.
3. **Jump to position 1**: the job moves ahead of every waiting entry and
   still waits for the band, the limits and its line. The pin ends when it
   starts.
4. **Start now**: the job moves to position 1 and starts at the next poll.
   It skips the band target, the slot limit, reservations, rank and the
   wait in its workdir line. It never skips the hard guards: memory stage
   stop, disk floor, live guard. Rejected: starting with no guards at all,
   because 29 GB of swap are in use.
5. **Barrier**: a pin on one waiting job. No entry ranked behind it starts
   first: not by backfill, rank, hotfix, agent priority or aging. Only the
   operator's own Start now or Jump passes it. The barrier ends when its job
   starts or the operator lifts it. Rejected: a divider line in the list, a
   time freeze.
6. **Several at once**: every waiting row gets a checkbox. Jump, Start now
   and Barrier act on all selected jobs under one passkey assertion, and the
   selected jobs keep their order relative to each other. Rejected: dragging
   a selected block.
7. **Aging**: a job that has waited longer than `aging_hours` (default 2)
   ranks ahead of the jobs that the register's priority pins or rank put
   before it. Hotfixes and barriers keep their place. Rejected: changing the
   order only through the operator.
8. **CLI parity**: `queue.py jump ID...`, `queue.py barrier ID... [--lift]`
   and `queue.py override ID...` take several ids. The hub signs them like
   the existing Start now and move.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the brainstorm picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⚙️ A · Queue rules"]
        A1["⤒ jump, ▶ start now, 🚧 barrier in queue.py"] --> A2["⏳ aging_hours in the ranking"]
        A2 --> A3{"🧪 Unit green + negative controls?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🖱️ B · Hub"]
        B1["☑️ Checkboxes + three icon buttons with tooltips"] --> B2["🔏 One passkey for the batch"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Queue rules

- [x] `queue.py jump j7` puts j7 at position 1 of `queue.py list`; it still
      shows a band or limit reason until it fits.
- [x] `queue.py override j7` starts j7 at the next poll while the band
      target is exceeded, and stays held while the memory stage is stop
      (`override held by memory stage`).
- [x] With a barrier on j5, an entry ranked behind j5 never starts before
      j5: not by backfill, rank, hotfix, agent priority or aging.
- [x] The barrier ends when j5 starts or on `queue.py barrier j5 --lift`.
- [x] A job waiting longer than `aging_hours` ranks ahead of the
      priority-pinned jobs queued after it, and behind hotfixes and
      barriers.
- [x] Every verb takes several ids and keeps their relative order.

### Hub

- [x] Every waiting row has a checkbox and three icon buttons (Jump,
      Start now, Barrier), each with the hub tooltip and an `aria-label`,
      no text label.
- [x] A batch of selected jobs is signed under one passkey assertion.
- [x] A row with a barrier shows the barrier icon, and the rows behind it
      show `held by barrier <id>`.

### Tests

- Unit:
  - [x] jump, override, barrier and aging cases in tests/test_queue.py, each
        with a negative control that fails on the old ranking (the starving
        stream that overtakes a normal job).
  - [x] signing.queue_argv accepts the new verbs with several ids and
        refuses unknown ones.
- Integration:
  - [x] two real holds: a barrier keeps the second hold waiting until the
        first starts.
- E2E:
  - [x] Chromium at 1366 and 390 px: select two rows, click Start now, one
        passkey prompt, both rows leave the waiting list; screenshots.
