# 231 - Fold Reasons

## User Story

As the operator, I want every diff part I already saw folded with a symbol
that tells why and when, and everything new open, so that I read each change
once and nothing twice.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **New open, seen folded, emoji only** (card a6d91dac4ee223fc): the
   default for every card becomes "new open"; a fold shows only its emoji,
   the meaning in the tooltip: 👁 seen, 📏 over the size threshold,
   📄 files-only mode; ⚠️ marks a risky file, which stays open even when
   seen. The Diffs tab of 182 keeps its per-kind overrides; its default
   mode changes from `risk` to `new`.
2. **Exact parts, not whole files**: matching works per hunk by the exact
   hash of 179 (path plus hunk lines); a file folds whole only when every
   hunk is seen, otherwise only the seen hunks fold inside it.
3. **When**: the 👁 tooltip says when and on which card the operator saw it
   ("seen 4 Dec 17:40 on fix(store) …").
4. **Seen means decided**: a hunk counts as seen once it was shown on a card
   the operator accepted (179); a hunk of a rejected card is not folded but
   marked ↩️ with the date of the rejection.
5. **Token-poor, deterministic, fast**: hashing and folding run in the hub
   and the page only (sha256, no model call); the store stays the 179 file;
   one lookup per hunk.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm + cards"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["👁 A · Folds"]
        A1["🧮 Per-hunk seen and rejected marks with time and card"] --> A2["🏷️ Emoji-only fold reasons, tooltips"]
        A2 --> A3["⚙️ 182 default: new open"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] A file whose hunks are all new is open; a file with some seen hunks is
      open with those hunks folded; a file with only seen hunks is folded
      (`diffmodes.js` fold, `test_hub_seen_fold.py` TestFoldReasons).
- [x] Every fold shows only its emoji (👁, 📏, 📄); the tooltip names the
      reason, and for 👁 the time and card of the approval (`diffmodes.js`
      MARKS, `page-diff.js` foldMark and seenRow).
- [x] A risky file shows ⚠️ and stays open even when seen (no hunk of it
      folds either).
- [x] A hunk of a rejected card shows ↩️ with the rejection date and stays
      open (`seen.py` REJECTED, `page-diff.js` rejectedRow).
- [x] The Diffs tab default is `new`; existing overrides keep working
      (`diffmodes.py` DEFAULTS, `test_diff_modes.py`).

### Tests

- Unit:
  - [x] fold per hunk and per file from a fixture store, the tooltips, the
        risky override, the rejected mark; negative control (a hunk that
        differs in one line is not folded) (`test_hub_seen_hunks.py`,
        `test_hub_seen_fold.py`, `test_diff_modes.py`).
- Integration:
  - [x] the snapshot carries per hunk the seen time and card, in one lookup
        per hunk (`test_hub_seen_hunks.py`: `/api/diffs` and `/api/match`
        `verdicts`, `test_each_hunk_costs_one_lookup`).
- E2E:
  - [x] Chromium: approve card A, card B with one shared and one new hunk
        shows the shared hunk folded with 👁 and the new one open
        (`tests/e2e/test_seen_hunks_e2e.py` TestFoldMarks, runs after the
        install).

### Limits

- Since 239 a hunk folds only when this browser signed it; the hub's
  verdicts name the time and card in the 👁 tooltip and mark ↩️, which only
  ever keeps a hunk open. A hunk the hub alone names seen stays open.
- A file whose every hunk this browser signed one by one folds under 👁 for
  reading; the Grant gate of 239 still counts it unopened until its whole
  patch was signed before.
- In `open` mode a seen file still opens; in `folded` mode a risky file
  folds. A hub whose settings were saved before 231 keeps the saved `risk`
  modes until the operator switches them in Controls → Diffs.
