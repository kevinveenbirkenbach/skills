# 288 - No Reservation for a Line-Blocked Head

## User Story

As the operator, I want a queue head that waits behind its own worktree,
stack or slot line to leave the capacity free, so that other jobs backfill
while it cannot start anyway.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Skip the reservation** in `evaluate` (queue.py:1922-1923) whenever the
   head's lead reason is `waits in line behind <id>`, whether the line owner
   runs or not. Today only an idle line owner skips it (`idle_line`), so
   test-6991 held the last slot on 2026-12-07 while its own line ran.
   Rejected: reserving with a timeout (still idles the slot). A head counts
   as in line only behind a job that started before it, never behind a
   light run that passed it (operator pick 2026-12-09).
2. **Next head**: the reservation passes to the first entry that could
   start, by the existing order.
3. **Main holds** (`holds`, checked by `held_for`) stay as the code has
   them: a waiting Main entry, also one in line behind a running job, is
   reserved against (operator pick 2026-12-09).
4. **Absolute and flexible priority** (requirement 285) follow the same
   rule: a line-blocked priority job reserves nothing until its line frees.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Evaluate"]
        A1["🚧 Skip reserve for line-blocked head"] --> A2["➡️ Pass reserve to next startable"]
        A2 --> A3{"🧪 Unit green, 285 tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Evaluate

- [x] Head A waits in line behind running B; job C (other worktree) that
      fits the band is granted; `queue.py list` shows no reservation by A
      (`tests/test_queue_lines.py`).
- [x] When B ends, A reserves again as head and starts before later jobs.
- [x] A flexible priority job in the same state reserves nothing.

### Tests

- Unit: `tests/test_queue.py` evaluate cases above; negative control: the
  first case fails on HEAD.
- Integration: n/a: evaluate is pure over the state; the unit cases cover it.
- E2E: n/a: no UI change.
