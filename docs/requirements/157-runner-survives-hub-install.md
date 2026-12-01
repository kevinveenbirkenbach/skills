# 157 - Runner Survives a Hub Install

## User Story

As the operator, I want the host runner to be running again after every hub
install, with its current unit, so that released rows never sit queued
until their signatures expire.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Bug, owned by Skills**: on 2026-11-30 a hub update at 16:28 UTC
   stopped the runner and nothing started it again; 22 released rows were
   refused as expired after the operator started it by hand at about 19:45.
   The update ran as a hub row inside the runner, so the restart at the end
   of the install never ran.
2. **Restart that survives the stop**: before the install stops the runner
   it arms a transient `systemd-run --user --on-active` start of the runner,
   so the runner comes back even when the stopping process is the runner's
   own job.
3. **Current unit**: every hub install rewrites the runner unit, so flags
   the new client needs (`--github`, `--gh`, `--sources`) are present.
4. **Loud when down**: the hub shows a red "runner down" banner when queued
   jobs exist and no runner heartbeat is younger than one minute.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔁 A · Restart"]
        A1["⏲️ Transient start armed before the stop"] --> A2["📄 Unit rewritten, banner when down"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator check after a real install from a hub row?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Restart

- [x] `orchestrator.sh install` arms a transient runner start before it
      stops the runner.
- [ ] An install run as a hub row leaves the runner active within one
      minute.
- [x] After an install the runner unit carries `--github`, `--gh` and
      `--sources`.

### Banner

- [x] With a queued job and no runner heartbeat for one minute the hub
      shows "runner down"; with a fresh heartbeat it does not.

### Tests

- Unit:
  - [x] Install script order (arm before stop), unit rendering, banner
        rule, negative control without the armed start.
- Integration:
  - [x] A stubbed systemctl records the transient start before the stop.
- E2E:
  - [ ] The banner with seeded queued jobs and a stale heartbeat.
