# 154 - CLI Runs Show in Match

## User Story

As the operator, I want an operator row I start in the CLI to show in Match
as queued or running, so that nobody runs it a second time from the hub.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **operator.py run marks the row**: it marks the row in the register as
   queued while `queue.py hold` waits, running while the command executes,
   with process id and start time, and clears the mark at the end.
2. **Shell hook for pasted commands**: a bash and zsh preexec hook, which
   the operator skill installs, marks a row running when exactly its
   command (whitespace normalized) is entered in its directory; the next
   prompt clears the mark.
3. **Dead marks clear**: the host runner clears a mark whose process is
   gone, after a kill or a closed terminal.
4. **Greyed with stamp**: the card is greyed with a RUNNING or QUEUED stamp
   and the note "in CLI", and cannot be released; it leaves Match when the
   row is done and returns ungreyed after a failed pasted command; a failed
   `operator.py run` keeps its old rule: the row stops and its agent is
   called to queue a corrected command. Rejected: operator.py
   run only, a pasted command stays invisible; the hook only, every shell
   would need it; releasable while running, it invites a second run.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🖥️ A · Mark"]
        A1["🏷️ operator.py run and the preexec hook mark rows"] --> A2["🧹 Host runner clears dead marks"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🃏 B · Card"]
        B1["⏳ Greyed card with stamp and note"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on a real CLI run?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Mark

- [x] `operator.py run` on a held row marks it queued, then running, and
      clears the mark when the command ends.
- [x] Pasting a row's exact command in its directory marks it running; a
      different command or directory marks nothing.
- [x] After the shell running a marked command is killed, the mark is gone
      after one host runner cycle.

### Card

- [ ] A marked row's card is greyed with the RUNNING or QUEUED stamp and
      "in CLI", and Release refuses it.
- [ ] After a failed pasted command the card is back ungreyed; a failed
      `operator.py run` stops the row and calls its agent as before
      (operator decision 2026-11-30); after a successful run the card is
      gone.

### Tests

- Unit:
  - [x] Mark and clear in operator.py run, command matching in the hook,
        dead-mark cleanup, negative control with a non-matching command.
- Integration:
  - [x] A mark in the register shows as the stamp in `/api/match`.
- E2E:
  - [ ] The stamped card at 1920 and 390 and its refused release.
