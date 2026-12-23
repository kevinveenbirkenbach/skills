# Lanes in a cloud session

A lane is a subagent of yours in a git worktree of its own on this machine, at
most three at once, reviewers counted. No two lanes share a file. You join
them on your own branch and push that one branch. Never start another cloud
session, `cloud_round.sh` refuses it. What overlaps runs through
`kvb-org-serial`.

## One round

1. **Split.** One concern and its files per lane; commit your own tree first,
   a worktree holds nothing else. What does not split into disjoint files
   stays with you. Pick one scratch folder outside the repository for the
   whole session, `<scratch>` below, and write its path out in every call: a
   shell variable does not reach the next one.
2. **Worktree**, from your own branch. The isolation of a spawn tool starts at
   the default branch instead, so do not use it:

   ```bash
   git worktree add -b lane/<task> <scratch>/trees/<task> HEAD
   ```

   It holds the tracked files only: name the absolute path of a tool or
   environment the setup built in your checkout under `--results`.
3. **Brief.** `brief.py` takes in the cloud what the register holds on the
   laptop, and refuses a fourth lane or a file that a running lane touches:

   ```bash
   ${CLAUDE_SKILL_DIR}/scripts/brief.py <task> --class <class> --caller <your model> --objective "<goal>" --results "<proof>" ... --files <paths> --claims "<claim>" ... --busy <files of the running lanes> --scratch <scratch>
   ```

   `route.py classes` of `kvb-org-route` lists the classes.
4. **Spawn** all lanes of the round in one go, in the background, with the
   whole output as the prompt and its `model:` and `effort:` lines set on the
   call. Then work on something no lane touches, or end the turn: the
   hand-back wakes you.
5. **Check** each hand-back, its files and the change itself. An answer without
   a block goes back to the same subagent once; then judge the commits
   yourself:

   ```bash
   ${CLAUDE_SKILL_DIR}/scripts/handback.py lane/<task>
   git diff --stat HEAD...lane/<task>
   ```

   A file no lane was given goes back too. Then the review of stage 5.
6. **Join** one lane after the other on your own branch, never on another one:

   ```bash
   git merge --no-ff -m "<type>(<scope>): <what the lane did>" lane/<task>
   ```

   Run the tests of the joined state once, and push. A red one is undone
   before the push with `git reset --keep ORIG_HEAD` and goes back to its lane.
7. **Tear down**, instead of `teardown.md`: save the hand-back as
   `<scratch>/<task>.txt` and run

   ```bash
   git worktree remove <scratch>/trees/<task> && git branch -d lane/<task>
   ${CLAUDE_SKILL_DIR}/scripts/lanes.py teardown <task> --scratch <scratch> --logs <scratch>/logs --message <scratch>/<task>.txt
   ```

   Git keeps a worktree that holds untracked files: look at them, then
   `--force`.

## What else differs

- **Below the bar** there is nobody to ask: leave the change out, keep its
  patch (`git format-patch --stdout HEAD..lane/<task>`) in the notes of your
  handover, name it as a proposal in your pull request, and put the question
  down with `cloud-agent ask --way "left out" --operator risk "<question>"`.
- **The line** is your draft pull request: merging it, a push to another
  branch, a release and a deploy belong to the operator.
- **Register and radio** answer through their stand-ins; `queue.py hold` runs
  the command at once, so keep heavy tests of the lanes apart yourself.
