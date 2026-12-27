# 257 - Every Scripted Review Lens Through the Queue

## User Story

As the operator, I want every scripted lens of `review.py run` to wait in
the queue like the quality lens, so that a push review never adds
unscheduled CPU load.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator SECURITY message 2026-12-06 20:35 (msg
   d67bf51bab738e6f), R2 drafted by Main 2.0. `review.py run` holds only
   lenses marked heavy in the queue (`review.py:252`); principles
   (lizard, jscpd), waivers, performance and security run directly.
2. **All scripted lenses queued**: every lens that runs a program
   (principles, waivers, performance, security, quality) goes through
   `queue.py hold` under the `--task` register task; only reading the
   memory and the skeptics' briefs stay outside.
3. **Configurable**: which lenses are queued is a list in the review
   settings, defaulting to every scripted lens.
4. **Out of scope**: the skeptic subagents (requirement 256 gates their
   spawn).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Main 2.0's R2"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔍 A · Lenses"]
        A1["🏷️ Mark every scripted lens heavy"] --> A2["📥 queue.py hold per lens"]
        A2 --> A3{"🧪 Unit green, negative control red?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

- [x] `review.py run` builds a `queue.py hold` command for the principles,
      waivers, performance, security and quality lenses.
- [x] Without `--task` it refuses before any lens runs.
- [x] Lenses that run no program stay direct.

### Tests

- Unit:
  - [x] the job list holds every scripted lens queued; negative control:
        with the old heavy flags principles runs direct.
- Integration:
  - [x] a dry run of `review.py run` prints queued commands for every
        scripted lens.
- E2E:
  - n/a: no browser surface.
