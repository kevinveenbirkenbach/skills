# Triage in a cloud session

One session, one branch, no peers, no worktree per cluster. Steps 1, 2 and 6
and the Rules of `SKILL.md` hold; these replace the others.

- **0. Whose run?** The second line of `ci_failures.py <run>` says it.
  `not yours`: name the red jobs per cluster with their failing line and
  likely cause in your answer, then stop: no commit, no comment, no re-run.
  With `behind=unknown`, `git fetch --unshallow origin` first.
- **3. Is it fixed elsewhere?** There is no register and nobody to ask. Read
  the open pull requests once; one that already carries the fix is named, not
  repeated:

  ```bash
  gh api "repos/<owner>/<repo>/pulls?state=open&per_page=100" --jq '.[] | "\(.number) \(.head.ref) \(.title)"'
  ```

- **4. Artifacts**: `cloud.md` of the `kvb-ci-artifacts` skill, also for a
  refused one.
- **5. One cluster after the other**, the one with most jobs first, on the
  branch checked out here:
  1. Reproduce it: the job's own command must fail here with the same line.
     Where it cannot run, say what is missing and prove the cause from the
     log and the code at the run's commit.
  2. Write down one root cause and try to refute it with the log, the code
     and the history. Two causes are two clusters.
  3. Fix the cause, with a test that fails without the fix. Never a retry, a
     skip or a disabled check. A proven flake gets its proof written down, no
     code.
  4. Run the reproduced command and the tests of what you touched, commit
     this cluster alone, push this branch and no other.
  5. Less than about 90 % sure: the commit stays, as it can be reverted, and
     is called a proposal in
     `cloud-agent ask --way "<commit>" "<question>"`.
  6. Post failing line, cause and commit with the `kvb-org-radio` skill's
     `post`; it is public, so nothing else of the log goes in.
- **7. Follow** the push: `track.py add pr <owner/repo> <number>`, then
  `wait <target> --interval 60 --timeout 540` as `cloud.md` of the
  `kvb-ci-observe` skill says, until exit 20 or 30; `ack` each cluster you
  fixed.

Pushing to the default branch, merging, marking ready and releasing are the
owner's steps: end with the branch and the verdict per job.
