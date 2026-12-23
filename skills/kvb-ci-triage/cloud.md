# Triage in a cloud session

One session, one branch, no peers, no worktree per cluster. Steps 1 and 2 of
`SKILL.md` hold, the others are replaced. Of its Rules, a verdict names the
commit instead of sidetree and funnel, a failure reproduced here stands for a
refused artifact, and grep does where there is no graph tool.

- **0. Which run, and whose?** Ask the `kvb-ci-observe` skill's `track.py`
  first (`add pr <owner/repo> <number>`, then `poll`): it says whose branch it
  is, names each red run by its id and prints the fingerprints you ack in step
  7. Then `ci_failures.py <run>` saves the logs. `not yours`: name the red jobs
  with line and likely cause in your answer and whether a newer run of that
  branch is green, then stop: no commit, no comment, no re-run. When `behind`
  is not 0, `cloud.md` of the `kvb-ci-artifacts` skill and `stale-run.md` come
  first.
- **1 and 2.** A line names only the last error of a job. Read every saved log
  to its end: one job can hold several clusters.
- **3. Is it fixed elsewhere?** Nobody to ask, no register. Read the open pull
  requests once; one that already carries the fix is named, not repeated:

  ```bash
  gh api "repos/<owner>/<repo>/pulls?state=open&per_page=100" --jq '.[] | "\(.number) \(.head.ref) \(.title)"'
  ```

- **4. Artifacts**: `cloud.md` of the `kvb-ci-artifacts` skill.
- **5 and 6. One cluster after the other**, the one with most jobs first, a
  timeout like any other, on the branch checked out here:
  1. Reproduce it: the failing test must fail here with the same line. Where
     it cannot run, say what is missing and prove the cause from the log and
     the code at the run's commit.
  2. Write down one root cause and try to refute it with the log, the code
     and the history.
  3. Fix the cause. The red test itself proves the fix; add one where it
     misses a case you found. Never a retry, a skip or a disabled check. A
     proven flake gets its proof written down, no code.
  4. Run that test and those of what you touched, commit this cluster alone.
  5. Less than about 90 % sure: the commit stays, as it can be reverted, and
     is called a proposal in `cloud-agent ask --way "<commit>" "<question>"`.
- **7. Push once** all clusters are done, this branch and no other, and
  follow: `add pr` again, then `wait <target> --interval 60 --timeout 540`.
  Exit 10 is a new cluster, back to step 1. Exit 30 with
  `rest: run <id> is green`: `ack` the lines you fixed and post line, cause
  and commit by radio as `cloud.md` of the `kvb-ci-observe` skill says. Still
  `is red` with an old line: that fix did not work, back to step 5.

Pushing to the default branch, merging, marking ready and releasing are the
owner's steps: end with the branch and the verdict per job.
