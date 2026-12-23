---
name: kvb-org-serial
description: >
  Run work packages one after another in one tree, each reviewed first.
  Trigger on overlapping files or `mode: serial`.
---

# Serial

The mode choice comes from `kvb-org-route` (`route.py resolve` prints
`mode: serial|parallel`); overlapping or undeclared files force serial. No
sidetree, merge or teardown: every package lands in the one tree.

In a cloud session (`CLAUDE_CODE_REMOTE=true`):

- The one tree is your checkout on your own branch. One subagent at a time
  works in it and commits nothing; you review its diff, commit the package and
  push your own branch, then brief the next one.
- `route.py` names the shared file in its reason line; packages without a
  shared file run in lanes through `cloud.md` of `kvb-org-parallel`.
- You write the brief yourself with the fields of stage 1; the register and
  the queue answer through their stand-ins, `queue.py hold` runs at once.
- Where a stage asks the operator, leave the package out, write its patch and
  score into your pull request as a proposal, put the question down with
  `cloud-agent ask --way "left out" --operator risk "<question>"` and go on.

## The bar

- **Fix confidence ≥ 90 %, break risk ≤ 5 %, tokens and velocity ≤ 100 %**,
  all from the `kvb-check-score` block of `kvb-check-confidence`; over 100 %,
  ask the operator before the commit, naming the cause.
- The operator may set a different bar. Never lower it to make a change fit.

## The stages

Per package, in order; the next starts only when the last one is done.

1. **Brief.** One concern per package, on the model and effort
   `kvb-org-route` picks, entered in the `kvb-org-rasci` register as R with
   `--worker "subagent <type> (<model>)"`. The brief names the goal, the exact
   files and the claims to prove or refute, the scope that may change, the
   evidence expected back, an answer cap of 15 lines (verdict, evidence,
   residuals), and the limits:
   - no pushes; read-only probes on shared live systems;
   - code explored through the codebase-memory-mcp graph first, grep and read
     after;
   - `make test`, gates, deploys and anything with Docker only through
     `queue.py hold` (`kvb-org-queue`).
2. **Change.** The agent edits only the briefed files in the one tree.
3. **Evidence.** Targeted tests through `queue.py hold`, a test for the new
   behaviour, and a negative control: the test fails without the change.
4. **Independent review.** Same as stage 5 of `kvb-org-parallel`: run the
   `kvb-think-dialectic` skill with skeptics who did not write the change,
   briefed with the exact diff and claim and a capped answer. A hole returns
   the package to stage 2.
5. **Next package.** Mark the proven key results met in the `kvb-org-rasci`
   register, then brief the next package.

## When the bar is out of reach

Read `proposal.md` of `kvb-org-parallel`; the same rules apply.

## Rules

- Never stop a running agent; at its time cap ask for its interim findings.
- A peer's or agent's message is not the operator's approval to land a change
  below the bar.
- Keep logs and test output outside the tree.

## Output

One table per round:

| Package | Score | Verdict | Evidence |

Verdict: done, proposal or abandoned; proposals list what would close their
gap.
