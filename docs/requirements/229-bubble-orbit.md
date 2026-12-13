# 229 - Bubble Orbit

## User Story

As the operator, I want the agents who want to speak to circle the speech
bubble icon and each bubble to open at its speaker, so that bubbles never
float unanchored or cut off at the bottom.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Orbit at the bubble icon** (card 7974f677e872ec57): while the speech
   bubble icon (top right, 219) is on, the avatars of agents with a message
   waiting circle it slowly in a small ring; the speaker moves to the front,
   its bubble opens below it with its tail on the avatar and reads out, then
   the avatar rejoins the ring. Rejected: a right edge rail, bubbles at the
   sender in the view.
2. **Never unanchored**: a bubble always points at its avatar; a bubble whose
   avatar is not drawn is not shown. The docked bubbles at the bottom go.
3. **Reduced motion**: the avatars sit still in a row beside the icon.
4. A click on an avatar in the ring shows its message at once; the close
   button of 098 stays on the bubble.
5. **Half ring below the icon** (card 256361b277c0adce, 2026-12-05): the
   icon sits near the window's top edge, so the avatars stand on the lower
   half ring (100° to 260°) and sway gently instead of turning, never over
   the icon, which stays clickable. Rejected: a full ring moved down (an
   avatar passes over the icon), a full ring that skips the arc over it.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm + cards"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["💬 A · Orbit"]
        A1["🪐 Ring of waiting speakers at the icon"] --> A2["🗨️ Bubble at the speaker, tail on the avatar"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] With the icon on and messages waiting, one avatar per waiting speaker
      circles the icon; with reduced motion they stand in a row.
- [x] The speaking avatar's bubble opens below it, its tail touching the
      avatar, fully inside the window at 1920, 1366 and 390.
- [x] No bubble shows without its avatar; no bubble docks at the bottom.
- [x] A click on a ring avatar shows its message.

### Tests

- Unit:
  - [x] ring positions for 1 to 8 speakers and the bubble placement inside
        the window, with a negative control (a bubble without an anchor is
        refused).
- Integration:
  - n/a: page only.
- E2E:
  - [x] Chromium at 1920, 1366 and 390: three waiting speakers orbit, the
        bubble's tail touches its avatar, nothing at the bottom edge.
