# 256 - Light Runs and Subagents Gated by the Load Band

## User Story

As the operator, I want every agent's own test, lint and search runs and
every subagent spawn to respect the machine's load band, so that the host
stays at 80 to 90 % CPU instead of 100 % with the desktop stalling.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator SECURITY message 2026-12-06 20:35 (msg
   d67bf51bab738e6f), requirements R1 to R4 drafted by Main 2.0. With one
   active queue job the host ran at load 103 on 20 threads: the load came
   from runs outside the queue, which `watch.py admit` checks only when an
   agent calls it.
2. **A hook denies over 90 %, with retry** (card df427434318890f1): a
   PreToolUse hook classifies every Bash command with `watch.py`'s
   `light()` and every Agent spawn; while host CPU over the load window is
   at or above the band's upper edge (90 %), it denies with the measured
   CPU and "retry once below 90 %". Rejected: wrapping in nice 19 without
   denying, voluntary admits only.
3. **Queue first up to 80 %, light runs up to 90 %** (card
   61610eafb50c0e46): queue jobs fill the host to the band's lower edge;
   between 80 and 90 % light runs still pass, started at nice 19, so a
   waiting queue job wins the CPU; no light run is blocked below 90 %.
   Rejected: refusing light runs while any queue job waits on CPU (hours
   without a unit test), a 10-minute wait.
4. **Heavy runs unchanged**: gates, deploys, Docker and everything
   `light()` rejects still go through `queue.py hold`.
5. **Defaults, configurable at runtime** (operator, "Write it" 2026-12-06):
   90 %, 80 % and nice 19 are defaults; the hook reads the band's upper and
   lower edge and the nice level from the queue's load band settings
   (`limits.json`, editable in Controls › Queue) at every call, so a change
   applies at once without a reinstall.
6. **Out of scope**: the OS-level cap (operator card 492b6d57), job sizing
   (requirement 258).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Main 2.0's R1 + decision cards"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🚦 A · Gate"]
        A1["🪝 PreToolUse: light Bash + Agent spawns"] --> A2["📈 Deny at >= 90 % with retry hint"]
        A2 --> A3["🐢 80-90 %: run at nice 19"]
        A3 --> A4{"🧪 Unit green, negative controls red?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Gate

- [x] With a sampled host CPU of 92 % the hook denies `python3 -m pytest
      tests/x.py` and an Agent spawn, naming the CPU and the retry rule.
- [x] With 85 % it allows both and the Bash command runs under nice 19.
- [x] With 60 % it allows both unchanged.
- [x] A command `light()` rejects is unaffected by this hook (the queue
      rule stays).
- [x] With the band's upper edge set to 70 % in the settings, a sample of
      75 % is denied without a reinstall.

### Tests

- Unit:
  - [x] hook verdicts for 92, 85 and 60 % with a stubbed load sample;
        negative control: without the gate the 92 % case is allowed.
- Integration:
  - [x] the installed hook settings route Bash and Agent through it.
- E2E:
  - n/a: no browser surface.
