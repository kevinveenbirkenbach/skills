---
name: kvb-git-pr-create
metadata:
  cloud: true
description: >
  Open a pull request for the current branch: push handed over, Closes lines,
  labels.
---

Opening a pull request is outward-facing and needs the branch on the remote,
which only the operator pushes. Nothing is created before the operator
confirms it.

In a cloud session (`CLAUDE_CODE_REMOTE=true`) read `cloud.md` next to this file first: it replaces this page, except where it points back to it.

## Procedure

1. **Check**: the branch is committed and clean, branched from the default
   branch (`gh repo view --json defaultBranchRef`), and has no open pull
   request yet (`gh pr list --head <branch>`); the base is always the
   default branch, by `kvb-git-push` "One implementation, one PR".
2. **Assess** the branch with the `kvb-check-confidence` skill: its
   `kvb-check-score` block and residuals.
3. **Push**: hand the operator `gipsn` in the worktree through the
   `kvb-org-operator` skill, and continue once `git ls-remote --heads origin
   <branch>` shows the branch's head commit.
4. **Body**, rendered into a scratch file, never written by hand:

   ```bash
   python3 ${CLAUDE_SKILL_DIR}/scripts/body.py render --repo <worktree> --what "<text>" --why "<text>" --score "<score.py values>" --commits <base>..HEAD [--proven <line>]... [--derived <line>]... [--open <line>]... [--closes <n>]... [--footer <line>]... --out <file>
   ```

   `--score` takes the value flags of Quality's `kvb-quality-score`;
   evidence is proven (ran it) or derived (reasoned); one `--closes` per
   issue the branch fixes, each verified as the `kvb-git-issue-close` skill
   does. The repository's own `.github` template sections stay below. A
   hook refuses an agent's `gh pr create` or `gh pr edit --body*` without
   an unchanged render.
5. **Confirm** with one `AskUserQuestion`: title (Conventional Commits),
   base, state and labels. The state follows the bar of the `kvb-org-parallel`
   skill (fix confidence ≥ 90 %, break risk ≤ 5 %, tokens and velocity
   ≤ 100 %): ready at or above it, a draft with the residuals in the body
   below it. A tokens or velocity value over 100 % goes into this question with
   its cause.
6. **Create**: `gh pr create --base <default> --head <branch> --title
   "<title>" --body-file <file>`, plus `--draft` below the bar.
7. **Label** with the `kvb-git-pr-label` skill.

## Output

| PR | Base | State | Labels | Closes |
