# 321 - Match Detail View: Files, Not Cards

## User Story

As the operator, I want W and S in the Match detail view to move between
the files of the card I review, all files open in one stream, and the hub
to remember per diff what I have already seen, so that I review a card
file by file without losing my place, never reread an unchanged diff, and
cannot approve what I have not looked at.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **W and S move between files**: in the detail view (key E,
   `page-match.js:1771` `focusToggle()`) W and S switch to the file
   before and after, not to another card. Today they step cards
   (`shortcuts.js:63-64`, `page-match.js:1661` `focusStep()`). Esc
   returns to card mode (`page-match.js:1636` `matchFocusQuit()`).
2. **One scrollable stream**: every file of the card is expanded by
   default in one stream. Today the view shows one file per page
   (`page-match.js:1891` `focusPage()`, `:1722` `turnPage()`).
3. **Seen = opened in the detail view**: a file counts as seen once it was
   opened there. Rejected: scrolled through fully, an explicit mark only.
4. **Seen memory in the hub, per operator, by diff fingerprint**: the
   fingerprint is the sha256 of the path plus the hunk text; only hashes
   are stored. A re-requested card, or another card with the same diff,
   shows the file as seen and only changed hunks as new. Rejected:
   `localStorage`, used today (`page-diff.js:5` `OPENED_STORE`, `:12`
   `keptOpened()`, keyed by card id and whole-diff digest,
   `page-match.js:962` `matchOpenKey()`). The per-hunk hash already exists
   for decided hunks (`seen.py:17` `hunk_hashes()`). Marks count only with
   sign-on: while single sign-on is off the marks live in the page's memory
   only: nothing is stored, a reload shows the files unseen again, and the
   hub refuses every write to the seen store; reads answer empty. With
   sign-on on they are stored per operator as decided (operator pick
   2026-12-09).
5. **File bar marks**: ✓ seen (grey), ● unseen (accent), ◐ partly new.
6. **Approve gate**: Approve is blocked while a file is unseen or partly
   new AND while open line comments block it (`page-match.js`
   `acceptGate()`, 243). Rejected: unseen files only. Today Accept first
   opens the next unseen file (`page-match.js` `filesSeen()`).
7. **Opened in a stream** (proposal, operator may revise): a file counts as
   opened once its head reached the viewport top, by W/S or by scrolling,
   or its head was clicked.
8. **Verdict keys stay** (proposal, operator may revise): D fine, A flag,
   Backspace undo (`shortcuts.js`) act on the current file; the summary
   stays after the last file.
9. **Partly new** (proposal, operator may revise): a file with at least one
   seen and one unseen hunk; its new hunks carry the accent mark in the
   stream.
10. **Only this window counts** (operator 2026-12-28, card 89b2bac5): a
    file is seen for Accept, Grant and every other gate only when it was
    opened in this window. What the hub kept from before a reload, from
    another device or from an earlier card shows as ○, opened before, and
    opens no gate. Why: another program on this computer could write such
    marks. This replaces the part of decision 4 that a kept mark counts as
    seen; the memory itself stays, as it tells which hunks are new.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗃️ A · Seen memory in the hub"]
        A1["#️⃣ Hunk fingerprints sha256 path + hunk"] --> A2["👤 Store per operator, hashes only"]
        A2 --> A3["🔁 Seen, unseen, partly new per file"]
        A3 --> A4{"🧪 Unit + integration green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on test output for a re-requested card?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["📜 B · Files in one stream"]
        B1["📂 All files expanded in one stream"] --> B2["⌨️ W/S next and previous file, Esc card mode"]
        B2 --> B3["✓ ● ◐ marks in the file bar"]
        B3 --> B4{"🧪 Node probes + E2E green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🚦 C · Approve gate"]
        C1["⛔ Approve blocked by unseen or partly new"] --> C2["🗑️ localStorage seen store removed"]
        C2 --> C3{"🧪 Gate E2E green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Seen memory

- [x] Opening a file in the detail view stores one sha256 per hunk of that
      file for the signed-in operator; the store holds no path text and no
      hunk text (unit test reads the stored file).
- [x] A second operator's store is separate: what one has seen shows as
      unseen for the other.
- [x] After a reload a card with the same diff shows every file seen
      before as ○, and Accept stays closed until each was opened again
      (`tests/test_hub_opened_kept.py`).
- [x] Another card with an identical file diff shows that file as ✓ in
      the window it was opened in, elsewhere as ○.
- [x] A file with one changed hunk shows ◐ and only the changed hunk
      carries the new mark.
- [x] `grep -n localStorage orchestrator/templates/page-diff.js` finds no
      opened-file store.

### Detail view

- [x] E opens the detail view with every file expanded in one scrollable
      stream.
- [x] S scrolls to the next file's head and W to the previous one; at the
      last file S does not change the card.
- [x] Esc and E return to card mode with every verdict and comment kept.
- [x] The file bar shows ✓ grey for seen, ○ grey for opened before, ●
      accent for unseen, ◐ for partly new; each mark has a quiet tooltip.

### Approve gate

- [x] With one unseen file Approve is disabled and its tooltip names the
      count; with one ◐ file too.
- [x] Once every file is ✓, Approve is enabled on a card without line
      comments.
- [x] With every file ✓ and one open blocking line comment, Approve stays
      disabled (`acceptGate()`).

### Tests

- Unit: fingerprints equal `hunk_hashes()` for the same path and patch;
  seen, unseen and partly new from a fixture store; per-operator
  separation; W/S file stepping at both ends; gate state; each with a
  negative control (a whole-diff key fails partly new, W stepping a card
  fails).
- Integration: the hub endpoint records an opened file for the passkey
  operator and returns the marks for a re-requested card and for a second
  card with an identical diff.
- E2E: `tests/e2e/test_match_focus_e2e.py` and
  `tests/e2e/test_match_seen_walk_e2e.py` (`make e2e`) extended: E opens
  the stream, S and W move between files, Esc returns, Approve stays
  disabled until every file is seen, a re-requested card opens with ○
  marks and one ◐ for the changed file; 306 design check green.
- The keys of the focus mode have these tests: W and S in
  `test_match_seen_walk_e2e.py`
  (`test_chromium_w_and_s_step_files_in_one_stream_…`) and in
  `tests/test_hub_match_focus.py`
  (`test_in_file_mode_s_and_w_step_to_the_next_and_previous_file_…`,
  `test_s_after_the_last_file_shows_the_summary_and_stays_on_the_card`),
  E, Esc and the verdict keys in the same unit file.
