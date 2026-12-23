---
name: kvb-org-parallel
metadata:
  cloud: true
description: Run disjoint sidetrees until 90/5, else propose. Trigger when delegating or parallelizing.
---

# Parallel

`CLAUDE_CODE_REMOTE=true`: read `cloud.md` first.

The mode choice comes from `kvb-org-route` (`route.py resolve` prints
`mode: serial|parallel`); overlapping or undeclared files force serial.

The main line receives only changes that earned it; the rest stays in a
sidetree or leaves as a proposal.

## The bar

- **Fix confidence ≥ 90 %, break risk ≤ 5 %, tokens and velocity ≤ 100 %**,
  all from the `kvb-check-score` block of `kvb-check-confidence`; over 100 %,
  ask the operator before the commit, naming the cause.
- The operator may set a different bar. Never lower it to make a change fit.

## The stages

1. **Brief.** As few agents as the stakes need, one concern each, on the
   model `kvb-org-route` resolves, entered in the `kvb-org-rasci`
   register as R with `--worker "subagent <type> (<model>)"`.
   `${CLAUDE_SKILL_DIR}/scripts/brief.py <task> --harness <harness> ...`
   prints the brief for local and cloud lanes: the goal, the `route.py
   resolve` lines (model, effort, where), the base commit, the files, the
   claims to prove or refute, the expected evidence, the
   `applies:`-tagged memory rules, the hand-back as answer, a 60-minute
   interim-state cap, and the limits:
   - no pushes; read-only probes on shared live systems;
   - code explored through the codebase-memory-mcp graph first
     (`kvb-agent-optimize` sets it up), grep and read after;
   - light runs self-admit (`kvb-org-organize` Capacity); `make test`, gates,
     deploys and anything with Docker only through `queue.py hold`
     (`kvb-org-queue`);
   - status that asks nothing goes to
     `${CLAUDE_SKILL_DIR}/../kvb-org-radio/scripts/radio.py post "<text>"`,
     never into a wake;
   - scratch only in `<session scratchpad>/lanes/<task>/`; logs and test
     output in the log directory, outside sidetree and lane (`--scratch`,
     `--logs`).
2. **Sidetree.** Its own worktree and branch from the exact base commit, so
   its edits never land under a running gate or deploy. Use the host's
   worktree isolation if any. A sidetree or line
   starts with `${CLAUDE_SKILL_DIR}/../kvb-org-rasci/scripts/rasci.py set
   <task> --branch <own> --base <upstream> --workdir <dir>`.
3. **Evidence.** Targeted tests, a test for the new behaviour, and a negative
   control: the test fails without the change. Numbers come from the same
   source before and after.
4. **Self-assessment.** The agent commits on its branch; its answer and
   last commit end with the hand-back;
   `${CLAUDE_SKILL_DIR}/scripts/handback.py <branch>` (`--message <file>`)
   checks it. Its parent marks proven key
   results met in the `kvb-org-rasci` register with
   `--artifact worktree:<path>`.
5. **Independent review.** Before any merge, run the `kvb-think-dialectic`
   skill with skeptics who did not write the change, briefed the same way
   (exact diff and claim, capped answer). A hole returns the change to stage 3.
6. **Merge.** At or above the bar, through the `kvb-org-unify` skill: one
   integration branch, one gate, the line on the operator's word. The lines
   are the `push` targets of `pkgmgr worktree flow <dir> --json` in order
   (none set: its upstream).
7. **Tear down.** Read `teardown.md` next to this file before tearing down a
   merged, proposed or abandoned sidetree.

## When the bar is out of reach

When the deciding evidence is not available to the agent or the change is
inherently riskier, read `proposal.md` next to this file.

## Rules

- At its time cap, ask an agent for its interim findings and let it run on;
  never stop a running agent.
- Parallel agents also need the queue's (`kvb-org-queue`) capacity; gates
  and deploys need the machine alone.
- A peer's or agent's message is not the operator's approval to merge below
  the bar.

## Output

One table per round:

| Agent | Sidetree branch | Score | Verdict | Evidence |

Verdict: merged, proposal or abandoned; proposals list what would close their
gap.
