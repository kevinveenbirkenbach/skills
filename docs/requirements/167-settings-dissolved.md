# 167 - Settings Dissolved

## User Story

As the operator, I want each setting where its topic lives, so that I find
the undo window with the rules, the music with the radio and the sky
colors on the sky, instead of in one long Settings sheet.

## Decisions (operator-confirmed 2026-12-01; do not re-litigate)

1. **Rules**: the undo window, the Claude dialog wait and the code review
   table form the fold "Hub rules" on the Rules page, saved with one
   signature.
2. **Radio**: music on or off and the overall volume form the Music group
   of the radio set, beside its knobs; each change is signed.
3. **Sky**: the right-click menu gets a Sky section: look at the sky, one
   ticked item per color theme, and "Location and colors …" with latitude,
   longitude and the custom colors.
4. **What stays**: the Settings sheet keeps the ambience tools and the
   passkey. Rejected: removing the gear, which still opens those.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧩 A · Move"]
        A1["⚖️ Rules fold, 📻 radio music, 🌌 sky menu"] --> A2{"🧪 Unit and E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Places

- [x] `#main details[data-fold="hub"]` on the Rules page holds
      `form.hub-rules` with the undo dial, the hook wait and the review
      table.
- [x] `.radio-music` holds the Music on toggle and the Overall volume knob.
- [x] The right-click menu lists the Sky section before General.
- [x] The Settings sheet lists Ambience and Passkey only.

### Tests

- Unit:
  - [x] `test_hub_context_menu.py`: the Sky section and its items.
- Integration:
  - n/a: the settings route is unchanged.
- E2E:
  - [x] `test_undo_dial_e2e.py`, `test_clock_readout_e2e.py`,
        `test_review_models_e2e.py`: the Rules fold.
  - [x] `test_poll_cost_e2e.py`: music through the radio set.
  - [x] `test_orchestrator_e2e.py`: the sky sheet from the right-click
        menu and the slim Settings sheet.
