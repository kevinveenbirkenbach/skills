---
name: kvb-git-pr-merge
metadata:
  cloud: false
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
open), its workflow runs ended well and one passed (a run that never started
leaves no check), GitHub's `mergeStateStatus` is `CLEAN` or `HAS_HOOKS`, or
`BLOCKED` by nothing but the lock that lets only the operator change the
default branch (any other state holds the merge, so an unprotected branch
never lets a red check through), every review thread is resolved, and every
top-level
comment and review body from CodeRabbit, code scanning or code quality bots
and people has a later comment or review from the PR's side (its author and
each `--side` login) that links the item (its URL or `#anchor`) or quotes one
of its lines in a `>` quote line. A post that starts with `🤖 Agent` answers
nothing. A scan that the review here left to GitHub has to be judged here
first (`run.md` of `kvb-code-review`), and none of its findings may be
confirmed. Exit 1 prints one line per open item: kind, author or check, link,
first line.

## Open items

Each gets the verdict flow of `kvb-ci-tend-prs`: fix and link the commit,
reply with the evidence why not, or open an issue for out-of-scope; a
disputed one goes through `kvb-think-dialectic` first. A reply to a comment
or review body opens with the item's link or a `>` quote of the line it
answers. Then run the gate again.

## Merge

Green: a Merge card (`kvb-ci-tend-prs`) or an operator row of
`kvb-org-operator` with this `--command`, `--admin` only where the lock
blocks, since it overrides every rule:

```bash
gh pr merge <number> --repo <owner/repo> --merge [--admin] --match-head-commit <gated commit>
```

No agent merges; never `gh pr merge --auto`. The pre-bash hook refuses
`operator.py add` of a merge while the gate fails, without that commit, or
written so that it cannot read it. It catches slips, not a call somebody hides
on purpose: the operator reads each row. It does not look into script files: such a
script runs `merge_gate.py gate` itself.

Several pull requests of one round get one card with a tick each: send what
`merge_round.py card ENTRIES` prints (its head names the fields) as one
`decision_request`. A tick runs the installed `merge_round.py merge`, which
asks the gate again and merges only the commit and into the branch the card
showed. Never mark a
draft ready before: the tick does it.

## Proven early

`merge_routine.py look [owner/repo ...]` finds the pull requests whose change
already ran in a passed job of the head commit, also while other checks run or
are red for another cause; without a repository it takes those `kvb-ci-tend`
registered. It writes nothing. When a call says a round has a card, do exactly
what its text says: send the named file unchanged, record the decision id. The
rules, the `Proof:` line of a pull request and the tick are in
[routine.md](routine.md).
