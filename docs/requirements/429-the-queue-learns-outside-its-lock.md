# 429 - The Queue Learns Outside Its Lock

## User Story

Thirty jobs wait in line, and each of them reads the whole history of the
queue before it may ask whose turn it is. While one reads, nobody else may
ask, so the page shows no order and jobs lose their place because they could
not ask in time. After this change one job reads the history for all and
leaves a short lesson beside the queue, so asking takes a moment and nobody
is pushed back.

As the operator, I want the queue to decide within seconds however many jobs
wait, so that free memory and processor are used at once.

## Decisions (order of message `715e3e97ec2e9b71` through the coordinator, 2026-12-22; do not re-litigate)

1. **Learn before the lock**: a poll and `queue.py list` learn first and take
   the lock afterwards. Evidence: with 32 waiting jobs each held the lock for
   2.4 s after every finished job, 77 s a round while each asks every 20 s;
   `queue.py list` took 65 s.
2. **One lesson for all**: `queue-learned.json` beside the queue holds what
   the history taught, bound to the queue's code, the config and the history.
   The second copy of the history gets the same rows later and makes nobody
   learn again. A process that finds the lesson broken, foreign or locked
   learns by itself, and a pass that fails throws the lesson away, so wrong
   values in it cost one pass. Rejected: a service that learns, since the
   queue has to work without one; learning in the hub, for the same reason.
3. **The finished job teaches**: it has just added its run, leaves the queue,
   learns once and ends. A waiting job accepts a lesson up to a minute
   behind, so it stays at 65 MB instead of 170 MB; one dated in the future
   counts as old.
4. **Only what can be booked**: a command with fewer than five runs teaches
   no booking, so the lesson leaves it out: 1,947 commands instead of 18,258.
   `queue.py history` and `queue.py learned` still name every command, and
   write nothing.
5. **A late poll keeps its place**: silence comes from a busy host, never
   from the waiting job. Rejected: the new place at the end, which put a
   review behind jobs that came ten minutes later.
6. **Time counts from the lock**: a poll that waited for the lock reads the
   clock when it holds it, so it never looks older than it is.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["⏱️ Time one poll on a copy of the queue"] --> P2{"🔎 Lock time proven?"}
        P2 -- "🔁 no: measure again" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧠 A · Lesson"]
        A1["🏁 Finished job learns"] --> A2["📄 queue-learned.json"]
        A2 --> A3["🙋 Waiting jobs read it before the lock"]
        A3 --> A4{"🧪 Tests green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🚚 B · Live"]
        B1["🔍 Independent review"] --> B2["🖊️ Commit card, install card"]
        B2 --> B3{"⏱️ List under 5 s with 30 waiting?"}
        B3 -- "🔴 no: fix" --> A1
    end
    B3 -- "🟢 yes" --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### Lock

- [x] While a poll or a list learns, another process can take the queue's
      lock.
- [x] A poll that waited 90 s for the lock is stored with the time it got it.
- [x] On a copy of the live queue with 32 waiting jobs a poll holds the lock
      at most 0.5 s, also right after a job finished (measured 0.1 s to
      0.43 s; before: 2.4 s).

### Lesson

- [x] One process reads the history, every other one reads the lesson until
      the history changes; a change of its second copy counts as none.
- [x] A waiting poll takes a lesson behind the newest run until that lesson
      is a minute old, and never one dated in the future.
- [x] An empty, cut off or foreign lesson, a locked one and a folder that
      takes no file each lead to the same booking.
- [x] After a pass that met wrong values in the lesson the next one learns
      anew and decides.
- [x] A finished job leaves the lesson that counts its own run.
- [x] `queue.py history` and `queue.py learned` name a command that ran once
      and write no file.

### Place

- [x] A job that asks again after more than a minute keeps its place in line.

### Live

- [ ] After the install `queue.py list` answers within 5 s with 30 jobs
      waiting, and no waiting job shows `no poll for`.

### Tests

- Unit:
  - [x] `tests/kvb_org_queue/test_lesson.py`; negative control: the probe
        meets the lock a pass holds.
  - [x] `tests/kvb_org_queue/test_evaluate.py`: the kept place.
- Integration:
  - [x] `tests/kvb_org_queue/test_lesson.py`: a real hold leaves the lesson.
- E2E:
  - n/a: no page changes; the live criterion is timed on this host.
