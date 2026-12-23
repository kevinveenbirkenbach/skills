# In a cloud session

`CLAUDE_CODE_REMOTE=true` marks one. Run the commands of this skill and its
sub-skills inside the checkout. What differs:

- **Looks, not a watch.** `wait` cuts longer times to a look every four
  minutes and ends after nine; raise the time limit of your shell tool above
  that or run it in the background. Exit 0 means nothing new so far: call it
  again while a check is going, else go on with your work. A look without news
  costs nothing.
- **The first `poll` is the baseline.** What it prints was red before you came,
  what a later one prints is new.
- **Yours or not.** For a run, branch or pull request `add` says it on stderr;
  yours is only the branch checked out here. `not yours`: name in your answer
  what is red, its likely cause and whether a newer run of that branch is
  green, then ack it. No commit, no comment, no radio, no question to the
  owner, no re-run.
- **Only `rest: run <id> is green` means green.** Exit 20 says that every run
  ended and every line is acked, and an acked line stays quiet on the next
  commit too. So ack your own line once the run of your fix is green; until
  then exit 30 is right. After each push `add` the target again: one that has
  ended is not asked anew.
- **Nothing checked is not green.** Many workflows skip a draft pull request,
  and marking it ready is the owner's step: run the workflow's own commands
  here and report "not checked on GitHub".
- **Not readable is not none.** Exit 3 names what was refused. Report it as
  open and do not wait on it: a retry changes nothing. Another repository than
  the session's is always refused.
- **The radio is public.** `post "<text>"` of the script in the
  `kvb-org-radio` skill writes a comment below your pull request, at once.
  Take the line `track.py` printed; where its `<n>` says too little, the same
  line of the log after you read it for secrets, hosts and names. Nothing of
  an alert, ever.
- **No one answers in between.** Take the way that can be undone, write
  `cloud-agent ask --way "<way taken>" "<question>"` and go on.
- `--rules` needs the `kvb-git-hotfix` skill beside this one.

**Done for now** is: a last `poll` without news, your own runs green, every
line acked. A branch, an issue list, alerts, comments or a log never end by
themselves; say until when you looked.

The number of your own pull request:

```bash
gh api "repos/<owner>/<repo>/pulls?state=open&head=<owner>:$(git branch --show-current)" --jq '.[].number'
```

## `wait.py`

It keeps what it saw last, so the next call with the same probes also reports
what changed between the two. `log:` prints a count; read the matching lines
yourself. `queue:` and `row:` need a store this session may not have; it then
says so and exits 3: a queued command ran at once, read its exit code. Nobody
else fetches here: run `git fetch origin <branch>` before each look at a
`ref:` of origin, or watch it with `track.py add branch`.
