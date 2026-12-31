# 344 - Keymap Profiles and Gamepad

## User Story

As the operator, I want the Match keys on a left gaming cluster with a right-hand mirror, a loadable Xbox 360 gamepad profile that controls the whole hub, and one settings tab to manage and rebind them, so that I can review with either hand or from the couch with a pad.

## Decisions (operator-confirmed 2026-12-13; do not re-litigate)

1. **Left cluster (G1)**: Q later, W previous, E file view; A reject, S
   next, D accept; Y undo (as Backspace), X all fine (Shift+X none,
   requirement 343), C summary page and back (343). Existing keys stay as
   aliases.
2. **Right mirror by finger (G1)**: I file view, O previous, P later; K
   accept, L next, the O-umlaut key rejects; comma summary, period all fine, minus undo;
   Shift+K accepts every risk as Shift+D does. Both hands are always
   active, no toggle. Rejected: mirroring by position (accept would land on
   the ring finger) and a switch-on profile.
3. **Gamepad (G2)**: through the browser Gamepad API, no driver. Xbox 360
   preset: A accept or select, B reject or back, X skip, Y summary, LB/RB
   previous/next card, LT/RT previous/next file, D-pad moves the focus
   spatially to the nearest control in that direction across the whole
   hub, left stick scrolls, right stick moves the Harbour camera, Start
   release, Back undo, R3 all fine, L3 radial context menu (requirement
   345), Guide opens navigation. On a Match card the Match map applies. An
   overlay shows the map the first time a pad connects. Rejected: pad in
   Match only, and an editor without a preset.
4. **Settings tab "Controls" (G3)**: shipped profiles Standard, Left
   cluster, Right mirror, Xbox 360, several active at once; an editor
   rebinds an action by "press a key or button" and warns on conflicts;
   JSON export and import; stored per browser and on the server as a
   template; the `?` help always shows the active map. Rejected: profiles
   without an editor, and a YAML file in the repository.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⌨️ A · Profiles"]
        A1["🗂️ Shortcuts table gains profiles"] --> A2["🖐️ Left cluster and right mirror"]
        A2 --> A3{"🧪 Unit green, conflict check green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🎮 B · Gamepad"]
        B1["🎮 Gamepad API poll, Xbox 360 preset"] --> B2["🧭 Spatial focus on the D-pad"]
        B2 --> B3{"🧪 Unit with a fake pad green?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> C1
    subgraph C["⚙️ C · Controls tab"]
        C1["🧩 Profiles, editor, conflicts, export and import"] --> C2{"🧪 E2E in CI green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, own PR, merge into local"]
```

## Acceptance Criteria

### Keys

- [x] On a Match card K accepts, L goes next, the O-umlaut key rejectss, I opens file view, O goes back, P skips (unit per key).
- [x] Y and minus undo the last verdict; period marks all fine (unit).
- [x] No key of the active profiles is bound to two actions in one scope (unit over the shortcuts table).

### Gamepad

- [x] A fake pad (`navigator.getGamepads` stub) pressing A on a Match card accepts it; B rejects; Y shows the summary (unit).
- [x] D-pad right moves the focus to the nearest focusable control to the right on a page that is not Match (e2e in CI with a stubbed pad).
- [x] The first connect shows the map overlay once per browser (unit).

### Controls tab

- [x] Rebinding "accept" to J makes J accept and the `?` help list J (e2e in CI) (`tests/e2e/test_key_profiles_e2e.py` `test_chromium_a_key_bound_to_accept_in_the_controls_tab_accepts_the_front_card_and_did_nothing_before`; the help list: `test_chromium_switches_the_right_mirror_and_shows_a_rebound_accept_in_the_help_sheet`).
- [x] Binding J to a second action in the same scope shows a conflict warning and keeps the first binding (unit).
- [x] Export then import of a profile yields the same map (unit round trip).
- [x] A profile saved as a server template appears in a fresh browser profile (integration).

### Tests

- Unit: shortcuts table, profile merge, conflict check, gamepad map with a stub, export/import.
- Integration: server template store.
- E2E: in CI only: rebind flow, spatial focus with a stubbed pad.
