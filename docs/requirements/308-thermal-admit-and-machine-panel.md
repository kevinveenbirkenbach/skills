# 308 - Thermal Admit and Machine Panel

## User Story

As the operator, I want the queue to stop starting heavy jobs while the CPU
package runs hot, and one Machine panel where I see and set temperature,
load band, job niceness and the energy preference, so that work gets done
fast without overheating the laptop and I never need a terminal for it.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

Context: the i9-12900H runs at 94 °C, its package throttled 58 % of
uptime. The design stays simple and every setting is adjustable in the
GUI.

1. **Thermal admit**: `queue.py` admits no new non-light job while the
   package temperature is at or above the cap (default 85 °C). It reads
   `temp1_input` (milli-degrees, label `Package id 0`) of every
   `/sys/class/hwmon/*` whose `name` file is `coretemp`, the highest of
   them; the `hwmonN` number is never hard-coded, since it changes between
   boots. A missing sensor means no thermal gate, logged once. Rejected:
   `acpitz` (board sensor, lags the package), a fixed `hwmon9` path.
2. **Held jobs yield**: held jobs run under `nice -n 10` and `ionice -c3`
   (`queue.py` `niced()`, already in place); a toggle "Jobs nachrangig"
   turns both off. Rejected: a nice level slider (the light-run nice of
   256 already has one; two sliders confuse).
3. **Band**: CPU 70-80 %, RAM 75-82 % in `limits.json` (lower/upper).
4. **Panel**: a Resources › Machine leaf plus a Home widget with the
   gauges. The leaf shows live temperature, throttle % and load; sliders
   for the CPU band, the RAM band and the temperature cap; the toggle
   "Jobs nachrangig"; an EPP dropdown (`energy_performance_preference`).
   Setting EPP needs root and runs through the `set_epp` script of 307.
   One Save signs everything with the passkey. Symbols over words,
   tooltips explain, every name on one line (306). Rejected: a Controls ›
   Queue leaf; a Home widget only.
5. **Throttle %, sliding window**: the share of wall time the package was
   throttled over the last 15 minutes, from the deltas of
   `/sys/devices/system/cpu/cpu0/thermal_throttle/package_throttle_total_time_ms`
   between samples. Rejected: the counter against uptime, because after
   ten hours a since-boot ratio moves less than 2 % per hour, so a cap or
   EPP change would not show for hours; 15 minutes is the existing sample
   bucket and smooths single spikes.
6. **Where settings persist**: the bands in `limits.json` (the existing
   passkey save of 084/091). The temperature cap and the toggle are new
   queue config keys `load_limits.temp_cap_c` (whole °C, default 85) and
   `load_limits.held_nice` (1 on, 0 off, default 1), set through
   `queue.py config` like every other `load_limits` key. Not in
   `limits.json`, because `limits.fault()` accepts exactly cpu, ram, swap,
   disk and psi; one extra key would make every reader refuse the file.
7. **Temperatures without root**: the host sampler
   (`orchestrator/client/resources.py sample`, user unit
   `kvb-orchestrator-resources`) adds the readings to `samples.jsonl`;
   all files it reads are mode 0444. The hub keeps reading only the
   mounted samples file, nothing of the host itself.
8. **Soft thermal gate** (card d6308cb5): the thermal gate sits beside the
   band gate, so it holds a job only while another queue job runs or was
   granted in the same pass. A job alone and an operator "Start now"
   override still start, so outside heat (agents' light runs, a browser)
   never stalls the queue for good. Rejected: a hard gate like the memory
   stage (`host_reason()`), which also holds overrides (the queue could
   stall for long).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🌡️ A · Sensor and sampler"]
        A1["🔎 coretemp lookup by name"] --> A2["📈 temp_c, throttle_pct, epp in samples.jsonl"]
        A2 --> A3{"🧪 Sampler unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🚦 B · Queue"]
        B1["🧩 temp_cap_c + held_nice config keys"] --> B2["🌡️ thermal_reason beside band_reason"]
        B2 --> B3["🐢 niced() honours held_nice"]
        B3 --> B4{"🧪 Queue unit + replay tests green?"}
        B4 -- "🔴 no: fix" --> B1
    end
    B4 -- "🟢 yes" --> C1
    subgraph C["🖥️ C · Machine panel"]
        C1["🧩 Resources › Machine leaf"] --> C2["🎛️ Sliders, toggle, EPP via 307"]
        C2 --> C3["🏠 Home gauge widget"]
        C3 --> C4{"🧪 Page probes + E2E + 306 check green?"}
        C4 -- "🔴 no: fix" --> C1
        C4 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Sensor and sampler

- [x] The sensor lookup finds the hwmon by its `name` file; with a fixture
      tree whose `coretemp` sits at `hwmon3` and `hwmon9` in turn it reads
      the same value, and `grep -rn hwmon9` in the skills repo finds no
      code hit.
- [x] With two `coretemp` dirs the reading is the higher one; with none it
      is None and the queue logs `no coretemp sensor: thermal gate off`
      exactly once over two polls (`tests/test_queue_thermal.py`).
- [x] Each `samples.jsonl` row carries `temp_c` (one decimal),
      `throttle_pct` (one decimal) and `epp`; `epp_choices` comes from
      `energy_performance_available_preferences`. Each field is None
      where its file is missing.
- [x] `throttle_pct` is the delta of `package_throttle_total_time_ms`
      over the wall time since the previous sample, kept in
      `<state>/throttle.json` as `[t, ms]`. It is None on the first run,
      after a gap above 15 minutes and after a counter reset (negative
      delta, as after resume).
- [x] The panel's throttle % is the sampled-seconds weighted mean of the
      rows of the last 15 minutes (fixture: 5 rows at 0 % and 10 at 60 %
      give 40 %).
- [x] The sampler runs as the operator's user without sudo; `grep -n sudo
      orchestrator/client/resources.py` finds nothing.

### Queue

- [x] `queue.py config load_limits.temp_cap_c 80` writes 80; values below
      60, above 100 or with decimals are refused with a reason.
- [x] `queue.py config load_limits.held_nice 0` is accepted (the
      `bound_problem()` exception to "must lie above 0"); 2 is refused.
- [x] `limits.json` with an extra `temp` key is still refused by
      `limits.problem()`; the cap never lives there (unit test).
- [x] At 86 °C with cap 85 and one queue job running, a waiting `test` job
      stays waiting with the reason `package 86 °C reaches the cap 85 °C`.
      At 84 °C it starts (evaluate() with a fixed reading).
- [x] A waiting job of a `light_kinds` kind starts at 95 °C.
- [x] With decision 8 confirmed: a job alone and an overridden job start
      at 95 °C; with the alternative, both wait.
- [x] With `held_nice` 1, `niced(["x"])` returns
      `nice -n 10 ionice -c3 x` (ionice where present); with 0 it returns
      `["x"]`.
- [x] `queuetab.js` maps the thermal reason to a one-line text with a
      thermometer icon on the queue card.

### Band

- [x] The live band source is `limits.json` in the council root
      (`~/.local/state/agents-shared/limits.json`): its `cpu` and `ram`
      `lower` and `upper` are the band in force, whatever profile or save
      wrote them; no fixed number stands in the code or this box (amended
      2026-12-11: 70, 80, 75, 82 were the seed of 2026-12, the Limits leaf
      and the machine panel rewrite them; `queue.py band()` reads
      `limit_file.KEY`, `tests/test_queue_lightgate.py` and
      `tests/test_resources_thermal.py` cover it).
- [x] `queue.py learned` reports the band low/high from those values, not
      the config fallback 70/90.

### Machine panel

- [x] `nav.js` registers `resources` sub-views; `#resources` redirects to
      its first leaf, which is today's page, and `#resources/machine` opens
      the Machine leaf.
- [x] The leaf shows temperature, throttle % and load as gauges with
      icons; each name stays on one line at 900 px (`white-space: nowrap`),
      and each tooltip names the source file and unit.
- [x] The temperature gauge marks the cap; the colour changes at the cap,
      and a dashed line shows it without colour.
- [x] Sliders: CPU band (two handles, lower < upper), RAM band (two
      handles), temperature cap (60-100 °C, step 1); the toggle "Jobs
      nachrangig"; the EPP dropdown lists `epp_choices` and preselects
      `epp`.
- [x] One Save button appears only after a change. It asks the passkey
      once for the whole batch, then writes the bands to `limits.json`,
      the cap and the toggle via `queue.py config`, and adds the `set_epp`
      card of 307 for a changed EPP. A cancel writes nothing.
- [x] With `set_epp` not installed (307), the EPP dropdown is disabled and
      its tooltip says "not installed yet".
- [x] The Home widget shows the three gauges and opens the Machine leaf on
      click.
- [x] Neither the hub container nor its compose file mounts `/sys`
      (`grep -n /sys orchestrator/compose.yml` finds nothing).

### Tests

- **Unit**: sensor lookup by name (moved index, two sensors, none, an
  unreadable file), throttle delta (first run, gap, reset, normal), the
  15-minute weighted mean, config bounds for `temp_cap_c` and
  `held_nice`, `limits.problem()` refusing an extra key, `thermal_reason`
  in `evaluate()` (hot, cool, light kind, job alone, override),
  `niced()` both ways; node probes for the Machine leaf (one-line names,
  hidden Save, cap marker, disabled EPP when not installed), each with a
  negative control.
- **Integration**: `resources.py sample` over a fixture `/sys` tree writes
  the new fields; the hub's resources view returns them from
  `samples.jsonl`; one signed Save reaches `limits.json`, `queue.py
  config` and an operator row with `script: set_epp`. The existing
  `test_queue_replay.py` stays green with the gate off (no sensor).
- **E2E**: the Machine leaf at 900 px shows no wrapped name and no
  overflow (306 check); a slider change shows Save, the passkey signs
  once, and after reload the new values show; the Home widget opens the
  leaf.
