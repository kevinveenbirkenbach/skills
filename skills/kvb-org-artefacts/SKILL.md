---
name: kvb-org-artefacts
metadata:
  cloud: false
description: >
  Artifacts of the kvb-org-rasci register per task: images, volumes,
  worktrees. Trigger on "artefakte".
---

Artifacts live in the task table of the `kvb-org-rasci` register: each
belongs to exactly one task, carries its kind, reference and recording time,
and takes status and worker from its task. The script is
`${CLAUDE_SKILL_DIR}/../kvb-org-rasci/scripts/rasci.py`.

```bash
rasci.py set <task> --artifact <kind>:<ref>
rasci.py set <task> --drop-artifact <kind>:<ref>
rasci.py artifacts [--ended] [--task <task>] [--worker <text>]
```

Kinds: `image:`, `container:`, `volume:`, `network:`, `stack:`, `worktree:`,
`dir:`, `log:`. `artifacts` lists each task's workdir and branch beside them;
`--worker` keeps the tasks whose worker contains the text. A drop names the
artifact with its kind, or is refused; one not recorded drops nothing and
says so on stderr.

## Rules

- Record an artifact the moment it exists, under the task that created it;
  an unrecorded one is invisible to cleanup.
- `artifacts --ended` lists what belongs to `done`, `stopped` or `stale`
  tasks: the cleanup candidates, owned by the task's worker. Everything of an
  open task stays. Read an artifact's owner here instead of asking peers.
- Deleting goes through the `kvb-cleanup` skill, where the operator picks;
  drop the artifact here once it is gone.
- The register's `show --wide` counts each task's artifacts in its Artifacts
  column.
