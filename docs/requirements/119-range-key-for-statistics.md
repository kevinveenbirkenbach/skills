# 119 - Range Key for Statistics

## User Story

As the operator, I want one key to step the statistics window through day,
week, month and all, so that I change the view without opening a menu.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **p cycles**: p steps the statistics window 24 h → 7 d → 30 d → all →
   24 h, Shift+P steps backwards; it sets the hub-wide window that the
   header chip and Resources share. Rejected: `[` and `]`.
2. **30 d preset**: a 30 d window joins the presets.
3. **Listed**: both keys live in the shortcut table of 107, show in the
   cheat sheet and in the chip's tooltip.
4. **Prune moves to z** (operator-confirmed 2026-11-29): p was the Tasks
   board's prune key of 113, so prune moves from p to z because x was
   taken by Discard; p is then free hub-wide.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⌨️ A · Range key"]
        A1["🗓️ 30 d preset"] --> A2["🔁 p and Shift+P cycle"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Keys

- [ ] p from 24 h shows 7 d in the header chip; Shift+P from 24 h shows
      all.
- [x] p in a text field only types p.
- [ ] 30 d is a selectable preset.
- [ ] The cheat sheet and the chip's tooltip name p and Shift+P.

### Tests

- Unit:
  - [x] The cycle order both ways and the table entries (node).
- Integration:
  - n/a: the window is a page setting.
- E2E:
  - [ ] A spec presses p and Shift+P and reads the chip.
