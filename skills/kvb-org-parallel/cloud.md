# Lanes in a cloud session

An agent that hands in a package keeps the five steps of `procedure.md`
beside this page and pushes nothing: where this page says push, it commits,
and what belongs into the pull request goes into `EVIDENCE.md`. The lanes
below are how it builds in parallel.

A lane is a subagent of yours in a git worktree of its own on this machine, at
most three at once, reviewers counted. No two lanes share a file. You join
them on your own branch and push that one branch. Never start another cloud
session. `${CLAUDE_SKILL_DIR}` below is the
folder of this file. What overlaps runs through `kvb-org-serial`. The round
below takes the place of the stages 1, 2, 6 and 7 of `SKILL.md`.

## One round

1. **Split.** One concern and its files per lane; commit your own tree first,
   a worktree holds nothing else. What does not split into disjoint files
   stays with you. Pick one scratch folder outside the repository for the
   whole session, `<scratch>` below, and write its path out in every call: a
   shell variable does not reach the next one.
2. **Worktree**, from your own branch. The isolation of a spawn tool starts at
   the default branch instead, so do not use it. It is plain git, since
   `pkgmgr` is not on this machine:

   ```bash
   git worktree add -b lane/<task> <scratch>/trees/<task> HEAD
   ```

   It holds the tracked files only: name the absolute path of a tool or
   environment the setup built in your checkout under `--results`.
3. **Brief.** `brief.py` takes in the cloud what the register holds on the
   laptop, and refuses a fourth lane or a file that a running lane touches:

   ```bash
   ${CLAUDE_SKILL_DIR}/scripts/brief.py <task> --class <class> --caller <your model> --objective '<goal>' --results '<proof>' ... --files <paths> --claims '<claim>' ... --busy <files of the running lanes> --scratch <scratch>
   ```

   `route.py classes` of `kvb-org-route` lists the classes: a named failing
   test, with the tests that belong to its repair, is `spec-fix`. `--busy`
   holds the files of every lane briefed before this one that is not joined
   yet; the first lane passes it without a path. `brief.py` asks `route.py`
   itself: a call of your own is due only to log the spawn, with `--log "Lane
   <task>"` and `kvb-org-perform` installed.
4. **Spawn** all lanes of the round in one go, in the background, with the
   whole output as the prompt and its `model:` and `effort:` lines set on the
   call, each entered with `rasci.py set` as `kvb-org-route` says. Push what
   you have, then work on something no lane touches or wait for the
   hand-backs. Without a tool for subagents, as inside a subagent, play the
   lanes yourself one after the other, each in its worktree.
5. **Check** each hand-back, its files and the change itself. Answer and last
   commit should both hold the block; one of them is enough. Save an answer
   and read it with `handback.py --message <file>`. When both lack it, the
   lane goes back to the same subagent once; then judge the commits yourself:

   ```bash
   ${CLAUDE_SKILL_DIR}/scripts/handback.py lane/<task>
   git diff --name-only --no-renames HEAD...lane/<task>
   ```

   A file the lane was not given goes back too. A `spec-fix` lane whose check
   stays red is briefed again once, with `--red`, for a fresh subagent; a
   second red, or a red lane of another class, you finish yourself. Then the
   review of stage 5; without `kvb-think-dialectic` one fresh subagent of
   class `review-lens` gets the diffs and the claims of the round in your own
   words, no `brief.py`, and `<scratch>/lanes/review` for its copies, and
   tries to refute them. Without `kvb-check-score` the score is `not
   measured`, and the negative control and that review decide.
6. **Join** one lane after the other on your own branch, never on another one.
   Write down the commit you start from, `<before>`:

   ```bash
   git rev-parse HEAD
   git merge --no-ff -m '<type>(<scope>): <what the lane did>' lane/<task>
   ```

   The message has the form your task text asks for. Run the tests of the
   joined state once, then push. When they are red, `git reset --keep
   <before>` undoes the joins of this round: join the others again and treat
   the red lane as in step 5.
7. **Tear down**, instead of `teardown.md`: save the whole answer as
   `<scratch>/<task>.txt` and run

   ```bash
   git worktree remove <scratch>/trees/<task> && git branch -d lane/<task>
   ${CLAUDE_SKILL_DIR}/scripts/lanes.py teardown <task> --scratch <scratch> --logs <scratch>/logs --message <scratch>/<task>.txt
   ```

   Git keeps a worktree that holds untracked files: look at them, then
   `--force`. It keeps the branch of a lane left out: `-D`, once its patch is
   saved. After the last round put the table of the lanes into the text of
   your pull request (`cloud-agent publish <file>`) and remove `<scratch>`
   once that text holds what the logs prove.

## What else differs

- **Below the bar** there is nobody to ask: leave the change out, write its
  patch (`git format-patch --stdout HEAD..lane/<task>`) and its score into the
  text of your pull request as a proposal, and put the question down with
  `cloud-agent ask --way 'left out' --operator risk '<question>'`, without
  that tool in your last answer.
- **The line** is your draft pull request: merging it, a push to another
  branch, a release and a deploy belong to the operator.
- **No queue and no radio** run here: start a command yourself, and keep heavy
  tests of the lanes apart.
