# 098 - Docked Speech Bubbles with Avatar and Close

## User Story

As the operator, I want a speech bubble that sits at the bottom screen edge
to show who speaks by their avatar and to close with one click, so that I
know the speaker without an avatar on screen and can skip a message I do not
need.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **Avatar inside the docked bubble**: a bubble that has no visible avatar
   to point at sits in the bottom bar (`.bubble-bar`); there it shows the
   speaker's avatar (the same `face()` as everywhere in the hub) on the left,
   next to the name. A bubble anchored to an avatar keeps its tail and shows
   neither the avatar nor the close icon. Rejected: avatar only without close;
   a chat dock with history; a mini avatar in the top bar as anchor.
2. **Close icon on every docked bubble**: a visible × button (not only on
   hover, so touch works), keyboard reachable, with a tooltip naming what it
   does. Rejected: × on hover only; one × for the whole bar.
3. **× skips the message**: on the bubble being read aloud the voice stops
   that message and goes on with the next; a silent bubble leaves with the
   usual fade (086); a queued one leaves the queue. Rejected: hide the bubble
   while the voice reads on; stop all speech.
4. **Own requirement**: 052 (bubbles beside modes) stays as it is.
5. **Borderless ×** (operator 2026-11-28, after the first build): the close
   button shows only the × glyph, without border or box; a soft round halo
   on hover and press, a round hit area of at least 32 px and a visible
   focus ring on keyboard focus; the tooltip stays. Rejected: only dropping
   the border.
6. **× on anchored bubbles too** (operator 2026-12-03, replaces the close
   part of decision 1): a bubble anchored to an avatar shows the same
   borderless × in its top right corner, with the same skip; it still shows
   no avatar and no name.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["💬 A · Docked bubble"]
        A1["🧑 Avatar in the docked bubble"] --> A2["✖️ Close button skips the message"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Avatar

- [ ] ~~A bubble in `.bubble-bar` shows the speaker's `.avatar[data-face]`
      left of the name.~~ superseded by 229 (operator pick 2026-12-09)
- [x] A bubble anchored to an avatar shows no avatar, but the close button (decision 6).
- [ ] ~~The avatar inside a bubble is never used as an anchor for a bubble.~~
      superseded by 229 (operator pick 2026-12-09)

### Close

- [x] Every docked bubble has a `button` with an accessible name and a
      tooltip; it takes clicks although the bubble layer ignores the pointer.
- [x] A click on × of the message being read aloud stops its audio, and the
      next pending message starts.
- [x] A click on × of a silent bubble removes it through `vanish()`, and it
      does not come back on the next poll.
- [x] A click on × of a queued message removes it from the queue.
- [x] `.bubble-skip` has a computed border width of 0 at rest, a round
      hit area of at least 32 px, a halo on `:hover` and an outline on
      `:focus-visible`.

### Tests

- Unit:
  - [x] The skip of the current, a queued and a silent item (node).
- Integration:
  - n/a: no server change.
- E2E:
  - [ ] ~~`tests/e2e/test_bubble_dock_e2e.py`: a docked bubble shows avatar
        and ×, an anchored one neither, × removes the silent bubble, the ×
        has no border and a hit area of at least 32 px.~~ superseded by 229
        (operator pick 2026-12-09)
