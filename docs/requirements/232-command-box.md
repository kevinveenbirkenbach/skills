# 232 - Command Box

## User Story

As the operator, I want a card's command in a clearly framed box with the
Allow-similar wand inside it and a line between it and the files, so that I
see at once what runs and what it touches.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Framed box** (card dd6e16cee5dea48b): the command sits in a box
   labelled "Command", its text whole and wrapped (the approval rule of
   215); the 🪄 wand sits in the box's top right corner with the tooltip
   "Allow similar…", a click opens the wizard; the "Allow similar…" text
   button goes.
2. **Divider**: a horizontal line separates the command box from the file
   list.
3. **Wizard lines unbroken**: in the Allow-similar wizard each ✅ or ❌
   stands on the same line as its command, one line each through the chip
   of 215, cut with an ellipsis, the whole command on hover and click.
   Rejected: the card command on one line, only rendering `\n` as breaks.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm + cards"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["📦 A · Box"]
        A1["🖼️ Framed Command box with the wand"] --> A2["➖ Divider to the files"]
        A2 --> A3["🧾 Wizard: mark and command on one line"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] Ask and command cards show the command in a box labelled "Command"
      with the 🪄 wand in its top right corner; no "Allow similar…" text
      button remains.
- [x] A horizontal divider stands between the box and the file list
      (`page-match.js` commandBox, `tests/test_hub_command_box.py`).
- [x] In the wizard every ✅ or ❌ shares its line with its command; no
      command line overflows the sheet at 1366 or 390.

### Tests

- Unit:
  - [x] the card body order (box, divider, files) and the wizard line shape,
        with a negative control (`tests/test_hub_command_box.py`).
- Integration:
  - n/a: page only.
- E2E:
  - [x] Chromium at 1366 and 390: the wand opens the wizard, the divider
        sits between box and files, wizard lines stay single and inside the
        sheet (`tests/e2e/test_command_box_e2e.py`; runs after the install).
