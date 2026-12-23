# In a cloud session

`CLAUDE_CODE_REMOTE=true` marks one. The commands of this skill and its
sub-skills stay the same; run them inside the checkout. What differs:

- **Looks, not a watch.** `wait` ends after nine minutes at the latest,
  whatever `--timeout` says. Exit 0 means nothing new so far: call it again
  while a check is running, else go on with your work and `poll` once before
  you finish. A look without news costs nothing.
- **Only this repository.** Another one answers `not enabled for this
  session`; say so and go on, a retry changes nothing.
- **Yours or not.** `add` says on stderr whose branch it is. `yours`: triage
  and repair. `not yours`: name what is red in your answer and stop there,
  no commit, no comment, no re-run.
- **Nothing checked is not green.** With a `nothing was checked` note, exit 20
  only says that no job is left. Many workflows skip a draft pull request, and
  marking it ready is the owner's step: run the workflow's own commands here
  and report "not checked on GitHub".
- **Not readable is not none.** Exit 3 names what GitHub refused. Report it as
  open, never as clean.
- **The radio is public.** The `kvb-org-radio` skill's `post` writes a comment
  below the pull request: only the masked line `track.py` printed and your
  verdict, nothing else of a log, and nothing at all of an alert.
- **No one answers in between.** Take the way that can be undone, write
  `cloud-agent ask --way "<way taken>" "<question>"` and go on.
- `--rules` needs the `kvb-git-hotfix` skill beside this one; without it every
  other target works and no line names a hotfix.

Your own pull request, as `add pr` and `add comments` want its number:

```bash
gh api "repos/<owner>/<repo>/pulls?state=open&head=<owner>:$(git branch --show-current)" --jq '.[].number'
```

## `wait.py`

It keeps what it saw last, so the next call with the same probes also reports
what changed between the two. `queue:` and `row:` need a store this session
may not have; it then says so and exits 3: a queued command ran at once, read
its exit code. Nobody else fetches here: run `git fetch origin <branch>`
before each look at a `ref:` of origin, or watch it with
`track.py add branch`.
