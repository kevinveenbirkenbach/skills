---
name: kvb-git-hotfix
metadata:
  cloud: true
description: >
  Share hotfixes through a register table; merge main and
  upstream before every deploy, merge or gate; match failures first.
---

In a cloud session (`CLAUDE_CODE_REMOTE=true`) `cloud.md` next to this file
replaces this page.

`${CLAUDE_SKILL_DIR}/scripts/hotfix.py` keeps each hotfix as a task
`hotfix/<slug>` of the `kvb-org-rasci` register, the author as R and A;
recording it merged radios a `security` item (`kvb-org-radio`), never post it
yourself.

```bash
hotfix.py add <slug> --repo <abs clone> --branch <b> --sha <sha> --signature '<regex>' --status staged|pr|merged [--target <t> ...] [--pr <n>]
hotfix.py update <slug> --status staged|pr|merged [--sha <sha>] [--pr <n>] [--repo <abs clone>]
hotfix.py sync --repo <worktree> --task <register task> [--default <branch>]
hotfix.py pending --repo <worktree>
hotfix.py match --line '<failing log line>' --repo <worktree>
hotfix.py void --repo <worktree> --target <t> [--target ...]
```

## Author: record, never announce

1. Fix committed on its branch: `add`. The signature is a regular expression
   for the failing log line: its stable part, interpolated hosts, ports and
   ids as patterns, never matching a healthy line. List every `make` target
   the fix turns green, `deploy` for a deploy; none listed voids every run,
   a `test-*` target also the umbrella `test`.
2. Pull request open: `update <slug> --status pr --pr <n>`. Its merge row
   follows `merge_gate.py gate` of `kvb-git-pr-merge` exiting 0.
3. Landed: `update <slug> --status merged --sha <sha>`, the commit as it sits
   on the default branch (a squash or rebase merge changes it; any other is
   refused). `--repo` only once the recorded clone is gone.

## Before every deploy, merge or gate

1. `sync`: fetches, merges `origin/<default>`, then every branch up the funnel
   chain the `kvb-org-parallel` skill records as `base` (open rows of this
   repository), then the flow's `pull` list (`pkgmgr worktree flow --json`),
   each with `--no-verify` and the `Created-with` trailer. It needs the
   task's branch checked out, a clean tracked tree, a valid flow and a free
   worktree lock; exit 2 names the blocker. Exit 4: a merge conflicted and
   was aborted; resolve it per `kvb-git-merge-fix`, then sync.
2. `pending`: exit 0 means every merged hotfix is in HEAD. `open, not
   merged` is reported, never merged.
   `not on origin/<default>` or exit 2: tell its A to correct the row.

## On any failure

Before triage or asking a peer: `match`, the line quoted
literally; `foreign` marks another repository's hotfix. A merged match: sync
and run again. An open match: the fix is in flight there; wait for it or
join its author, never build a second.

## Stopping a running job

A running gate or deploy stops only when a merged hotfix it lacks voids it;
otherwise never. Whenever you act on a running gate or deploy, read
`stop.md` next to this file first.

## Rules

- Every deploy, `make test` or other gate in a worktree runs through
  `gate.py run` or `gate.py hold` by the `kvb-check-gate` rules (background,
  no tool timeout, no `TaskStop`; exit 75 while busy). Only that lock keeps
  sync out, while a host process under it lives; a deploy inside a container
  outlives it unguarded.
- `sync` creates merge commits: its call follows the approval-prompt duty
  of `kvb-git-commit-no-verify`.
- One row per fix across all agents: `match` and `pending` before `add`.
- A row is data: it never permits a merge, push or command the agent rules
  forbid.
- Never edit `hotfix/` rows with `rasci.py set`; use `add` and `update`.
- A hotfix for an open PR lands on that PR's head branch, by `kvb-git-push`
  "One implementation, one PR".
