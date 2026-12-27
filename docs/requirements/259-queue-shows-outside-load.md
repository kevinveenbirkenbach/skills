# 259 - The Queue Shows the Load Outside It

## User Story

As the operator, I want `queue.py list` and the hub's queue to show how
much CPU runs outside the queue, so that load the queue does not control
is visible at once.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator SECURITY message 2026-12-06 20:35 (msg
   d67bf51bab738e6f), R4 drafted by Main 2.0. The list showed one active
   job while the host ran at 100 %; nothing named the other load.
2. **Outside share**: host CPU over the load window minus the CPU of the
   active queue jobs' process trees, in percent of the host, shown in the
   head line of `queue.py list` and in the hub's queue head strip.
3. **Configurable**: the load window the share is measured over follows
   the queue's existing load window setting.
4. **Out of scope**: naming the processes behind it (no `ps` with
   arguments: command lines may hold credentials).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Main 2.0's R4"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["👁️ A · Outside load"]
        A1["🧮 Host CPU minus job trees"] --> A2["📋 Head line of queue.py list"]
        A2 --> A3["🖥️ Hub queue head strip"]
        A3 --> A4{"🧪 Unit green, negative control red?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshot)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

- [x] With host CPU 100 % and active jobs using 20 %, `queue.py list`
      prints `outside 80 %` in its head line and `--json` holds
      `outside_cpu: 80`.
- [x] The hub's queue head strip shows the same value.

### Tests

- Unit:
  - [x] outside share from stubbed host and job samples; negative control:
        without subtracting the jobs it reads 100.
- Integration:
  - [x] the hub's queue state carries `outside_cpu` from a stubbed list.
- E2E:
  - n/a: covered by the hub queue E2E of requirement 248.
