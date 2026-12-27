# 314 - Clock Speed and Throughput

## User Story

As the operator, I want to see the CPU's clock speed and real throughput
next to its temperature and load, so that I can tell whether a hot,
throttled machine still gets work done, and whether a cap or energy
preference change helped.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Average clock**: the mean of
   `/sys/devices/system/cpu/cpu*/cpufreq/scaling_cur_freq` (kHz) over the
   online cores, per sample. CPU frequency is not tracked anywhere today:
   the sampler reads `cpufreq` only for the energy preference
   (`resources.py`).
2. **Package temperature**: the existing `temp_c` of 308 is shown with the
   new values, as a gauge and a chart line.
3. **Throughput index**: `sum(core busy × core clock) / (cores × max
   clock)`, in %, with each core's busy share from its `cpuN` line of
   `/proc/stat` since the previous sample and max clock from
   `cpuinfo_max_freq`. Today only the summary `cpu` line is read
   (`resources.py` `cpu_ticks()`).
4. **Gauges and chart lines**: clock, temperature and throughput appear as
   gauges and as lines on the Resources chart, each optional to show.
5. **Shown by default** (proposal, operator may revise): the new gauges
   and lines are visible until the operator turns them off.
6. **Hybrid CPUs** (proposal, operator may revise): each core's own
   `cpuinfo_max_freq` enters the denominator, so the formula reads
   `sum(busy_i × clock_i) / sum(max_i)`; it equals decision 3 when all
   cores share one maximum.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📈 A · Sampler"]
        A1["⏱️ scaling_cur_freq per core"] --> A2["🧮 Per-core busy from /proc/stat cpuN"]
        A2 --> A3["⚙️ clock_mhz, throughput_pct in samples.jsonl"]
        A3 --> A4{"🧪 Sampler unit tests green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on live sample values?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🖥️ B · Gauges and lines"]
        B1["🕹️ Clock and throughput gauges"] --> B2["📉 Chart lines, optional to show"]
        B2 --> B3{"🧪 Node probes + E2E + 306 check green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Sampler

- [x] A fixture `/sys` tree with four cores at 1000, 2000, 3000 and 4000
      MHz gives `clock_mhz` 2500 (`tests/test_resources_clock.py`).
- [x] With per-core busy 100 %, 50 %, 0 %, 100 % at those clocks and a max
      of 4000 MHz each, `throughput_pct` is 37.5.
- [x] An offline core (`online` 0) counts in neither sum.
- [x] A missing `cpufreq` directory gives `clock_mhz` and
      `throughput_pct` None; the first sample after start gives
      `throughput_pct` None (no previous ticks).
- [x] Per-core ticks persist between samples in the sampler state, like
      `cpu_since()` (`resources.py`); the sampler still runs without sudo
      (`grep -n sudo orchestrator/client/resources.py` finds nothing).

### Display

- [x] Resources › Machine shows clock (GHz, one decimal), temperature and
      throughput gauges; each tooltip names its source file and unit
      (`machine.js`, `tests/test_hub_clock_lines.py`).
- [x] The Resources chart offers clock, temperature and throughput lines;
      turning one off hides it and survives a reload
      (`tests/e2e/test_clock_throughput_e2e.py`).
- [x] Every name stays on one line at 900 px.

### Tests

- Unit: average clock over a fixture tree, offline core, missing
  `cpufreq`, per-core busy deltas, throughput index (the 37.5 % fixture,
  a hybrid-core fixture), first-sample None; node probes for the gauges and
  the line toggle; each with a negative control.
- Integration: `resources.py sample` over a fixture `/proc` and `/sys`
  writes `clock_mhz` and `throughput_pct` to `samples.jsonl`; the hub's
  machine view (`machine.py` `machine_view()`) returns them.
- E2E: `tests/e2e/test_clock_throughput_e2e.py` (CDP/BiDi driver,
  `make e2e`): the gauges show values from a fixture samples file, the
  line toggle hides and restores a line after reload, the 306 design check
  stays green.
