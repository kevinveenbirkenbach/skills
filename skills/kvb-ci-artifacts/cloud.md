# Logs and artifacts in a cloud session

`ci_failures.py <RUN_ID>` works as on every host, inside the checkout and
without `--repo`. What differs:

- Its second line says whose branch the run is of. `not yours`: explain the
  failure, change nothing.
- Exit 1 with `log not readable`: GitHub refused that log. The cause of that
  job is open, not "no failure".
- `behind=unknown`: the clone is shallow. Run `git fetch --unshallow origin`,
  then the script again.
- The id of a run you do not know:

  ```bash
  gh api "repos/<owner>/<repo>/actions/runs?branch=<branch>&per_page=10" \
    --jq '.workflow_runs[] | "\(.id) \(.conclusion) \(.name) \(.head_sha[0:10])"'
  ```

## When an artifact is refused

`gh run download` fetches from a storage host outside GitHub that the
network settings may not allow; it then ends with `Forbidden`. Do not look for
a way around it, and never paste that error anywhere: its URL is signed.

Make the evidence here instead: `git worktree add --detach <dir> <run-sha>`,
run the failing step's own command from the log there, and read what it
writes. Quote that output as "reproduced here", not as the run's. When the
step cannot run here, the answer is "the log says <line>, the artifact is not
readable, so the cause is open", with
`cloud-agent ask --way "<what you concluded>" --operator access "May sessions reach the artifact storage of GitHub Actions?"`.
