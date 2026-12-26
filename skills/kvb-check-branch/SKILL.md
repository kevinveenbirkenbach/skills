---
name: kvb-check-branch
description: >
  Branch awareness: does a change collide with unmerged work?
---

Judges the 🌿 Branch value of the score block: somebody may already be building
the same thing, or changing the same file in another direction. Read-only:
report, merge nothing. Earlier commits belong to `kvb-check-history`.

## Measured

Run `git fetch --all --prune` first; a branch nobody fetched is not compared.
Both read the staged change and call no model:

```bash
python3 ${CLAUDE_SKILL_DIR}/../kvb-git-merge-fix/scripts/aware.py score --repo <root> --json
python3 ${CLAUDE_SKILL_DIR}/scripts/branch.py --repo <root>
```

1. `aware.py` gives the value. Its `branch` looks for the same work elsewhere:
   the same patch, a similar new file or the same lines on another branch, in
   a worktree of this host or in an open pull request. Pass it on unchanged as
   `--branch`, with `--branch-match <branch>:<path>`; below 80 the gate asks.
2. `branch.py` gives leads and no value. It merges the staged change with
   every unmerged branch of the last year on trial: `conflict` when git cannot
   merge a file, `same file` when it can. Exit 0: none. Exit 3: read them.
   Exit 2: nothing was checked, which is never a pass.

## Judged

Leave out abandoned branches and say which and why. For the match of
`aware.py`, every `conflict` and every `same file`, read both versions:

1. **Same goal**: do both solve one problem? Then only one may land: name the
   one that covers more, with the case the other misses.
2. **Same meaning after the merge**: git merges lines, not intent. Does one
   side rename, remove or redefine what the other side uses? Name both
   `file:line`.
3. **Order**: which side has to land first, and what must the second one
   change then?
4. **Owner**: who works on the branch? `kvb-org-coordinate` asks them.

Verdict per branch:

- `duplicate`: both solve the same problem. High.
- `breaks after the merge`: git merges cleanly and the result is wrong. High.
- `conflict`: git stops and a person has to decide. Medium.
- `independent`: no finding.

Put every high one through `kvb-think-dialectic`.

## Output

The 🌿 value with its match, then
`| Verdict | Branch | File:line | What collides | Who lands first | Evidence |`,
each row `proven` (read or run) or `derived`. Say how many leads were read out
of how many. The verdict never changes the measured value: explain a wrong
match below the block, and the operator decides.
