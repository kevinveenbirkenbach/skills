---
name: kvb-check-history
description: >
  Historical awareness: does a change undo settled work?
---

Judges the 📜 History value of the score block: a line that looks odd is often
a repair somebody made on purpose. Read-only: report, change nothing. Other
branches belong to `kvb-check-branch`.

## Measured

Both read the staged change, need the whole history and call no model:

```bash
python3 ${CLAUDE_SKILL_DIR}/../kvb-git-merge-fix/scripts/aware.py score --repo <root> --subject '<planned subject>' --json
python3 ${CLAUDE_SKILL_DIR}/scripts/history.py --repo <root>
```

1. `aware.py` gives the value. Its `history` counts a reverted or re-applied
   patch, a file added again after its deletion, a twin of a file in the
   tree, churn with a revert and a repeated subject. Pass it on unchanged as
   `--history`, with `--history-match "<sha> <why>"`; below 80 the gate asks.
2. `history.py` gives leads and no value: `undoes` names lines a fix, revert,
   security or speed commit wrote last, `restores` names lines an earlier
   commit had removed. Exit 0: none. Exit 3: read them. Exit 2: nothing was
   checked, which is never a pass.

## Judged

For the match of `aware.py` and every lead, read `git show <sha>`, its message
and the pull request or issue it names. Then answer:

1. **Reason**: which problem did that commit solve? Quote the line that says
   so. Without one the answer is `unknown`, never a guess.
2. **Still true**: can that problem still happen? Name the test, the caller or
   the setting that shows it.
3. **Kept**: does the change keep the solution in another form? Name the
   `file:line`.
4. **Decision**: did an accepted requirement, a decision record or a closed
   pull request already settle this the other way? Search `docs/` and
   `git log --grep`.

Verdict per commit:

- `settled work undone`: the problem can still happen and nothing else
  prevents it. High; critical for a security repair.
- `reason unknown`: ask the author or the operator before the commit.
- `superseded`: the reason is gone or kept elsewhere. No finding.

A moved, renamed or reformatted line is no finding while its effect stays.
Put every high or critical one through `kvb-think-dialectic`.

## Output

The 📜 value with its match, then
`| Verdict | File:line | Commit | Its reason | What the change does to it | Evidence |`,
each row `proven` (read or run) or `derived`. Say how many leads were read out
of how many. The verdict never changes the measured value: explain a wrong
match below the block, and the operator decides.
