# 258 - Queue Jobs Sized to the Free Headroom

## User Story

As the operator, I want a granted queue job to get the cores the band has
free, so that a job started on a busy host no longer pushes it to 100 %.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator SECURITY message 2026-12-06 20:35 (msg
   d67bf51bab738e6f), R3 drafted by Main 2.0. Every granted job gets a
   fixed share of 85 % of the cores (the gate pin), whatever already runs.
2. **Headroom, 85 % as ceiling, at least 2 cores** (card
   f6263b40b55d227f): at grant time the queue computes the free headroom
   as band upper (90 %) minus the current host load, in cores; the job
   gets that many, never more than the 85 % pin and never fewer than 2.
   The count reaches the job as its core pin and as `pytest -n` /
   `INFINITO_WORKER_CPU`. Rejected: keeping the fixed pin, headroom
   without a ceiling.
3. **Defaults, configurable at runtime** (operator, "Write it" 2026-12-06):
   the 85 % ceiling and the 2-core floor are defaults in the queue's load
   band settings (`limits.json`, editable in Controls › Queue), read at
   every grant.
4. **A job alone is sized too** (Main 2.0's R5, 2026-12-06 20:41): the
   queue grants a job with no other queue job active without the band
   check (`queue.py` band check only `if taken`), so that a job larger
   than the band can start at all; quality-high-6085 thus started at 23 %
   outside load with a 98 % footprint. That grant stays, but the job gets
   only the headroom cores like every other grant.
5. **Out of scope**: admission itself (requirement 256 and the shared
   budget in `cores.py`).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Main 2.0's R3 + decision card"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📐 A · Sizing"]
        A1["🧮 Headroom in cores at grant"] --> A2["📌 Pin and worker count from it"]
        A2 --> A3{"🧪 Unit green, negative control red?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

- [x] On 20 cores at 30 % load a granted job gets 12 cores (90 % − 30 % =
      60 %), at 0 % load 17 (the 85 % ceiling), at 85 % load 2 (the
      floor).
- [x] A job granted with no other queue job active, at 23 % outside load
      on 20 cores, gets 13 cores (90 % − 23 % = 67 %), not its learned
      98 % footprint.
- [x] With the ceiling set to 50 % and the floor to 4 cores in the
      settings, 0 % load gives 10 cores and 85 % load gives 4.
- [x] The job's environment carries the same count as `INFINITO_WORKER_CPU`
      and its core pin holds that many cores.

### Tests

- Unit:
  - [x] cores for 0, 30 and 85 % load; negative control: with the fixed
        pin 30 % load gives 17.
- Integration:
  - [x] a granted stub job sees the computed worker count.
- E2E:
  - n/a: no browser surface.
