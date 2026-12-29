# 376 - Match Review Keeps Its Place

## User Story

As the operator, I want the Match detail view to stay where I scroll, to
remember every file I already went over or judged, and to let D move me
past a card I can only run in a terminal, so that I review each file once
and never fight the page.

## Decisions (operator-confirmed 2026-12-15; do not re-litigate)

1. **Scrolling only moves the marker** (card cc1f34ee): while the operator
   scrolls, only the dot row and the `n/N path` header follow the file in
   view; no redraw and no scroll set by the page. The page scrolls on its
   own only on a jump: dot click, D, F, arrow keys, Tab. Rejected: keeping
   the redraw and suppressing the re-align (the redraw stays the cost and
   one more state flag decides the scroll).
2. **One scroll listener per view**: the listener is bound once per detail
   view and removed with it; a redraw never adds another.
3. **Marks live in the hub** (card 05d6690b): every Fine and Flag verdict
   and every went-over mark is stored in the hub, keyed by card and the
   file's hunk hashes, always, not only under sign-on. Rejected: keeping
   them in page memory that no redraw drops (a reload or another browser
   would start from zero).
4. **Only changed content is new again**: a file whose hunk hashes all
   match a stored mark shows that mark after a redraw, a reopen, a front
   card change, a reload or in another browser; a file with a changed hunk
   shows as partly new, as today.
5. **Tab confirms once**: Tab on the summary page confirms every went-over
   file as fine and that confirmation is stored by decision 3; a page
   change no longer clears it.
6. **D on a CLI-only card** (card 8c4dcd84): in the detail view D marks the
   files the operator went over as fine and moves to the next card; the
   CLI-only card goes to the back of the deck with its `run in terminal`
   hint until its row has run. No accept, nothing runs. Rejected: hiding
   the card until its row ran (a terminal step could be forgotten).

7. **A card sent again is the same card** (operator 2026-12-24, chat): a
   commit card its agent sends again for the same worktree and branch takes
   the place of the version it replaces and its comments, and the hub hands
   it that version's marks, each by its hunk hash, so decision 4 holds across
   versions too. A masked, withheld, unshown or moved file can change under
   the same hash, so it keeps its mark only with the same tree and parent.
   When tree, parent, shown hunks, message, gate, score and row are the same,
   the open detail view stays on its page. Why: a lapsed approval made an agent send one card
   three times with the same tree; the operator had marked all 29 files, and
   17 s later every mark was gone. A decision is never taken over: each
   version is accepted anew, a masked file is revealed anew, and the comments
   of a reject not yet released stay with that reject, never twice.
8. **Kept marks are a hint** (operator 2026-12-28, card 89b2bac5): after a
   reload and in another browser a went-over mark comes back as ○, opened
   before (321 decision 10), and a Fine does not come back; both count only
   when given in this window. A Flag always comes back, as it only holds a
   card. In the same window decisions 4, 5 and 7 hold unchanged.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📜 A · Scroll"]
        A1["🎯 Spy updates dots and header only"] --> A2["🔗 One listener per view"]
        A2 --> A3{"🧪 Scroll test: never moves back?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["💾 B · Marks in the hub"]
        B1["🗄️ Store verdicts and seen marks per card and hunk hash"] --> B2["♻️ Restore on redraw, reopen, reload"]
        B2 --> B3{"🧪 Unit and E2E green?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> C1
    subgraph C["⌨️ C · D on CLI cards"]
        C1["➡️ D marks fine and moves on"] --> C2["🔚 CLI card to the back of the deck"]
        C2 --> C3{"🧪 E2E green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> A1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Scroll

- [x] Scrolling by wheel through a 46-file card from top to bottom never
      decreases `scrollTop` between two consecutive scroll events; an E2E
      probe records every value.
      (`tests/e2e/test_match_keeps_place_e2e.py`, `decreases` 0)
- [x] While scrolling by hand, `drawMatch` is not called; a counter in the
      E2E probe stays at its value from before the scroll.
      (`tests/e2e/test_match_keeps_place_e2e.py`: no swap of the front card
      and the same node before and after)
- [x] The dot of the file whose head passed the line under the dot row is
      the current dot, and the header shows its `n/N path`, within one
      frame after the scroll stops.
      (`tests/e2e/test_match_keeps_place_e2e.py`, halfway and at the end, one
      frame after the last scroll)
- [x] A dot click, D, F, an arrow key and Tab still scroll the chosen file's
      head under the dot row.
      (`tests/e2e/test_match_keeps_place_e2e.py`: dot, S, D, an arrow, A and
      PageDown. Since 321 A flags in place of F and PageDown skips; Tab acts
      on the summary page only, 246)
- [x] After 20 redraws of an open detail view, exactly one `scroll`
      listener is bound to the stream (E2E probe via a wrapped
      `addEventListener`).
      (`tests/e2e/test_match_keeps_place_e2e.py`)

### Marks

- [x] A Fine, a Flag and a went-over mark set on a file reach the hub
      without sign-on; the hub's marks endpoint returns them keyed by card
      and hunk hash.
      (`tests/test_hub_hunk_marks.py`,
      `test_marks_round_trip_without_sign_on_keyed_by_card_and_hunk_hash`)
- [x] After a reload, the same card shows ○ on every file gone over whose
      hunks are unchanged and keeps each Flag; no Fine comes back.
      (`tests/e2e/test_match_keeps_place_e2e.py`)
- [x] A second browser context on the same hub shows the same hints.
      (`tests/e2e/test_match_keeps_place_e2e.py`)
- [x] Switching the front card away and back, and closing and reopening
      the detail view, keeps every mark.
      (`tests/e2e/test_match_keeps_place_e2e.py`)
- [x] A card re-issued with one changed hunk shows that file as partly new
      and every other file as opened before.
      (`tests/e2e/test_match_keeps_place_e2e.py` and
      `tests/test_hub_hunk_marks.py`)
- [x] Tab on the summary page confirms every went-over file as fine; after
      moving to a file page and back, the summary shows them confirmed.
      (`tests/e2e/test_match_keeps_place_e2e.py`)

### A card sent again

- [x] The hub answers for a commit card without marks those of the newest
      earlier version of the same repository, worktree and branch, by hunk
      hash; another branch and another operator get none.
- [x] A card takes only the marks of its own hunks; a file whose content the
      card does not show keeps its mark only with the same tree and parent
      (`tests/test_hub_hunk_marks.py`).
- [x] The new version stands where the one it replaces stood, behind
      Backspace too, and takes its comments; when it asks for the very same
      the open detail view stays on its page with every verdict, and Accept
      must be made ready anew; on another parent the view closes
      (`tests/test_hub_match_feed_js.py`).
- [x] The same in the browser while the summary is open; Chromium and
      Firefox (`tests/e2e/test_match_keeps_place_e2e.py`).
      (`test_chromium_a_card_sent_again_while_its_summary_is_open_keeps_every_mark_and_the_page`
      and its Firefox twin)

### D on a CLI-only card

- [x] In the detail view of a card with `blocked_kind` `terminal`, D marks
      the went-over files fine and shows the next card.
      (`tests/e2e/test_match_keeps_place_e2e.py`)
- [x] The CLI-only card is then last in the deck and still carries its
      `run in terminal` hint.
      (`tests/e2e/test_match_keeps_place_e2e.py`)
- [x] No accept request reaches the hub for it; the hub's job list is
      unchanged.
      (`tests/e2e/test_match_keeps_place_e2e.py`)

### Tests

- Unit: the hub's marks store keeps and returns verdicts and went-over
  marks per card and hunk hash; a mark for a changed hunk is not returned
  for the new hunk; the deck order moves a skipped CLI-only card last.
- Integration: the marks endpoint round-trips through the running hub
  without sign-on and refuses a request without the host guard.
- E2E: the scroll probe over a 46-file card, the listener count after 20
  redraws, marks after reload, in a second context and after a front card
  change, Tab on the summary, D on a CLI-only card; Chromium and Firefox.
