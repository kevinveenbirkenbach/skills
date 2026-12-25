# 434 - GitHub Runs the Push Checks

## User Story

A fix is done at noon, but its push check stands in line behind nine other
jobs of the laptop. A runner at GitHub is idle and does the same check in a
few minutes. The laptop reads the signed result, and the fix is up before the
old line has moved.

As the operator, I want GitHub to run the script checks of a push, so that
the laptop keeps its memory for the work only it can do.

Measured over 24 hours until 2026-12-22: 188 push reviews took 117
gigabyte-hours, three quarters of the memory all queued jobs took, and waited
36 hours. 943 test runs took 38 gigabyte-hours and waited 71 hours.

## Decisions (operator-confirmed 2026-12-22 with card `23cc6df72893c65c`; do not re-litigate)

1. **Only scripts move**: the lenses `quality`, `security`, `principles` and
   `waivers` of `kvb-code-review` may run at GitHub. The reading reviewers,
   the skeptics, the stamp, the tie between tree and push, and the passkey
   stay on the laptop.
2. **The leak scan comes first**: before anything goes up, the laptop scans
   the whole range for secrets, as today. A find stops the upload.
3. **A branch only for the check**: the commit's signature also covers the
   upload to `check/<tree>`, so the operator signs no extra time. The push
   that follows removes that branch, and an upload removes those older than
   seven days. The code is public there before the review is done; that is the
   price of this requirement. Rejected: the branch of the pull request, where
   people and bots would read a commit nobody has reviewed.
4. **The branch never picks its judge**: the pushed branch only calls the
   check workflow of the default branch. That workflow takes its scripts from
   the same commit of the default branch and its tools at fixed versions with
   their hashes. It reads the pushed files and runs none of them. The job that
   reads has no right to sign; a second job signs what the first one wrote.
5. **The laptop checks the signature against fixed values**: the repository,
   the workflow file, its commit on the default branch, the exact tree, a push
   by the owner, a runner hosted by GitHub. A result of a pull request or a
   fork never counts.
6. **Every doubt goes back to the laptop**: no job, a job without a result
   after 30 minutes, no signature, one older than a day, one value of
   decision 5 that differs, or no answer from GitHub means the laptop runs the
   check as today. Nothing counts as passed because something is missing.
7. **A change of the judge stays at home**: a tree that changes the workflow,
   the versions of the tools or the review scripts is checked on the laptop.
8. **Compare before trust**: the first ten pushes are checked in both places
   and the laptop's verdict counts. GitHub's result counts after ten equal
   verdicts in a row; one difference starts the count again and is a finding.
9. **Own public repositories first**: skills, then the others of the own
   account. Minutes and signatures are free there and the runners are idle.
   Repositories of the organisation stay out, because their runners are full,
   and private ones, because GitHub signs there only in a paid plan.
10. **Tests follow as the second step**: when step one counts, the test gate
    accepts the green test job of exactly this commit under the same rules.
    Reviewers that read in the cloud get a requirement of their own.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 This requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["☁️ A · Check at GitHub"]
        A1["🔑 Leak scan on the laptop"] --> A2["⬆️ Upload to the check branch"]
        A2 --> A3["🔎 Job of the default branch reads the tree"]
        A3 --> A4["🖋️ Second job signs the result"]
    end
    A4 --> B1
    subgraph B["💻 B · Verdict on the laptop"]
        B1{"🧾 Signature and every fixed value right?"}
        B1 -- "🔴 no" --> B2["🛡️ Laptop checks as today"]
        B1 -- "🟢 yes" --> B3["🗃️ Findings go into the review memory"]
        B2 --> B4["👓 Readers, stamp, push row as today"]
        B3 --> B4
        B4 --> B5{"🧪 Tests green, ten equal verdicts?"}
        B5 -- "🔴 no: fix" --> A1
    end
    B5 -- "🟢 yes" --> BF{"💬 Operator feedback?"}
    BF -- "✏️ changes" --> A1
    BF -- "👍 fits" --> D1["🏁 Tests as step two, hand-over"]
```

## Acceptance Criteria

### Upload

- [ ] A range with a planted secret is never uploaded; the row says which file
      holds it, without the value.
- [ ] The commit card names the upload and its branch before the operator
      signs, and one signature covers both.
- [ ] After the push the check branch is gone; one older than seven days is
      gone after the next upload.

### Judge

- [ ] A branch that changes its own copy of the check workflow, the pinned
      versions or a review script gets no result that counts, and the laptop
      checks it.
- [ ] A file of the pushed tree that would write a marker when run leaves no
      marker in the job.
- [ ] The job that reads the tree has no permission to sign or to write.

### Verdict

- [ ] A valid result fills the four script lenses, and `review.py run` starts
      no local process for them.
- [ ] A finding in the result shows in the verdict like a local one and blocks
      the stamp in the same way.
- [ ] Each of these alone makes the laptop check: another repository, another
      workflow file, another workflow commit, another tree, another person, a
      pull request, a self-hosted runner, a result older than a day, a changed
      result file, no result after 30 minutes, GitHub not reachable.
- [ ] During the first ten pushes `review.py verdict` names both verdicts,
      and a difference is listed with lens and file.

### Effect

- [ ] Over 24 hours after the switch, push reviews of the own repositories
      take at most a quarter of the memory they took before, measured with the
      same script on `queue-history.jsonl`.

### Tests

- [ ] Unit: `tests/test_review_remote.py`: one negative control for each value
      of decision 5 and each case of decision 6, with a stand-in for `gh`.
- [ ] Integration: `review.py run` with a stand-in result writes the same
      memory as a local run of the same findings.
- [ ] E2E: one real push of the skills repository, with the links to the job,
      its signature and the stamp in the pull request.
