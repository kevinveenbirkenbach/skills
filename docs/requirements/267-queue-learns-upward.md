# 267 - Queue Learns Upward When Jobs Use Less

## User Story

As the operator, I want the queue to raise its parallelism again when the
jobs it runs use less than it booked, so that the host never idles while
jobs wait and the right number of parallel jobs settles by itself.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: operator order relayed by Main 2.0 on 2026-12-07 07:53.
   - Host: CPU 82.6 % idle, RAM 61 % used, PSI 0, no swap-out.
   - Queue: 1 job active, 20 waiting, all `drained for test-6394`.
   - Cause 1: the band reads RAM against `budget_percent.ram` 75, so 61 %
     real counts as about 82 %.
   - Cause 2: the learned test `slot_limit` fell to 3 while the config allows
     6, because learning only goes down.
   - Cause 3: a young job keeps its whole kind share reserved for
     `RAMP_SECONDS`.
   - Hotfix by operator row `queue-ram-budget-90`: `budget_percent.ram` from
     75 to 90.
2. **Measure per job**: every hold records what its own process tree used,
   peak RSS and CPU seconds, next to the system-wide sample. A kind's and a
   signature's share learn from these per-job figures, not from the
   host-wide delta, which other agents' load inflates.
3. **Learn both ways**: while the average used share of the running jobs
   stays below what was booked for them, slot limits, AIMD target and booked
   shares step up again, one step per settled run, up to the config caps;
   a run that exceeds its booking steps them down as today. Rejected:
   learning only downward.
4. **Early release**: a job whose tree RSS peak stood for three polls stops
   reserving its ramp share (the settle hotfix of 2026-12-07); a tree that
   hands work to docker, podman or ssh never settles early.
5. **Safety stays**: the memory stage, the disk floor and the live guard keep
   blocking grants whatever was learned; 29 GB of swap in use is the reason.
6. **Bounded backfill**: while the drain holds back for a big head (08:00:
   test-6401 needs 15 GB and held 9 jobs of 2 to 3 GB as `drained for
   test-6401`), a smaller job still starts when it leaves the head's RAM
   free, or when its learned runtime ends before the head can fit. Each
   backfill grant counts against the head's wait, and once the head has
   waited `DRAIN_AFTER_SECONDS` past its first fit no backfill passes it,
   so the head still gets its turn. Rejected: a drain that blocks every
   smaller job.
7. **One lane with 259**: built together with requirement 259 in its lane,
   so queue.py changes once; requirement 265 follows.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the operator order"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📈 A · Learning"]
        A1["📏 Per-job tree RSS and CPU in history rows"] --> A2["📈 Step slots, target and shares up when used < booked"]
        A2 --> A3["⏱️ Settle releases the ramp early"]
        A3 --> A4{"🧪 Unit green + negative controls?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🔬 B · Live proof"]
        B1["📊 Replay of the 07:53 queue state"] --> B2{"🧪 Parallel grants while host idles?"}
        B2 -- "🔴 no: fix" --> A1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Learning

- [x] A history row carries the job's own tree peak RSS and CPU seconds.
- [x] A kind whose last runs used half of their booked share books a lower
      share and gets one more slot per settled run, up to the config cap.
- [x] A run above its booking lowers slots and shares as today.
- [x] A settled young job reserves no ramp share; a tree with a docker
      member keeps it.

- [x] With a 15 GB head drained and 2 GB jobs waiting, a 2 GB job whose RAM
      leaves the head's need free starts; once the head's bounded wait is
      over, none starts ahead of it.

### Live

- [x] Replaying the 07:53 state (RAM 61 %, 20 test jobs of 1 to 15 GB
      need) grants at least 4 test jobs in parallel without passing the
      memory stage.

### Tests

- Unit:
  - [x] learning up and down in tests/test_queue.py and tests/test_history.py,
        each with a negative control on the old learning that only steps
        down.
  - [x] settles() and ramps() cases, negative control: the ramp share stays
        without the settle mark.
- Integration:
  - [ ] two real holds of a steady 50 MB child: the second starts within
        two polls after the first settles.
- E2E:
  n/a: no page changes; the queue view shows the new figures through the
  existing list.
