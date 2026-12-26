# 168 - Radio Mute Shortcut

## User Story

As the operator, I want one key that mutes the radio, so that I silence
the agents' voices without opening the radio set.

## Decisions (operator-confirmed 2026-12-01; do not re-litigate)

1. **Key**: Shift+M, a general shortcut in `shortcuts.js`, listed in the
   ? sheet and the palette.
2. **Muted is Silence**: the radio mode `silence`; MAYDAY, PAN-PAN and
   Sécurité still sound their procedure word. Rejected: a second mute
   flag beside the modes, which would duplicate Silence.
3. **Unmute**: Shift+M again returns to the mode before the mute, kept in
   this browser (`kvb-orchestrator.radio-unmute`), `auto` when none.
4. **Music**: the background music plays on; it has its own switch in the
   radio set (167).
5. **Visible**: the radio button in the header is dimmed and struck
   through while muted.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔇 A · Mute"]
        A1["⌨️ Shift+M, palette item, struck radio button"] --> A2{"🧪 Unit and E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Mute

- [x] `shortcuts.js` holds the general entry `radio-mute` on `Shift+m`.
- [x] `toggleMute()` in `page-speech.js` switches to `silence` and back to
      the stored mode.
- [x] `#radio-open[data-muted="true"]` is dimmed and struck through.
- [x] The palette lists "Mute radio", "Unmute radio" while muted.

### Tests

- Unit:
  - [x] `test_hub_context_menu.py`: "Mute radio" in the General section.
  - [x] `test_hub_shortcuts.py`: the table stays conflict-free.
- Integration:
  - n/a: no route changes.
- E2E:
  - [x] Shift+M sets `data-muted="true"` and the radio mode to Silence;
        a reload keeps it; Shift+M again restores the previous mode.
