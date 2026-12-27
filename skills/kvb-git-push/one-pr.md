# One implementation, one PR

1. A change that needs an open PR, fixes what it introduced, or touches its
   domain and files is committed onto that PR's head branch.
2. A separate `fix/*` branch and PR to the default branch only when the
   change builds and deploys alone on it.
3. A PR whose base is not the default branch (stacked on another PR branch)
   is forbidden.
4. Review comments are fixed in the PR itself, answered with the fixing
   commit's sha; never in a follow-up PR.

Before a branch or PR: list the open PRs of the repository that touch the
same files. The pre-Bash hook (`scripts/branch_rule.py`) checks push rows
and `gh pr create`: a stacked base is refused; a new branch whose files an
open PR touches is refused unless the row's reason says `deploys alone:
<why>`; without GitHub it asks.
