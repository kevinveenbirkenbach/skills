# 160 - Blocked in CLI

## User Story

As the operator, I want every operator step that only runs in a real
terminal to show as a greyed Match card stamped BLOCKED IN CLI, so that I
never click a card the hub cannot run and know to run it with
`operator.py run` in my shell.

## Decisions (operator-confirmed 2026-12-01; do not re-litigate)

1. **Marker on the row**: `operator.py add` stores `terminal: true` on the
   row when `--cli` is given or the command prompts (sudo, gpg,
   `--ask-become-pass`, `-K`). A script that prompts inside, such as
   `bash cleanup.sh` calling sudo, needs `--cli`. Rejected: guessing from
   the script's content.
2. **Never run by the hub**: `runnable()` refuses a terminal row, so the
   hub runner never takes it and a release of it is refused.
3. **Greyed card**: the card stays in Match, greyed with the stamp BLOCKED
   IN CLI and the reason to run it with `operator.py run`; the show filter
   counts it under Greyed.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🖥️ A · Terminal rows"]
        A1["🏷️ operator.py add marks terminal"] --> A2["🚫 runnable refuses, card greyed"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Row

- [x] `operator.py add --cli` and a command with sudo, gpg, `-K` or
      `--ask-become-pass` store `terminal: true`; a plain command and a
      decision row do not; re-adding without the marker clears it.

### Hub

- [x] A terminal row's card has `blocked_kind` terminal and the reason
      TERMINAL_ONLY; `runnable()` is false for it.
- [x] The Match card shows the stamp BLOCKED IN CLI and counts as Greyed.

### Tests

- Unit:
  - [x] `test_operator.py`: prompting commands and `--cli` mark the row.
- Integration:
  - [x] `test_hub_match.py`: a terminal row is a greyed card the runner
        never takes; negative control without the terminal branch fails.
- E2E:
  - n/a: the stamp is the existing greyed-card path with a new key; the
    unit test drives the card data and the stamp map.
