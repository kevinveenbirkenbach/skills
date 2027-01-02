---
name: kvb-git-flow
metadata:
  cloud: false
description: >
  Declare which branch flows into which; merge along those edges locally.
---

`${CLAUDE_SKILL_DIR}/scripts/flow.py` keeps the edges of a repository in the
Orchestrator's `flows.db` (requirement 218); the operator edits them signed in
Artifacts, the host timer `kvb-orchestrator-flows.timer` applies them every 2
minutes, and a `reference-transaction` hook nudges it when a source moves.

```bash
flow.py add --repo <abs repo> --from <source> --to <target> [--json]
flow.py remove --repo <abs repo> --from <source> --to <target> [--json]
flow.py list [--json]
flow.py status [--json]
flow.py apply [--json]
```

## Rules

- Read flows only through `list --json` or `status --json`; never through
  pkgmgr's `flow.yml`, which `add` only mirrors.
- `add` refuses a duplicate, an edge onto itself and any edge closing a
  cycle (exit 2); pick another edge, never edit the database.
- `apply` merges with `git merge --no-edit --no-verify` and never pushes;
  pushing stays an operator row (`kvb-org-operator`).
- A target worktree with tracked changes, a nested repository, an unfinished
  merge or a running `kvb-org-queue` job waits until the next run.
- A conflict is aborted and raises the decision row `operator/flow-<id>`
  plus a radio call to the agent the register places in the target
  worktree: merge the source yourself and resolve it there, then the edge
  turns green on the next run.
