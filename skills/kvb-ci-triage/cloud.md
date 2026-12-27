# Triage in a cloud session

One session, one branch, no peers, no worktree per cluster. Steps 1 and 2 of
`SKILL.md` hold, the others and `funnel.md` are replaced. Of its Rules, a
verdict names the commit instead of sidetree and funnel, a failure reproduced
here stands for a refused artifact, and grep does where there is no graph tool.

- **0. Which run, and whose?** Read `cloud.md` of the `kvb-ci-observe` skill
  and ask its `scripts/track.py` first: `add pr <owner/repo> <number>` prints a target
  id and whose branch it is, `poll <target>` names each red run and prints the
  fingerprints you ack in step 7. `not yours`: do what that file says and
  stop. Then `ci_failures.py <run>` saves the logs. When `behind` is not 0,
  `cloud.md` of the `kvb-ci-artifacts` skill and `stale-run.md` come first.
- **1 and 2.** A line names only the last error of a job. Read every saved log
  to its end: one job can hold several clusters.
- **3. Is it fixed elsewhere?** Nobody to ask, no register. Read the open pull
  requests once; one from this repository whose diff carries the fix is named,
  not repeated. A title proves nothing:

  ```bash
  gh api "repos/<owner>/<repo>/pulls?state=open&per_page=100" --jq '.[] | {number, repo: .head.repo.full_name, branch: .head.ref, title}'
  ```

- **4. Artifacts**: `cloud.md` of the `kvb-ci-artifacts` skill.
- **5 and 6. One cluster after the other**, the one with most jobs first, a
  timeout like any other, on the branch checked out here:
  1. Reproduce it: the failing test must fail here with the same line. Where
     it cannot run, say what is missing and prove the cause from the log and
     the code at the run's commit.
  2. Write down one root cause and try to refute it with the log, the code
     and the history. Test and code disagree: the message of the commit that
     broke it says which was meant to change; when it names no change of
     behaviour, the code is wrong.
  3. Fix the cause. The red test itself proves the fix; add one where it
     misses a case you found. Never a retry, a skip or a disabled check. A
     proven flake gets its proof written down, no code.
  4. Run that test and those of what you touched, commit this cluster alone.
  5. Less than about 90 % sure: the commit stays, as it can be reverted, and
     is called a proposal in `cloud-agent ask --way '<commit>' '<question>'`.
- **7. Push once** all clusters are done, this branch and no other, and
  follow: `add pr` again, then `wait <target> --interval 60 --timeout 540`.
  Exit 10 is a new cluster, back to step 1. Exit 30 with every run named green:
  `ack` the lines you fixed and write one comment per cluster, as `cloud.md` of
  `kvb-ci-observe` says: `cloud-agent publish <file> --comment`. Still `is red`
  with an old line: that fix did not work, back to step 5.

Pushing to the default branch, merging, marking ready and releasing are the
owner's steps: end with the branch and the verdict per job.
