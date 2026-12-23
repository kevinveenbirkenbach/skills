# Tuning in a cloud session

Nobody sets limits here and nobody stops the loop, so it carries its own end.
Every rule of `SKILL.md` stays, above all what is forbidden, except where a
point below replaces it.

## At most three rounds

A round is one candidate: measure, change, run the tests, measure again. Stop
after the third round, and earlier after a round that gains less than five
percent:

`gain = (before - after) / before`, of the whole run the task names, never of
the step alone.

A round below five percent is taken back: a gain nobody can tell from noise
pays for no change. So is one that keeps a test red, it gained nothing. Its row
stays in the table. These five percent replace the 10 s floor.

## Numbers of this machine

A log of the CI or of another machine says where to look; it is never a
"before". Take both numbers here, with the same command, state and input, while
nothing else runs, no subagent either. `$command` is the run, `$numbers` a file
outside the repository, one per measurement; what comes out is the median of
five runs, or the reason why there is none:

```bash
TIMEFORMAT=%R
: > "${numbers:?}"
for run in 1 2 3 4 5; do
  { time bash -c "${command:?}" > "$numbers.log" 2>&1; } 2>> "$numbers" || { echo "run $run failed: read $numbers.log" >&2; exit 1; }
done
sort -n "$numbers" | sed -n 3p
```

A run of many minutes is measured three times. The "after" of a round is the
"before" of the next one.

## What replaces the rest

- **Session limits**: ask nothing. The task text sets the goal and the files,
  everything else the defaults of an autonomous run.
- **Cost clusters**: you are alone on this machine, so claim nothing. Look for
  a finished fix instead: `git fetch origin`, then
  `git log --all --oneline -S '<symbol>' -- <path>`.
- **Delegating**: work the candidate yourself in your checkout, one commit per
  round on your own branch, so one `git revert` takes it back. The skeptic of
  `candidate.md` may be a subagent, before the measurement.
- **A proposal**: a new dependency or language, a change of the CI or less
  coverage stays undone:
  `cloud-agent ask --way "left it out" "<candidate and its numbers>"`.
- **Out of reach**: a deploy, a live system or a CI runner has no number here.
  Name it as not measured, never estimate one.

## Output

The table goes into the description of the pull request, with the machine
(`nproc`, memory) above it and the reason the loop ended below it:

| Round | Candidate | Before | After | Gain | Verdict |
