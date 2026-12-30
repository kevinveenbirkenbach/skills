---
name: kvb-git-gc
metadata:
  cloud: false
description: >
  Remove merged branches and worktrees. Trigger on "branches aufräumen",
  "worktrees aufräumen".
---

`pkgmgr gc` runs the worktree cleanup and the branch cleanup in one pass: a
merged worktree goes together with its local and remote branches, a pushed
but unmerged clean worktree goes while its branch stays, and a merged branch
without a worktree goes. This skill adds only the agent discipline: run the
steps of the `kvb-git-branch-cleanup` skill
(`${CLAUDE_SKILL_DIR}/../kvb-git-branch-cleanup/SKILL.md`, with its
`apply.md` and `unmerged.md`) with these changes.

## Changes

- **Claim**: `work/gc-<repo>`, or `work/gc-all` for every repository. The
  apply takes stacks down with their volumes, so the chair's grant comes
  first.
- **Dry run**: `pkgmgr gc --json --sizes --min-age 24 --merged-into <line>`,
  `--all` only on the operator's word, output to `<logs>/gc-<N>.json`
  (`<logs>`: what `${CLAUDE_SKILL_DIR}/../kvb-org-organize/scripts/councilroot.py logs`
  prints).
- **Worktree items**: the hook, sandbox and EBUSY rules of the
  `kvb-git-worktree-cleanup` skill hold for every item with a worktree.
- **Apply**: `pkgmgr gc --apply --json --branch <name or path>`, one
  `--branch` per picked item, `| tee <logs>/gc-apply-<N>.json`, handed to the
  operator from an agent sandbox.

## Sidetree clones

Clones (`git clone --shared`) are no worktrees, so `pkgmgr gc` misses them.
`${CLAUDE_SKILL_DIR}/scripts/sweep.py` proposes those that may go: HEAD in a
line, `git status --porcelain` empty (untracked files included), no
`objects/info/alternates` file under the roots pointing into it, last commit
older than the TTL. Its `--config <file>` is a JSON object with `ttl_days`,
`roots` and `lines`; without one of them it refuses, there is no default.

- `sweep.py scan --config <file>` lists the candidates and why each other
  clone stays.
- `sweep.py card --config <file>` adds one decision card listing each clone
  with its size, line and last commit date; no candidate, no card. Nothing is
  deleted before the pick.
- On the pick, run the card's command, `sweep.py delete --config <file>
  <path> ...`: it rescans and removes exactly those clones, or none when one
  no longer qualifies.
