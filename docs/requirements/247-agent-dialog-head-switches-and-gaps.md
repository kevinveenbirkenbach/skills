# 247 - Agent Dialog: Switches in the Head, Gaps and a Boxless Toggle

## User Story

As the operator, I want the agent dialog's output switches, scroll area and
message toggle to sit cleanly inside the dialog, so that nothing is cut
off, covered or squeezed against the scrollbar.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator screenshots 2026-12-06 ~19:20. The outputs menu
   (`page-agentset.js`, requirement 175) opens at its summary's left edge,
   is clipped by the dialog's `overflow: hidden`, and the browser's own
   `Bubbles: on` tooltip covers it; the dialog's translucency lets the
   page behind (`New office`) show through.
2. **Three icon toggles, no menu** (card 7b38bee58de35fab): bell (Sound),
   megaphone (Read aloud) and bubble (Bubbles) sit in the head right of the
   status chip as three toggle buttons, struck through when off, each one
   click; the MAYDAY note becomes part of their tooltip. Requirement 175's
   caret menu ends. Rejected: keeping the menu placed inside the window,
   an inline row pushing the content down.
3. **A gap beside the scrollbar** (operator message): the dialog's
   scrolling body keeps a stable scrollbar gutter and at least 8 px between
   the scrollbar and every box (task rows, history bubbles).
4. **Post and Call without a box** (operator message): the Post | Call
   toggle in the composer foot loses its outer border and background and
   starts flush with the left edge of the text field; the active choice
   stays marked.
5. **Out of scope**: the global radio and bubble controls (requirements
   051, 052) and the dialog's other parts.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Analysis + decision card"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🪟 A · Agent dialog"]
        A1["🔔 Three toggles replace the menu"] --> A2["↔️ Scrollbar gutter and gap"]
        A2 --> A3["🔘 Boxless Post | Call"]
        A3 --> A4{"🧪 Unit + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Switches

- [x] The agent dialog head holds three toggle buttons with
      `aria-pressed`; no `details.agent-outputs` menu remains.
- [x] A click flips exactly one output for that agent, the icon is struck
      through when off, and the setting survives a reload.
- [x] Each toggle's tooltip names the output, its state and the MAYDAY note.

### Gaps

- [x] `.agent-body` has `scrollbar-gutter: stable`; in Chromium at 1366 and
      390 px the right edge of every task row and history bubble stands at
      least 8 px left of the scrollbar.

### Composer

- [x] The Post | Call toggle in the agent dialog has no border and no
      background; its left edge stands within 3 px of the text field's left
      edge, the same inset as the send button on the right.

### Tests

- Unit:
  - [ ] the head renders three toggles with the right `aria-pressed` per
        agent setting; negative control: with one setting off the matching
        toggle reads `false`.
- Integration:
  - n/a: the agent settings API is unchanged.
- E2E:
  - [ ] Chromium at 1366 and 390 px: open an agent dialog, toggle each
        output, measure the scrollbar gap and the toggle's left edge;
        screenshots of the head and the composer.
