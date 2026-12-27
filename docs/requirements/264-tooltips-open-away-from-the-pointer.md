# 264 - Tooltips Open Away From the Pointer's Path

## User Story

As the operator, I want every tooltip to open on the side the pointer is
moving away from, so that hovering over things on my way never covers
what I am heading to and never breaks my flow.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: operator screenshot 2026-12-07 ~01:00: in the radio history
   list a hover preview opens below the hovered entry and covers the
   entries the pointer moves on to. Today the hub's one tooltip
   (`fulltext.js` `place()`) always opens below and goes above only when
   below has no room; 84 template files still use native `title`
   tooltips, which the browser places.
2. **Both axes**: the dominant axis of the pointer's motion over the last
   ~150 ms decides. Moving down opens the tooltip above, moving up opens
   it below; moving mostly sideways opens it on the opposite side, left or
   right. Rejected: vertical only.
3. **Measured live**: the room on each side is measured against the
   window when the tooltip opens. Without room on the preferred side it
   opens on the other side, and without room there it is pinned inside
   the window as today.
4. **No motion, no jumping**: a tooltip opened without pointer motion
   (keyboard focus, a still pointer) opens below as today. Once open it
   stays where it is while the pointer moves inside the element, and it
   closes on leave. Rejected: re-placing on every change of direction.
5. **Every tooltip**: all native `title` tooltips move to the hub's
   tooltip through a data attribute, so every tooltip follows this rule;
   `aria-label` stays for screen readers. A lint test keeps new native
   `title` attributes out of the templates. Hover previews such as the
   radio history list use the same placement.
6. **Out of scope**: menus and popovers opened by a click.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from screenshot + choices"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧭 A · Placement"]
        A1["🖱️ Track the last ~150 ms of pointer motion"] --> A2["📐 Pick the opposite side, measure room, fall back"]
        A2 --> A3["📌 Fixed once open, below without motion"]
        A3 --> A4{"🧪 Unit green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🏷️ B · Every tooltip"]
        B1["🔁 Native title -> hub tooltip attribute"] --> B2["🚫 Lint test against new native titles"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Placement

- [ ] ~~Moving the pointer down onto an element with room above opens its
      tooltip above it; moving up opens it below.~~ superseded by 291
      (operator pick 2026-12-09)
- [ ] ~~Moving mostly sideways to the right opens it on the left, moving
      left opens it on the right.~~ superseded by 291 (operator pick
      2026-12-09)
- [x] Without room on the preferred side it opens on the opposite side;
      without room on either it stays inside the window.
- [x] Keyboard focus opens the tooltip below; moving the pointer inside
      the element does not move an open tooltip.

### Every tooltip

- [x] No template sets a native `title` attribute; a lint test fails on a
      new one.
- [x] Every former `title` text shows as the hub tooltip, and elements
      that had only a `title` keep an `aria-label`.
- [x] The radio history preview follows the same placement.

### Tests

- Unit:
  - [ ] ~~`place()` with a motion vector picks above, below, left and right,
        falls back when the preferred side lacks room, and defaults below
        without motion; negative control: the old `place()` fails the
        direction cases.~~ superseded by 291 (operator pick 2026-12-09)
  - [x] the lint test finds a planted native `title` in a template copy.
- Integration:
  n/a: placement is pure browser code.
- E2E:
  - [x] Chromium at 1366 and 390 px: moving down onto a radio history
        entry opens its preview above, moving up opens it below, a hover
        sideways along the dock opens the tooltip on the opposite side;
        screenshots.
