---
name: kvb-git-pr-merge
description: >
  Gate every PR merge: every check green, threads resolved,
  comments answered. Run before any merge step or row.
---

`${CLAUDE_SKILL_DIR}/scripts/merge_gate.py` decides whether a pull request
may merge; the merge itself stays the operator's.

```bash
merge_gate.py gate <owner/repo> <number> [--side <login> ...] [--json]
```

Exit 0 only when every check on the head commit is green, required or not
(a skipped one passes only outside the required set), every context the
base branch requires has reported on the head commit (a missing one is
open), GitHub's `mergeStateStatus` is `CLEAN` or `HAS_HOOKS` (`UNSTABLE`,
`DIRTY`, `BEHIND`, `BLOCKED` and `UNKNOWN` hold the merge, so an
unprotected branch never lets a red check through), every review thread is
resolved, and every top-level
comment and review body from CodeRabbit, code scanning or code quality bots
and people has a later comment or review from the PR's side (its author and
each `--side` login) that links the item (its URL or `#anchor`) or quotes one
of its lines in a `>` quote line. A post that starts with `🤖 Agent` answers
nothing. Exit 1 prints one line per open item: kind, author or check, link,
first line.

## Open items

Each gets the verdict flow of `kvb-ci-tend-prs`: fix and link the commit,
reply with the evidence why not, or open an issue for out-of-scope; a
disputed one goes through `kvb-think-dialectic` first. A reply to a comment
or review body opens with the item's link or a `>` quote of the line it
answers. Then run the gate again.

## Merge

Green: a Merge card (`kvb-ci-tend-prs`) or an operator row of
`kvb-org-operator` whose `--command` names the pull request as a URL or as
`gh pr merge <number> --repo <owner/repo>`. No agent merges; never
`gh pr merge --auto`. The pre-bash hook refuses `operator.py add` of a
`gh pr merge` row while the gate fails.
