# 199 - Bottom Dock and Boxless Lanes

## User Story

As the operator, I want the widget buttons in one bar at the bottom, the
cleanup button at its far right, and the lanes without their outer box, so
that the hub is calmer and the lanes get the space the frames take today.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Order**: implemented right after requirement 198, serially, as its own
   requirement with before and after screenshots of every lane at the
   feedback checkpoint. Rejected: one requirement for both.
2. **Bottom dock**: radio, speech bubbles, commands, settings and the grant
   bar move from the top bar into a bar at the bottom of the window; the
   master cleanup button of 198 sits at its far right.
3. **No outer box**: a lane loses its outer frame; the toolbar that runs
   along the frame's top edge moves into one lane menu button.
4. **Simpler first**: every change that saves space or removes a frame is
   in scope; nothing new is added beside the moved controls.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Mockups"]
        P1["🖼️ before and after screenshots per lane"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Implementation"]
        A1["⬇️ bottom dock with cleanup far right"] --> A2["🔲 lanes without outer box"]
        A2 --> A3["☰ lane toolbar into a menu button"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Dock

- [ ] ~~Radio, speech bubbles, commands, settings and the grant bar sit in a
      bar fixed to the bottom of the window; the top bar holds the brand and
      the tabs only.~~ superseded by 219 (operator pick 2026-12-09)
- [ ] ~~The master cleanup button is the dock's last control.~~ superseded by
      219 (operator pick 2026-12-09)

### Lanes

- [x] No lane draws an outer border or background frame.
- [ ] ~~Each lane's former head toolbar opens from one menu button with every
      control it held.~~ superseded by 219 (operator pick 2026-12-09)

### Tests

- Unit:
  - [ ] ~~Every control of a former lane head is reachable in its menu.~~
        superseded by 219 (operator pick 2026-12-09)
- Integration:
  - n/a: no server change.
- E2E:
  - [x] Screenshots of every lane at 1280 and 1920 px show the dock at the
        bottom and no lane frame; no control overflows the dock.
