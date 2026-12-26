# 416 - Bulk accept of commit cards in Select mode

## User Story

As the operator, I want to tick several commit cards in Match's Select
mode and accept them under one passkey signature after a summary of what
each card carries, so that merges and moves of thousands of files reach
the push ledger without a file-by-file walk and without CLI rows.

## Decisions (operator-confirmed 2026-12-20; do not re-litigate)

1. **Select mode, not a per-card button.** The existing Select mode
   (`GRANT_SELECT`, "Grant selection at the top") also collects commit
   cards; "Accept selected" opens the summary sheet. Rejected: a per-card
   "Accept all N files" button (one passkey per card), folder-level "mark
   seen" (dozens of clicks for 5000 files), Shift+Accept (hidden, no
   summary) (pick 52354252).
2. **One signature, every card's proof.** The sheet signs one approval
   whose `items` hold every selected card's hash, as the signature payload
   already allows; each card gets the same proof a single Accept gives, so
   `approval.py commit`, `record` and the push ledger take it unchanged.
   Rejected: CLI rows (no passkey proof, no ledger entry; the 2026-12-20
   bulk rows had to push outside the ledger).
3. **The walk is skipped, the facts are shown.** In the sheet a selected
   card needs no seen walk. Per card the sheet lists files in total, files
   identical to a merge parent, pure moves (R100), the remaining new or
   changed files, and every risky file (`DiffModes.risky`) by name.
   Rejected: forcing risky files open (the operator chose the general
   button; names are shown, opening stays optional).
4. **Provenance from git, not from the browser.** The client marks each
   file's provenance when it builds the card (`staged_diff.collected()`):
   `parent` when its blob equals the blob in MERGE_HEAD or in HEAD of a
   merge, `moved` for a pure rename; the sheet only counts these marks.
5. **Any card kind with a walk.** Commit, merge and push cards can be
   selected; decision and rule cards keep their own pick and are not part
   of the sheet.
6. **Threshold shortcut.** The sheet offers "Select all cards over N
   files" with N = 1000 from the Match settings.
7. **Red gates in review-only batches.** The hub takes a review whose gate
   is not green in a batch of several items when every item of the batch
   is a review approval; a mixed batch holding one is still refused
   (pick f4b23fe3).
8. **Masked files named, signed unrevealed.** The sheet names per card
   every file with a masked block Match would ask to reveal
   (`maskedBlocks()`), in its own labelled list beside the risky one; the
   one signature covers them unrevealed (pick b54630b5).

### Implementation notes

- N is kept in this browser's localStorage
  (`kvb-orchestrator.match-bulk-over`, default 1000) and set in the sheet,
  not in the hub's `match` settings, whose keys the hub checks exactly.
- Only commit cards, merge reviews included, are selectable: a command
  card (git merge or push row) has no seen walk and would split the
  submit into a second signature beside the reviews.
- `moved` comes from the client's own exact-rename detection (same mode
  and blob for a deleted and an added path, git's R100), marking both
  paths; `renames.py` is not on this line. Once it lands, only its R entry
  carries the mark.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Client provenance"]
        A1["🧬 staged_diff marks parent / moved per file"] --> A2{"🧪 Unit tests green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🖥️ B · Match Select mode"]
        B1["☑️ commit cards selectable"] --> B2["📋 summary sheet: totals, parent, moved, new, risky names"]
        B2 --> B3["🔐 one passkey signs every selected item"]
        B3 --> B4{"🧪 Unit + E2E green, screenshots?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Provenance

- [x] For a staged merge, every file whose staged blob equals its blob in HEAD or in MERGE_HEAD carries `"provenance": "parent"` in the card's diff entry (unit, fixture merge). Proof: `tests/test_card_provenance.py::test_a_staged_merge_marks_every_file_equal_to_a_merge_parent_and_nothing_the_merge_changed_itself`.
- [x] A pure rename (R100) carries `"provenance": "moved"`; an edited rename and every other file carry no provenance (unit). Proof: `tests/test_card_provenance.py::test_a_pure_rename_is_moved_an_edited_rename_and_every_other_file_carry_nothing`.
- [x] A card without MERGE_HEAD marks no file `parent` (unit). Proof: `tests/test_card_provenance.py::test_without_merge_head_no_file_is_marked_parent_even_when_it_equals_another_branch`.

### Select mode

- [x] In Select mode a commit card shows a checkbox and joins the selection; decision and rule cards keep their pick (E2E). Proof: `tests/e2e/test_bulk_accept_e2e.py::test_chromium_selects_commit_cards_shows_the_sheet_and_accepts_both_under_one_passkey`.
- [x] "Accept selected" opens a sheet that lists per card: files total, parent, moved, the rest, and every risky path by name (E2E, screenshot). Proof: `tests/e2e/test_bulk_accept_e2e.py::test_chromium_selects_commit_cards_shows_the_sheet_and_accepts_both_under_one_passkey`.
- [x] The sheet names per card every file with a masked block Match would ask to reveal, in its own labelled list; a card without one lists none (unit). Proof: `tests/test_bulk_sheet.py::test_a_card_with_a_masked_block_lists_that_file_and_a_plain_data_secret_or_a_card_without_lists_none`.
- [x] "Select all cards over N files" selects exactly the cards whose file count exceeds the Match setting N (default 1000) (unit). Proof: `tests/test_bulk_sheet.py::test_select_all_over_n_takes_exactly_the_live_commit_cards_with_more_files_than_the_threshold`.
- [x] A selected card is accepted without its seen walk; an unselected card still needs it (E2E). Proof: `tests/e2e/test_bulk_accept_e2e.py::test_chromium_selects_commit_cards_shows_the_sheet_and_accepts_both_under_one_passkey`.

### Signature and ledger

- [x] One passkey assertion signs an approval whose `items` hold the hash of every selected card (unit over signitems.js output). Proof: `tests/test_bulk_accept.py::test_one_signature_over_every_selected_card_holds_each_cards_hash`.
- [x] After the sheet's accept, `approval.py verify` exits 0 for each selected card and its commit row runs as after a single Accept (integration). Proof: `tests/test_bulk_accept.py::test_every_card_of_one_bulk_signature_verifies_and_one_lacking_from_it_is_refused`.
- [x] A commit made from a bulk-accepted card is in the push ledger and `approval.py push` takes it (integration). Proof: `tests/test_bulk_accept.py::test_a_commit_of_a_bulk_accepted_card_lands_in_the_ledger_and_the_push_takes_it`.

### Tests

- Unit: provenance marks (parent, moved, none), threshold selection, the signature payload with several items.
- Integration: verify, commit row and push ledger for two cards accepted together.
- E2E: Select mode with three commit cards (one over the threshold, one with a risky file), sheet contents, one passkey, both commits landed; screenshots at three widths.
