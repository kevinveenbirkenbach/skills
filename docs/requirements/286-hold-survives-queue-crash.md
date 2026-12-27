# 286 - A Queue Hold Survives an Evaluation Crash

## User Story

As the operator, I want a waiting `queue.py hold` to keep its queue entry and
retry when the queue evaluation itself raises, so that one defect in the
grant logic never again wipes every waiting job of every agent.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Fail closed, keep the entry**: an exception inside the evaluation of a
   waiting hold (`wait`, queue.py:2925-2944, around `decide` at :2941)
   grants nothing, keeps the entry, logs the traceback once per distinct
   error to the queue log and retries at the next poll. Rejected: exiting
   the hold (today: `finally: leave` at :3372 removes the entry, the 2026-12-07
   18:28 outage dropped 14 jobs); granting on error (fail open would start
   jobs past the band).
2. **Loud**: the entry's reason shows `queue evaluation failed: <error>`, and
   the first failure posts one radio security message to the chair. Repeats
   of the same error stay silent.
3. **Running jobs**: when `supervise` (:3029) or `record` raises after the
   start, the hold keeps the entry until the child (own session, :3344) has
   ended, instead of leaving an unaccounted child behind.
4. **Scope**: only exceptions of the evaluation and supervision paths;
   `Stale` keeps its hand-over (:3319-3321, :4349-4366). A corrupt queue
   state file stays a hard error.
5. **Malformed entry** (operator pick 2026-12-09, "Quarantine the entry"):
   a broken entry in queue.json (hand edit, missing pid key, wrong type) is
   marked and left out of the evaluation; every other hold goes on. Its
   booked room stays reserved while its pid lives, or for one hour when no
   pid is readable, so nothing is over-committed. One post names the
   entry; `queue.py list` shows it marked and never fails on it.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Hold"]
        A1["🛡️ Catch evaluation errors in wait"] --> A2["⏳ Keep entry, reason, retry"]
        A2 --> A3["👀 Supervise keeps entry until child ends"]
        A3 --> A4{"🧪 Unit + crash injection green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Waiting holds

- [x] With `decide` patched to raise `TypeError`, two waiting holds both still
      list in `queue.py list` after three polls (`tests/test_queue_failsafe.py`).
- [x] Their reason reads `queue evaluation failed: TypeError ...`.
- [x] With the patch removed, the first of them is granted at the next poll
      without a requeue.
- [x] No grant happens while the evaluation raises.
- [x] The radio log holds exactly one security post for the repeated error.

### Running jobs

- [x] With `record` patched to raise, the entry stays `active` until the
      child exits, then leaves.

### Tests

- Unit: crash injection into `decide`, `ramps`, `forced`, `record` in
  `tests/test_queue.py`; negative control: the same tests fail on HEAD.
- Integration: two real `queue.py hold` processes on a temp council dir with
  an injected evaluation error, entries survive, granted after the fix.
- E2E: n/a: no browser surface; the hub queue tab only shows the reason.
