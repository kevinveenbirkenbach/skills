# 284 - The Hub Admits Rootless Docker Jobs Into the Queue

## User Story

As the operator, I want every Docker job of the rootless runner (282) to wait
for a slot in the same queue as gates, tests and deploys, without giving the
runner user write access to my council, so that Docker jobs never push the
machine past the CPU and RAM band next to a running gate.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **The hub holds the slot**: the rootless runner (user `kvb-runner`) asks
   the hub for admission over its existing hub connection; the hub runs the
   `queue.py hold` in the operator's council for the job and tells the runner
   when the slot is granted and when it must end. Rejected: a group-writable
   council for `kvb-runner` (widens write access to the queue state), Docker
   jobs outside the queue (no capacity admission).
2. **Same queue, same rules**: the held entry carries the job's task, kind,
   resource needs and workdir like any other hold; priority, barriers, jump
   and start-now (265) apply unchanged.
3. **Fail closed**: without a grant the runner starts no container; a lost
   hub connection or an expired hold ends the job and reports it failed.
4. **Order**: queue line, after 283.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the choice pick"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🚦 A · Admission"]
        A1["📨 Runner asks the hub for a slot"] --> A2["🧾 Hub holds queue.py in the operator's council"]
        A2 --> A3["🟢 Grant and end signal back to the runner"]
        A3 --> A4{"🧪 Unit + integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🛑 B · Fail closed"]
        B1["⛔ No grant, lost hub, expired hold: no container"] --> B2{"🧪 Tests green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback (queue tab screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Admission

- [x] A Docker job shows in `queue.py list` with its task, kind `docker` and
      need, held by the hub, before its first container starts.
- [ ] `kvb-runner` has no write access to the council directory (`make
      runner-check` reports it).
- [x] Priority, barrier, jump and start-now of 265 order Docker jobs like any
      other job.

### Fail closed

- [x] A job without a grant, after a lost hub connection or past its hold's
      end starts no container or is stopped, and reports failed with the
      reason.

### Tests

- Unit:
  - [x] admission request and grant parsing; negative control: a runner
        without a grant refuses to start.
- Integration:
  - [x] fake hub + fake queue: two Docker jobs and one gate queue in the
        expected order; the runner waits for its grant.
- E2E:
  - [x] Chromium: the queue tab shows a held Docker job with its task and
        kind.
