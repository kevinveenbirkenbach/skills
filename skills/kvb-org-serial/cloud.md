# Packages one after another in a cloud session

Where `SKILL.md` says something else, this file counts. The one tree is your
checkout on your own branch. One subagent at a time works in it. Packages that
share no file go faster in lanes, see `cloud.md` of `kvb-org-parallel`.

1. **Order** the packages; the one the others build on goes first. Commit your
   own changes before the first one starts. `route.py resolve` of
   `kvb-org-route` gives the model and the effort; its `mode:` line does not
   count here, the packages share files.
2. **Brief** in your own words with the fields of stage 1, and with these
   limits: explore with the tools at hand where no code graph answers, change
   only the named files, commit nothing, push nothing, start no subagent, ask
   nothing, logs only in a folder outside the repository.
3. **Spawn** one subagent and touch the tree again only after its answer.
   Without a tool for subagents, as inside a subagent, you do the package
   yourself.
4. **Judge** `git add --all && git diff --cached` against the brief, which
   shows the files it added too, run the tests yourself and look at the
   negative control: the test fails without the change. A failing test that
   stands already is that test. Then the review of stage 4: without
   `kvb-think-dialectic` one fresh subagent of class `review-lens` gets the
   diff and the claim and tries to refute it. Without `kvb-check-score` the
   score is `not measured`, and the negative control and that review decide.
5. **Commit** the package on your own branch, in the form your task text asks
   for, and push it. Then `${CLAUDE_SKILL_DIR}/../kvb-org-rasci/scripts/rasci.py set
   <package> --status done`, for the package entered there before the spawn,
   and the next package starts from that commit.

Nobody answers a question. What misses the bar does not stay in the tree:
write its patch, `git add --all && git diff --cached --binary`, and its score
into your pull request as a proposal (`cloud-agent publish`), take it back with `git restore --staged
--worktree :/`, which also deletes the files it added, put the question down
with `cloud-agent ask --way 'left out' --operator risk '<question>'`, without
that tool in your last answer, and go on with the packages that do not build on
it. Pushing another branch, a merge into the base branch, a release and a
deploy belong to the operator.
