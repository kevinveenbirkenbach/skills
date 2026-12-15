# 342 - Flush Rings and Rank Plates

## User Story

As the operator, I want every agent avatar to fill its disc with three rings flush against it, and its rank shown as a centred plate below the circle like a licence plate, so that I can read an agent's rank at a glance in every view without a dot or a corner badge cluttering the face.

## Decisions (operator-confirmed 2026-12-13; do not re-litigate)

1. **Rings (R1)**: the face fills its disc; the three rings of requirement
   310 sit directly at its edge, with no gap between face and rings or
   between the rings. Rejected: keeping the face art at 26-30 of 40 units
   with a ring inset, because the gap is what the operator reported.
2. **Plate size (B1)**: an avatar of 26 px or more carries a licence plate;
   a smaller avatar carries a mini stroke below the circle in the rank's
   colour, and its tooltip names the rank. Rejected: hiding the rank below
   a size, because the operator wants it visible everywhere.
3. **Plate content (B2)**: the rank insignia plus the rank number, nothing
   else (no name, no model, no state). Rejected: name or model on the plate.
4. **Plate position**: centred under the circle, overlapping its lower edge,
   like a prisoner's or licence plate; it replaces the bottom-right overlay
   and the stamp corner badge of requirement 312.
5. **Harbour (B3)**: a Harbour figure wears its rank as a patch on its chest
   or shield, not as a plate under its feet. Built with the Harbour rebuild
   (its own requirement), specified here so both use one rank source.
6. **No status dot**: the green or grey verdict dot inside the strip avatars
   is gone (hotfix deck-strip-no-verdict-dot); the strip avatars carry the
   plate instead.

## Defaults (agent, 2026-12-13; the operator may change them before the build)

1. **One placement source**: `AvatarBadge.place` (avatarbadge.js) returns
   `plate`, `stroke` or `column`; `shield`, `stamp` and `overlay` go. The
   agent priority list keeps its rank column.
2. **Survey of every badge place** and its new placement:

   | View | Avatar size | Today | New |
   | ---- | ----------- | ----- | --- |
   | Agent detail | big (52) | shield on the face | plate |
   | Agent priority list | small | own column | column (unchanged) |
   | Match card stamp | stamp (40) | bottom-right corner | plate |
   | Deck strip (Match) | small | verdict dot, no badge | plate (26) |
   | Agents board, faces above 26 px | per stylesheet | bottom-right overlay | plate |
   | Mentions, chips, radio rows (< 26 px) | small | tooltip only | stroke plus tooltip |
   | Harbour figures | sprite | none | chest or shield patch (Harbour requirement) |

3. **Plate geometry**: width 1.1x the circle diameter at most, height 34 % of
   the diameter, top edge at 82 % of the diameter, so the plate overlaps the
   lower ring; digits scale with the rank-number width of requirement 312.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⭕ A · Flush rings"]
        A1["🎨 Face art scaled to fill the disc"] --> A2["⭕ Three rings at the face edge"]
        A2 --> A3{"🧪 Unit and pixel probe green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🪪 B · Rank plates"]
        B1["📐 AvatarBadge.place: plate, stroke, column"] --> B2["🪪 Plate under every avatar of 26 px or more"]
        B2 --> B3["➖ Stroke below smaller avatars"]
        B3 --> B4{"🧪 Unit green, e2e in CI green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, own PR, merge into local"]
```

## Acceptance Criteria

### Rings

- [x] At 26, 40 and 52 px the face pixels reach the inner ring with no background-coloured pixel row between them (pixel probe on a rendered avatar).
- [x] The three ring bands touch each other with no gap (same probe).

### Plates

- [x] `AvatarBadge.place` returns `plate` for 26 px and above outside the priority list, `stroke` below 26 px, `column` in the priority list (unit test per case).
- [x] The plate's horizontal centre equals the circle's centre within 1 px and its top lies inside the circle's lower edge (e2e bounding boxes).
- [ ] The plate shows the rank insignia and the rank number only (DOM text equals the number).
- [ ] Every view in the survey table shows its new placement (e2e per view).
- [x] The deck strip avatars carry no verdict dot and do carry a plate (e2e).

### Tests

- Unit: `AvatarBadge.place` per size and context; plate geometry helper.
- Integration: n/a: no server-side change.
- E2E: in CI only: plate placement per view, ring flushness probe, strip without dot.
