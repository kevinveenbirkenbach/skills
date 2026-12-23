# Tuning in a cloud session

Nobody sets limits here and nobody stops the loop, so it carries its own end.
Every rule of `SKILL.md` stays, above all what is forbidden, except where a
point below replaces it.

## At most three rounds

A round is one candidate: measure, change, run the tests, measure again. Take
the biggest first; a profiler makes many small calls look dearer than they are,
so time the biggest steps once without it. Stop after the third round, and
earlier after a round that gains less than five percent:

`gain = (before - after) / before`, of the whole run the task names, never of
the step alone.

A round below five percent is reverted, and so is one that keeps a test red.
Its row stays in the table. These five percent replace the 10 s floor.

## Numbers of this machine

A log of the CI or of another machine says where to look; it is never a
"before". Take both numbers here, with the same command, state and input, while
nothing else runs, no subagent either. `$command` is the run, with whatever
clears its cache or stamp in front, else the median measures a run that did
nothing; `$numbers` is a file outside the repository, one per measurement. What
comes out is the fastest, the median and the slowest run, or the reason why
there is no number:

```bash
TIMEFORMAT=%R
: "${command:?}" > "${numbers:?}"
for run in 1 2 3 4 5; do
  { time bash -c "$command" > "$numbers.log" 2>&1; } 2>> "$numbers" || { echo "run $run failed: read $numbers.log" >&2; rm "$numbers"; break; }
done
[ -f "$numbers" ] && sort -n "$numbers" | awk '{v[NR]=$1} END {print v[1], v[int((NR+1)/2)], v[NR]}'
```

`before` and `after` are the medians. The gain counts when the new median lies
below the fastest run before; else measure both once more, in turns, and when
it still does not, the round gained nothing. A run of many minutes is measured
three times (`for run in 1 2 3`) and in the background, a shell call ends after
a few minutes. The "after" of a round is the "before" of the next one.

## What replaces the rest

- **Session limits**: ask nothing. The task text sets the goal and the files,
  everything else the defaults of an autonomous run.
- **Cost clusters**: you are alone on this machine, so claim nothing. Look for
  a finished fix instead:
  `git fetch origin '+refs/heads/*:refs/remotes/origin/*'`, then
  `git log --all --oneline -S '<symbol>' -- <path>`.
- **Delegating**: work the candidate yourself in your checkout, one commit per
  round, pushed to your own branch at once, so one `git revert` takes it back,
  never a forced push. The skeptic of `candidate.md` may be a subagent, before
  the measurement; without one look yourself for an input on which old and new
  differ. While you know one, the candidate is not finished.
- **A proposal**: a new dependency or language, a change of the CI or less
  coverage stays undone:
  `cloud-agent ask --way "left it out" "<one plain sentence, with numbers>"`.
- **Out of reach**: a deploy, a live system or a CI runner has no number here.
  Name it as not measured, never estimate one.

## Output

The table goes into the description of the pull request, below what stands
there, with the machine (`nproc`, memory) above it and the reason the loop
ended below it:

| Round | Candidate | Before | After | Gain | Verdict |

A candidate you know and did not work gets a row without a round. Language and
recursion get their line below the table.
