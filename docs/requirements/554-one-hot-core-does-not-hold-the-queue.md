# 554 - One Hot Core Does Not Hold the Queue

## User Story

As the operator, I want the queue to go on while one program keeps a single core hot, so that
nineteen jobs do not wait for one thread on a machine that is otherwise idle.

Evidence: on 2027-01-01 no heavy job started from about 17:41 to after 18:10 UTC. The load was 4.6
on 15 cores, the median core stood near 61 °C and one or two cores at 95 °C. The light step had
begun and ends by [410](410-queue-thermal-core-statistics.md) only when the hottest core is at or
under 91 °C, which a core at full turbo does not reach.

## Decisions (operator-confirmed 2027-01-01, answer `96e21a43cb0da232`; do not re-litigate)

1. **The second hottest core slows the queue**, not the hottest one. A single busy program no
   longer holds the other jobs.
2. **The protection against real overheating stays** at the hottest core.

Requirement 410 stays as it is; this page only changes which core the light step asks.

## Decisions of the agent (not confirmed)

1. **A new metric `second`**: the second hottest core. It joins `package`, `min`, `median` and
   `max`, is read and smoothed the same way and can stand in every map.
2. **The light step asks the second hottest core** instead of the hottest one. One busy thread
   moves no step; two hot cores do.
3. **The hold step keeps `max`**, so the protection of the processor does not change.
4. **The values stay in `thermal.json`**, none in the code. First values: light upper second 96,
   light lower second 91, the numbers `max` has today.
5. **A host that sets its own `max`** in the light step keeps it until its config changes.
   Picking a strategy writes all of its values into the config, so a host that picked one before
   holds `max` as its own: it takes `second` once its strategy is picked again, and shows as
   "Custom" until then.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🌡️ A · Second hottest core"]
        A1["📊 Read and smooth it"] --> A2["🪜 Light step asks it"]
        A2 --> A3["🎛️ List, reasons and Machine panel show it"]
        A3 --> A4{"🧪 Tests green?"}
        A4 -- "🔴 no" --> A1
    end
    A4 -- "🟢 yes" --> D1["🏁 Review, upload card"]
```

## Acceptance Criteria

### Step

- [x] One core at 97 °C, the second at 76 °C and the median at 61 °C start heavy kinds.
  (`test_queue_second_core.py`, `TestLightStep`)
- [x] Two cores at 97 °C start the light step; it ends once the second is at or under its lower.
  (`test_queue_second_core.py`, `TestLightStep`)
- [x] One core at the hold step's `max` upper still starts nothing.
  (`test_queue_second_core.py`, `TestLightStep`)
- [x] A host config with its own `max` in the light step decides every case as before.
  (`test_queue_second_core.py`, `TestOwnMax`)
- [x] A machine with one core reads `second` as that core.
  (`test_queue_second_core.py`, `TestSecondReading`)

### Showing it

- [x] `queue.py list` and the hold reason name the metric and its value.
  (`test_queue_second_core.py`, `TestHoldOfAHeavyKind`)
- [x] The Machine panel shows and saves `second` like the other metrics.
  (`test_machine_second_core_e2e.py`, `test_hub_machine_thermal.py`)

### Tests

- [x] **Unit**: reader, smoothing, steps, validation.
  (`test_queue_second_core.py`)
- [x] **Integration**: `queue.py hold` of a heavy kind against a stub sys root with one hot core.
  (`test_queue_second_core.py`)
- [x] **E2E**: the Machine panel with the new metric, wide and narrow.
  (`test_machine_second_core_e2e.py`, 390 and 1280 px)
