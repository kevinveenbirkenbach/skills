# 254 - Key Remapping, Extra Bindings and Gamepad

## User Story

As the operator, I want to rebind every shortcut and menu entry, give one
action several bindings and drive the hub with a gamepad or a macro pad, so
that I work faster with the device in my hand.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator message 2026-12-06 ~19:20. The shortcut table
   (`shortcuts.js`) already allows several keys per action, but it is a
   fixed constant: nothing can be rebound, menu entries have no actions of
   their own, and no Gamepad API is used.
2. **A Keys tab under Controls** (operator message): Controls › Keys lists
   every action (the shortcut table plus one action per tab and sub-view
   from requirement 253's registry) with its bindings; `+` records the next
   key chord or gamepad button as an extra binding, `×` removes one, and
   Reset restores one action or all.
3. **Gamepad plus keys** (card 11652d85c7e1886e): bindings cover keyboard
   chords (a macro pad or Stream Deck sends keys) and gamepad buttons
   through the browser's Gamepad API with the standard mapping (A, B, X,
   Y, bumpers, triggers, Back, Start, D-pad; sticks as four directions with
   a dead zone). A button press acts like a fresh key press. Rejected: keys
   only, keys plus MIDI.
4. **Synced keys, gamepad per device** (card 81350ef8ce7fefd4): key
   bindings live in the hub's view store (the same in every browser, no
   passkey per change); gamepad bindings live per browser. Rejected:
   everything synced, everything per browser.
5. **No silent clash**: a binding already used in the same scope is
   refused with the action that holds it, unless the operator moves it.
6. **Out of scope**: MIDI, mouse gestures, touch gestures.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Analysis + two decision cards"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⌨️ A · Bindings"]
        A1["🗂️ Actions for every tab and sub-view"] --> A2["💾 Overrides in the view store, clash check"]
        A2 --> A3["🎛️ Controls › Keys: add, remove, reset"]
        A3 --> A4{"🧪 Unit green, negative controls red?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🎮 B · Gamepad"]
        B1["🕹️ Gamepad API polling, standard mapping"] --> B2["📍 Per-browser gamepad bindings"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Bindings

- [x] Controls › Keys lists every action of the shortcut table and one per
      tab and sub-view, each with its bindings.
- [x] Adding `Ctrl+Shift+9` to an action makes that chord run it; the
      default keys keep working unless removed.
- [x] A binding used in the same scope is refused with the holding
      action's name.
- [x] Reset restores one action, Reset all every action.
- [x] Key bindings survive a reload and show in a second browser; the view
      store rejects a malformed `keys` section with 400.
- [x] The `?` sheet and the menu tooltips show the current bindings.

### Gamepad

- [x] With a pad connected, a recorded button runs its action once per
      press; holding it does not repeat.
- [x] Gamepad bindings stay in the browser that made them.

### Tests

- Unit:
  - [x] overrides merge over the table, clash check, reset; negative
        control: without the clash check a duplicate binding is stored.
- Integration:
  - [x] the view store accepts a valid `keys` section and rejects a
        malformed one.
- E2E:
  - [x] Chromium at 1366 px: add, use, clash and reset a key binding; a
        stubbed `navigator.getGamepads` press runs its action once;
        screenshots of Controls › Keys.
