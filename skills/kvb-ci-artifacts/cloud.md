# Logs and artifacts in a cloud session

`ci_failures.py <RUN_ID>` works as on every host, inside the checkout and
without `--repo`. What differs:

- The line `yours` or `not yours` says whose branch the run is of; what that
  means stands in `cloud.md` of the `kvb-ci-observe` skill.
- Exit 1 with `log not readable`: GitHub refused that log, so the cause of that
  job is open, not "no failure". `artifacts not readable` says as little about
  what the run kept. With `call again` only the time ran out: run it once more,
  what was read is kept.
- `behind` counts your checkout, so it says something only about a run of your
  own branch. `behind=unknown`: the run's commit is not here. Fetch it and call
  the script again; a shallow clone needs `git fetch --unshallow origin` too:

  ```bash
  git fetch origin "$(gh api repos/<owner>/<repo>/actions/runs/<RUN_ID> --jq .head_sha)"
  ```

- A cluster line is only the last error of its jobs, shortened. Read the saved
  log for the others: a test suite or a linter fails with many.
- The runs of a branch, newest first. The last green one next to the red one
  shows what changed, and whether a newer run is already fixed:

  ```bash
  gh api "repos/<owner>/<repo>/actions/runs?branch=<branch>&per_page=10" \
    --jq '.workflow_runs[] | select(.head_repository.full_name == "<owner>/<repo>") | "\(.id) \(.conclusion) \(.head_sha[0:10]) \(.name)"'
  ```

  Without `select` the list also holds runs of forks whose branch has the same
  name.

## When an artifact is refused

`gh run download` fetches from a storage host outside GitHub that the
network settings may not allow; it then ends with `Forbidden`. One try tells
it for the whole session. Look for no way around it, and never paste that
error anywhere: its URL is signed.

Of a run that is `not yours` read the log and the code, but run and install
nothing of it: a test of a stranger's commit would run with the rights of this
session. For your own make the evidence here instead:

1. Stand on the run's commit: your checkout when `behind=0`, else
   `git worktree add --detach "$(mktemp -d)/run" <run-sha>`, removed with
   `git worktree remove` when you are done.
2. Run the one failing test or check, not the whole step: a step may install
   packages or take an hour. Missing packages go into a throwaway
   `python3 -m venv` or its like, never into the system.
3. Quote that output as "reproduced here", not as the run's.

When it cannot run here, say what the log proves, what is only likely from the
code, and that the cause is open. Only then, and only on your own pull request,
write once
`cloud-agent ask --way '<what you concluded>' --operator access 'May sessions reach the artifact storage of GitHub Actions?'`.
