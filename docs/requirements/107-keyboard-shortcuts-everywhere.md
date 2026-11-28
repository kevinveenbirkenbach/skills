# 107 - Keyboard Shortcuts Everywhere

## User Story

As the operator, I want a shortcut for almost every action and to see
each one where I meet the action, so that I can work the hub with the
keyboard.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **One table**: one shortcut table in the page script is the single
   source; every key handler, tooltip and menu entry reads it.
2. **Shown where used**: a tooltip names the key (`Accept · D`), a menu
   entry shows it right-aligned, and `?` opens a cheat sheet grouped by
   page and searchable. Rejected: only a cheat sheet.
3. **Navigation**: `g` then a letter opens a page (g h Home, g s Stream,
   g m Match, g t Tasks, g a Agents, g r Resources, g f Firewall, and so
   on); `/` or Ctrl+K opens the palette; Esc closes the top layer. Every
   button of a page toolbar gets a key where one is free. Rejected:
   Alt+digits, which clash with the browser and the desktop.
4. **Never while typing**: no shortcut fires while a text field has the
   focus, except Esc.
5. **Lint**: a test fails when a key handler uses a key missing from the
   table or when two entries take one key on the same page.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⌨️ A · Shortcuts"]
        A1["📇 Shortcut table and lint"] --> A2["💬 Tooltips, menu hints, cheat sheet"]
        A2 --> A3["🧭 g navigation and toolbar keys"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Table

- [ ] Every keyboard handler of the page scripts takes its keys from the
      shortcut table.
- [ ] The lint test fails on a handler key missing from the table and on
      two entries with one key on one page.

### Shown

- [ ] A button with a shortcut carries it in its tooltip.
- [ ] Menu entries with a shortcut show the key right-aligned.
- [ ] `?` opens the cheat sheet listing every table entry, grouped by
      page; typing filters it.

### Navigation

- [ ] `g m` opens Match, `g t` Tasks, `g r` Resources.
- [ ] Typing `g m` in a text field only types it.
- [ ] Esc closes the top open layer (menu, sheet, card zoom).

### Tests

- Unit:
  - [ ] The table lint (node or Python over the page scripts).
- Integration:
  - n/a: no server change.
- E2E:
  - [ ] A spec opens the cheat sheet, navigates with g keys and checks a
        tooltip and a menu hint.
