# 410 - Queue thermal gate on core statistics

## User Story

As the operator, I want the queue's thermal gate to weigh the minimum, median and maximum of the CPU cores, smoothed over a few polls, with every upper and lower threshold set in the configuration, so that one hot core or a short package spike no longer holds the whole queue while most cores are cool.

## Decisions (operator-confirmed 2026-12-19; do not re-litigate)

1. **Metrics** (pick bd3f9c00): the gate reads `package` (coretemp `temp1`, today's reading in `thermal.package_temp()` of `skills/kvb-org-queue/scripts/thermal.py`) and `min`, `median` and `max` over every `Core N` input of every coretemp hwmon under the sys root (`KVB_QUEUE_SYS`, else `/sys`). Without a coretemp sensor the gate stays off as today (`NO_SENSOR`).
2. **Smoothing**: each metric is the median of its last `polls` readings, kept in the queue store beside the thermal step; after a start the gate uses the readings it has. Rejected: raw readings, because a single spike can start a step.
3. **Two steps, upper and lower per metric**: `load_limits.thermal.hold` (nothing starts) and `load_limits.thermal.light` (only light kinds start) each carry an `upper` and a `lower` map of metric to whole °C. A step starts when any smoothed `upper` value is reached and ends when every `lower` value holds; each `lower` lies below its `upper`, and a metric missing from a map plays no part in it. The `lower` values replace `STEP_HYSTERESIS`.
4. **No value in the code** (operator 2026-12-19): the thresholds, `polls`, `held_nice`, the bounds every value is checked against and the thermal values of the strategy presets (requirement 334) stand in one shipped file, `skills/kvb-org-queue/thermal.json`. `HEAT`, `TEMP_CAPS`, `LIGHT_SPANS`, `HELD_NICE` and `STEP_HYSTERESIS` leave `core/common.py`, and the Machine panel's `CAP` in `orchestrator/templates/machine.js` loses its own bounds and fallback. The host's queue config overrides any value, never a bound, through `queue.py config set` and the Machine panel's signed Save (requirement 308).
5. **First values**: hold upper median 90, max 99; lower median 85, max 94. Light upper median 82, max 96; lower median 77, max 91. `polls` 3. The package plays no part in them, since it follows the hottest core. The operator tunes them from the track of requirement 411.
6. **Unchanged config, unchanged gate**: a host config that still sets `temp_cap_c` or `light_span_c` builds package-only steps as today (hold upper at the cap, light upper at the cap less the span, each lower `hysteresis_c` under it, 5 in `thermal.json`) with `polls` 1, so another host keeps its behaviour until its config changes; with `load_limits.thermal` set, `config set` refuses the two old keys with the reason. On this host the rollout removes the two old keys through an operator row, so the first values apply here at once.
7. **Every level shows the metrics**: `queue.py learned` and `list` show package, min, median and max with the step; a hold reason names the metric that holds (`core median 91 °C reaches the hold step 90 °C`); the Machine panel's gauge shows median and max beside the package, and its temperature cap slider gives way to the upper and lower inputs per step and metric plus `polls`, bounded by the values the feed carries from `thermal.json`.
8. **Hermetic tests**: the test stubs carry core sensors, so no test reads the host's temperatures (bundle hermetic-heat-tests).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement 410"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🌡️ A · Readings and steps"]
        A1["📊 Core min, median, max beside the package"] --> A2["🧮 Median of the last polls"]
        A2 --> A3["🪜 Hold and light steps with upper and lower per metric"]
        A3 --> A4["🗂️ Every value from thermal.json, old keys mapped"]
        A4 --> A5{"🧪 Unit and integration green?"}
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> B1
    subgraph B["🔎 B · Showing and setting it"]
        B1["📝 learned, list and hold reasons name the metric"] --> B2["🎛️ Machine panel edits upper and lower per step"]
        B2 --> B3{"🧪 e2e green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots after a build day?"}
        BF -- "✏️ tune values" --> B2
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Readings

- [x] Under a stub sys root with one coretemp hwmon holding `Package id 0` and six `Core N` inputs, the reader returns package, min, median and max in °C; two hwmons combine all their cores (unit).
- [x] With `polls` 3 the gate decides on the median of the last three readings per metric, and one spike reading changes no step (unit).

### Steps

- [x] With hold upper median 90 and max 99, one hot core (max 99, median 72) starts the hold step through `max`, and a median of 91 with max 93 starts it through `median` (unit).
- [x] A step ends only when every `lower` value holds (unit).
- [x] With every value in a test copy of `thermal.json` shifted, every decision shifts the same way, so no threshold, bound or `polls` comes from the code (unit).
- [x] Without `load_limits.thermal`, a config with `temp_cap_c` and `light_span_c` decides every case of today's `thermal_step()` tests as before (unit, those tests unchanged).
- [x] `config set` refuses a `lower` not below its `upper`, an unknown metric, a value outside its bound, a bound itself, and `temp_cap_c` while `load_limits.thermal` is set, each with its reason (unit).
- [x] `queue.py hold` of a heavy kind waits under a stub root whose median sits over the hold step's upper and starts once every metric is under its lower (integration).

### Showing and setting it

- [x] `queue.py learned` shows package, min, median, max and the step (integration).
- [x] A hold reason names the metric and its value (unit).
- [x] The Machine panel shows median and max beside the package and saves a changed upper and lower through its one signed Save (e2e).

### Tests

- **Unit**: the reader, the smoothing, the steps, the shifted `thermal.json`, the old-key mapping, validation, the reasons.
- **Integration**: `queue.py hold` and `learned` against a stub sys root.
- **E2E**: Chromium on the Machine panel with a stub feed carrying the four values and both steps.
