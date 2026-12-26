# 313 - Machine Controls Under Controls

## User Story

As the operator, I want every setting that steers the machine under
Controls and every reading under Resources, so that I always know where to
look and where to act, and no chart hides a control in a menu.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Controls › Machine**: the band sliders, the temperature cap, "Jobs
   nachrangig", the energy preference and the Save button move from the
   Resources › Machine leaf (`page-machine.js:170` `machineScreen()`) to a
   new Controls leaf `#rules/machine` (`nav.js:19` `CONTROL_VIEWS`,
   `page-rules.js:290-307`).
   Amended 2026-12-10 (334 decision 3, card d12297dc): the band sliders,
   the temperature cap and "Jobs nachrangig" live in Controls › Queue, the
   one queue control point; Controls › Machine keeps the energy preference
   and its Save.
2. **Resources only displays**: Resources › Machine keeps the gauges and
   charts; Resources holds no control that changes a setting.
3. **One dual-thumb slider per band**: one slider with a lower and an upper
   thumb per band replaces today's two sliders (`page-machine.js:43-58`
   `machineBand()`, `machine.js:11-14` `BANDS`).
4. **Limits to Controls › Rules**: the chart limits, their lines and the
   profiles Calm, Balanced, Max (`page-limits.js:1`) move to a Controls ›
   Rules leaf; the Limits menu of the Resources toolbar
   (`page-limits.js:118`) goes.
5. **Rule point**: "Resources shows, Controls steers" becomes a written
   point of the hub design standard (306), bound by a check.
6. **Read-only lines** (proposal, operator may revise): the Resources chart
   still draws the limit lines, not draggable; dragging lives in Controls ›
   Rules.
7. **Leaf name "Limits"** (proposal, operator may revise): the Rules leaf
   is named "Limits", a section beside those of `nav.js:18`
   `RULE_SECTIONS`.
8. **Rule point in 306** (proposal, operator may revise): the rule point
   is written as a decision of 306 and checked by its design test.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎛️ A · Controls › Machine"]
        A1["🚚 Move sliders, cap, toggle, EPP, Save"] --> A2["↔️ One dual-thumb slider per band"]
        A2 --> A3{"🧪 Node probes + E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["📏 B · Limits to Controls › Rules"]
        B1["🚚 Lines, profiles, matrix to the Rules leaf"] --> B2["🗑️ Remove the Resources Limits menu"]
        B2 --> B3{"🧪 Limit tests + E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["📜 C · Rule point"]
        C1["✍️ Write the rule into 306"] --> C2["🔍 Check: no input under #resources"]
        C2 --> C3{"🧪 Check green, negative control red?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback on the rule text?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Controls › Machine

- [x] `nav.js` `CONTROL_VIEWS` holds a `machine` leaf; `#rules/machine`
      shows the band sliders, the cap, the toggle, the EPP dropdown and the
      hidden Save (`tests/test_hub_machine_controls.py`; the move of band,
      cap and toggle to Controls › Queue is 334's open Hub box).
- [x] Each band is one element with two thumbs; the lower thumb cannot pass
      the upper (keyboard and pointer, node probe); each thumb has its own
      `aria-label` (`CPU band lower`, `CPU band upper`).
- [x] One Save signs every change with one passkey prompt and writes the
      same targets as today (`machine.py` `sign_machine()`,
      `save_machine()`).

### Resources

- [x] `#resources/machine` shows the gauges and charts and no `input`,
      `select` or Save button.
- [x] The Home Machine widget (`page-machine.js` `homeMachine()`) still
      opens `#resources/machine`.

### Limits

- [x] The Rules leaf shows the limit lines, the profiles Calm, Balanced,
      Max and the matrix; a profile choice saves as before
      (`page-limits.js` `chooseProfile()`).
- [x] The Resources toolbar has no `.res-limits-menu`; the chart's
      right-click menu offers no Limits section.

### Rule point

- [x] 306 holds the rule "Resources shows, Controls steers".
- [x] The design check fails when a fixture adds an `input` under
      `#resources` and passes without it.

### Tests

- Unit: node probes for the dual-thumb slider (order kept, keyboard steps,
  labels), the Rules leaf rendering the profiles, and the Resources leaf
  without inputs; negative controls for each.
- Integration: one signed Save from Controls › Machine reaches
  `limits.json`, `queue.py config` and the `set_epp` row as in 308; a
  profile chosen on the Rules leaf reaches `limits.json`.
- E2E: `tests/e2e/test_machine_panel_e2e.py` and
  `tests/e2e/test_resource_limits_e2e.py` (CDP/BiDi driver, `make e2e`)
  moved to the new places: a thumb drag on `#rules/machine` shows Save,
  signs once and survives a reload; `#resources/machine` holds no control;
  the design check finds no control under `#resources` at 900 and 1440 px.
