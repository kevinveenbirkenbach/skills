# 382 - Match Card Layout

## User Story

As the operator, I want the Match card to show every field in a sorted,
dynamic layout, in the normal and in the full-size view, so that I read a
card at one glance and never miss a choice text or a line of the commit
message.

## Decisions (operator-confirmed 2026-12-15; do not re-litigate)

1. **Full size: header bar plus two columns** (card 4a919a63): one slim bar
   on top with who, kind, states, gate, score and age in one line; below it
   the content column (title, the whole question or commit message without
   an inner scroll, choices stacked with their descriptions like the normal
   card, or the file list) and a facts column (branch, repository,
   worktree, rules, place, parent, stale and release hints, Audit). Below
   1100 px it falls back to one column. Nothing the normal card shows is
   hidden. Rejected: all facts in the right column without a bar (who and
   score leave the reading line); one stretched column (long lines, more
   scrolling).
2. **Normal card: three fixed groups in two lines** (card 768770d1): line 1
   holds avatar, name and age left, kind, states and gate in the middle,
   the score ring with fix and break right; line 2 holds the location chips
   in a fixed order (branch, repository, worktree, rules, place) left and
   Audit right; the title follows, left-aligned. On a narrow screen each
   group wraps as a whole. Rejected: one line plus details on demand
   (hides facts behind a click); centred groups (still reads as a stack).
3. **No empty score ring**: a card without a score shows no ring and no
   placeholder; the fix and break chips never sit under the ring.
4. **The commit subject shows once**: the title is the subject; the
   message body below starts after it.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗂️ A · Normal card header"]
        A1["🧩 Three groups, two lines, no empty ring"] --> A2{"🧪 Unit + E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🖥️ B · Full-size view"]
        B1["🧩 Header bar, content and facts columns"] --> B2{"🧪 Unit + E2E green at 1920, 1366, 390 px?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Normal card

- [x] The header has two rows; row 1 holds `.match-who`, the kind and
      state chips and the score group in that order, row 2 the location
      chips in the order branch, repository, worktree, rules, place, then
      Audit.
      (`tests/e2e/test_match_card_layout_e2e.py` and
      `tests/test_hub_match_card_layout.py`; 393, decision 4, moved Audit into
      the tool group of row one)
- [x] A card without a score renders no `.match-score` ring and no `-`
      placeholder.
      (`tests/test_hub_match_card_layout.py`)
- [x] No two header elements overlap: their bounding boxes are disjoint at
      1920, 1366 and 390 px.
      (`tests/e2e/test_match_card_layout_e2e.py`)
- [x] A commit card shows its subject once.
      (`tests/e2e/test_match_card_layout_e2e.py` and
      `tests/test_hub_match_card_layout.py`)

### Full-size view

- [x] `style-match.css` hides none of `.commit-message`, `.match-metrics`,
      `.match-place`, `.commit-parent`, `.match-stale`, `.match-release-hint`
      under `[data-full="true"]`.
      (`tests/e2e/test_match_card_layout_e2e.py`: every field of a commit card
      shows in full size too. In `style-match.css` the only rules that name
      `.match-stale` and `.match-release-hint` set their font and colour)
- [x] Choices render stacked, each with its description, like the normal
      card; no choice text is cut (`scrollWidth <= clientWidth` per choice).
      (`tests/e2e/test_match_card_layout_e2e.py`)
- [x] The whole commit message is visible without an inner scroll bar.
      (`tests/e2e/test_match_card_layout_e2e.py`)
- [x] At 1920 px the facts column sits right of the content column; at
      1000 px both stack in one column.
      (`tests/e2e/test_match_card_layout_e2e.py`)

### Tests

- Unit: the template test asserts the header groups, their order and the
  missing ring without a score.
- Integration: n/a: no server change.
- E2E: Chromium and Firefox at 1920, 1366 and 390 px, a decision card and a
  commit card, normal and full size: every field present, no overlap, no
  cut choice text; screenshots for the operator.
