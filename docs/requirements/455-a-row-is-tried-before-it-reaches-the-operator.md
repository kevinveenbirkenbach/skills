# 455 - A Row Is Tried Before It Reaches the Operator

## User Story

Of 861 rows between 2026-12-21 and 2026-12-23, 78 failed. Each was a click of
the operator for nothing, and many failed for a reason that could be seen
before: an old local branch, a missing tool, a changed script.

As the operator, I want a row to be tried before I see it, so that my click
does something.

## Decisions (order of the operator through EOC, 2026-12-23; do not re-litigate)

1. **What stops the agents is prevented by mechanisms**, not by rules in a text.

## Decisions of the agent (not confirmed)

1. **`operator.py add` checks before it adds**: the syntax of the command, every
   program and file it names, every pinned checksum, and that no program in it
   waits for an answer.
2. **What stands on a server is read from the server.** For a push, a merge or a
   tag the row's branch and commit are compared with the remote one, never with
   the local copy of it.
3. **A script may offer `--check`**, which only reads. When it does, `add` runs
   it and refuses the row on a failure. The check runs without the rights of the
   row, in the sandbox of the agent.
4. **A check never does the step itself**, not even a part of it.
5. **The same checks run once more after the click**, right before the row, since
   hours can lie between. A row that no longer fits stops there and says why.
6. **The hub shows failed rows per week** and per agent, with the reason as a
   word: check missed it, remote changed, right missing, program failed. A
   reason that comes back becomes a new check.
7. The duty of the agent after a failure stays as in
   [183](183-failed-rows-drop-filter-and-agent-duty.md).

## As built

- What `add` cannot try, such as a server it does not reach, is no refusal:
  the row's reason says `[not tried: ...]`.
- Decision 5, the second try after the click, is not built here: it adds a check
  to the ones that run before a row, whose order only the operator changes.
- `--check` runs in a sandbox of its own, `readonly.py`: Landlock of the Linux
  kernel without any write or TCP connection. The sandbox of the agent lets
  the agent write in its own folders.
- A row the hub adds itself is not tried, since the container of the hub holds
  no program or file of the host.
- A `gh pr merge` is compared by its `--match-head-commit` with the head the
  pull request has on GitHub.
- `operator.py failures` counts the failed rows per week and agent by word.
  Waits on Operator shows the same count of the newest four weeks in a fold
  below its rows.

## Approach

```mermaid
flowchart TD
    A1["🤖 Agent adds a row"] --> A2{"🔎 Syntax, tools, pins, server state?"}
    A2 -- "🔴 no" --> A3["↩️ Refused, reason to the agent"]
    A2 -- "🟢 yes" --> A4{"🧪 Script knows --check?"}
    A4 -- "fails" --> A3
    A4 -- "passes, or has none" --> B1["🃏 Card"]
    B1 --> B2["🔑 Click"]
    B2 --> B3{"🔎 Still true?"}
    B3 -- "no" --> B4["⛔ Stops and says why"]
    B3 -- "yes" --> B5["▶️ Runs"]
```

## Acceptance Criteria

- [x] A row with a syntax error, a missing program, a missing file or a wrong
      checksum is refused with that reason and never shows as a card
      (`tests/test_operator_trial.py`).
- [x] A push row whose remote branch moved is refused although the local copy
      still fits (`tests/test_operator_trial_server.py`).
- [x] A script with `--check` runs it once at `add`; its failure refuses the row
      (`tests/test_operator_trial_check.py`).
- [x] A check that writes a file is refused by the sandbox and the row with it
      (`tests/test_operator_trial_check.py`).
- [ ] A row that no longer fits after the click runs nothing.
- [x] The hub shows failed rows per week with their reasons
      (`tests/test_operator_failures.py`,
      `tests/e2e/test_row_failures_e2e.py`).

### Tests

- Unit: each check with its negative control; the reasons.
- Integration: `add` against a local bare repository whose branch moves.
- E2E: the count of the week on the operator page; screenshots at 1920 and 390.
