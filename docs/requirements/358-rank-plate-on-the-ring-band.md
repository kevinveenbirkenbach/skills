# 358 - Rank Plate on the Ring Band

## User Story

As the operator, I want the rank plate to sit on the ring band below the
face, exactly as high as the three rings, so that it never covers the face.

## Decisions (operator-confirmed 2026-12-14; do not re-litigate)

1. **Height is the ring band** (card 821ff693): the plate is as high as the
   three rings together, from the inner edge of ring 1 to the outer edge
   of ring 3, measured at the avatar's bottom.
2. **Below the face**: the plate's top edge lies at the face disc's bottom
   edge; the plate never overlaps the face.
3. **Replaces 342's height**: 342 implementation decision 3 (height 34 % of
   the diameter, top edge at 82 %) goes; its width (1.1 times the circle
   at most), the plate content and the 26 px threshold stay.
4. **Digits scale**: the insignia and the rank number scale to the new
   height (312 legibility).
5. **Minimum height** (proposal, operator may revise): where the ring band
   is under 8 px high, the plate keeps 8 px with its top at the face's
   bottom edge, so it reaches below the outer ring instead of shrinking
   past legibility.
6. **One placement source**: `AvatarBadge.place` (`avatarbadge.js`) keeps
   computing every plate.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Implementation"]
        A1["📐 Plate geometry from the ring band"] --> A2{"🧪 Unit, E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Geometry

- [x] For avatars of 40, 64 and 96 px, the plate's top equals the face
      disc's bottom edge and its bottom equals ring 3's outer edge, within
      1 px.
- [x] At every plated size no pixel of the plate lies inside the face
      disc.
- [x] Where the ring band is under 8 px, the plate is 8 px high with its
      top at the face's bottom edge.

### Tests

- Unit:
  - [x] `AvatarBadge.place` returns top and height from the ring band for
        26, 40, 64 and 96 px.
- Integration:
  - [ ] n/a: rendering only, no hub API.
- E2E:
  - [x] Bounding boxes of face and plate on the agent list, the Match
        deck and the agent dialog.
