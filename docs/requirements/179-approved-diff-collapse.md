# 179 - Approved Diff Collapse

## User Story

As the operator, I want every hunk I already approved in an earlier card
folded away in each diff the hub shows, so that I read only what is new.

## Decisions (operator-confirmed 2026-12-02; do not re-litigate)

1. **Hash**: sha256 over the file path and the hunk's lines, without the
   `@@` line numbers, so a hunk that moved still matches. Rejected: the
   whole `@@` header (every shifted hunk would show again).
2. **Mark**: the icon `bi-check2-all` (✓✓) with the label "Seen in an
   approved card".
3. **Scope**: every diff view: Match, the review page and Tasks; Stream
   shares the Tasks renderer.
4. **Seen**: hunks of approved cards only, across the whole hub; a rejected
   or pending card adds nothing, and a card never marks its own hunks.
5. **Collapsed by default**: a seen hunk shows as one row; a click opens it
   again.
6. **Store**: one file in the hub's state folder, hash to the time of the
   first approval; no expiry, about 64 bytes per hunk.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗄️ A · Seen store"]
        A1["🔑 hunk hash, stored when a card is approved"] --> A2{"🧪 Unit tests green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🌐 B · Diff API"]
        B1["📤 /api/diffs names the seen hunks per file"] --> B2{"🧪 Integration green?"}
        B2 -- "🔴 no: fix" --> B1
    end
    B2 -- "🟢 yes" --> C1
    subgraph C["🖥️ C · Diff views"]
        C1["✓✓ Match, Tasks and review page fold seen hunks"] --> C2{"🧪 E2E green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Store

- [ ] ~~Approving card A stores the hash of each of its hunks; rejecting a
      card stores none.~~ superseded by 231 (operator pick 2026-12-09)
- [x] Two hunks with the same path and lines but different `@@` numbers
      have one hash; the same lines under another path have another.

### Diff API

- [x] `/api/diffs/<kind>/<id>` of a card B that shares one hunk with the
      approved card A names that hunk, and only that one, as seen.
- [x] The diff of card A itself names none of its hunks as seen.

### Diff views

- [x] Match, Tasks (and Stream) and the review page show a seen hunk as
      one row with ✓✓ and "Seen in a grant you signed". Since 239 a hunk
      folds only when this browser kept its digest after a grant it
      signed went through; the hub's seen data folds nothing.
- [x] A click on that row shows the hunk; line comments work inside it.
- [x] Approving a card still signs its whole diff, seen hunks included.

### Tests

- Unit:
  - [x] The hash ignores the `@@` numbers and includes the path; the store
        round trip.
- Integration:
  - [x] Approve A through the hub, then fetch the diff of B: the shared
        hunk is seen, the others are not.
- E2E:
  - [x] In Match, Tasks and the review page the seen hunk is folded and a
        click opens it, with screenshots at three widths.
