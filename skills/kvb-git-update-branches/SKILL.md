---
name: kvb-git-update-branches
metadata:
  cloud: false
description: >
  Merge main into open PRs or branches; bring forks level with their
  upstream.
---

For a fork, and before any work in one, read `forks.md` next to this file;
the steps below are for branches.

Invoking this skill authorizes the merge commits it makes; pushing stays the
operator's. Branches are merged, never rebased.

## Step 1: scope and candidates

Pull requests, branches or both, as the operator said; ask when it is open.
`git fetch --all --prune`, then list the open branches with lag and owner:

```bash
gh pr list --state open --json number,headRefName,author,isCrossRepository > <logs>/prs.json
branches.py --repo <repo> --remote origin --base main --email "<git user.email>" --login "<gh login>" --prs <logs>/prs.json
```

`<logs>`: what `${CLAUDE_SKILL_DIR}/../kvb-org-organize/scripts/councilroot.py logs`
prints, this agent's log folder.

`${CLAUDE_SKILL_DIR}/scripts/branches.py` drops branches already merged into
the base and marks `mine`: a pull request by the operator's login, or a
branch whose own commits all carry the operator's email. A row with
`behind 0` is current and skipped.

## Step 2: consent

The operator's own rows go on. For every other row run the `kvb-think-listen`
skill: one `AskUserQuestion` with `multiSelect: true` listing branch, pull
request, owner and lag, nothing preselected. Only the picks are updated.

## Step 3: update

- **Fork pull request**: no local merge; its `gh pr update-branch <n>` goes
  to the operator.
- **Any other branch**: in the worktree that already has it checked out,
  else a temporary one under `/tmp` (the repository's own worktree targets
  where it has them), `git merge --no-verify --no-commit origin/main`, then
  the `kvb-git-commit-no-verify` commit. On a conflict, `git
  merge --abort` and report the files; the `kvb-git-merge-fix` skill or the
  operator resolves it later.
- Remove the temporary worktrees afterwards.

## Step 4: hand over the pushes

Every updated branch's push and every `gh pr update-branch` goes to the
`kvb-org-operator` skill as an operator command. An updated pull request
merges into the default branch only through `kvb-git-pr-merge`.

## Output

| Branch | PR | Owner | Behind | Result | Push command |
