# Proven pull requests on one card

`merge_routine.py` (requirement 433) needs no model. It asks GitHub for the
facts of every open pull request and gives each one verdict.

| Verdict | Meaning | Who acts |
| --- | --- | --- |
| `ready` | the merge gate holds nothing and a job really passed | tick |
| `proven` | the change ran in passed jobs of the head commit; other checks still run or are red for another cause | tick that says so |
| `fix` | red by its own change, a major comment, a conflict, or no proof although nothing runs any more | the pull request's agent |
| `look` | a fork, a stranger, a changed workflow or proof rule, a failure nobody can place, a role without a test of its own, a missing review, or a change too large to search for | the operator |
| `wait` | no proof yet and jobs still run, or GitHub does not answer | nobody |

The first reason in this order decides: fork or stranger, state on GitHub,
size and guarded files, the merge gate, comments, red jobs, proof.

## Proof

`proof-rules.json` maps a changed path to the job that may prove it and to
the log line that does. The first rule whose `path` matches counts; a group of
`path` fills its `{name}` in the other fields. `jobs` is compared with the
job name in lower case without anything but letters and digits.

- `after`, `until`, `line`: the line proves only behind a line that matches
  `after`, before the next one that matches `until`. A role needs a task with
  the result `ok` or `changed`; one whose tasks were all skipped ran nothing.
- `line` alone: it proves anywhere in the log. `near` is a cheap first look
  every proving line also passes.
- `documentation`: needs no proof beside other changes; alone, its lint job.
- `modes`: a file whose path or patch matches the top-level `moded` needs one
  proof per entry, each from a job whose name holds it: a branch for swarm is
  silent in every compose job, an image is built once per architecture.
- `tested`: the role needs a path that matches `tests` in the head commit.
  Without one its job is green and silent, so its run proves nothing.
- `shared`: a part every job uses. A red job elsewhere may come from it, so
  that pull request goes to `look`. The same holds for a file without a rule.

What a step echoes as its own command never counts. A role whose
`lifecycle` matches `idle` is reported as never deployed instead of unproven;
a run somebody asked for at that stage still proves it. For a file the rules
leave open, a member writes into the pull request:

```text
Proof: <job name> | <text of its log>
```

The job must have passed on the head commit and its log must hold the text.
Such a tick has high risk and is never recommended. pytest with `-q` and
xdist prints no file names: in the core the line of the whole suite proves a
changed test, which cannot show that this one was skipped; elsewhere a changed
test needs the `Proof:` line or a full gate.

A look downloads at most four logs per pull request for proofs and remembers
what each finished job showed; the next look goes on from there.

## Failures and comments

A job whose runner was lost, in which no step failed, or that was cancelled
for another reason than its running time counts neither way. A failure
belongs to the pull request when its role, test, file or job is one of the
change. Every other one gets one issue per cause.

Comments weigh what their tool says: CodeRabbit's word, the severity of a code
scanning alert, a `Severity:` line of any other tool. Critical, high, major
and medium block, as does a comment without a readable weight and every open
one of a person.

## Card

```bash
merge_routine.py round
merge_routine.py sent <decision id> <mark>
```

`round` opens the issues, writes the card and exits 10 when an agent has to
send it, with the text for that agent on stdout: send the file unchanged as
one `decision_request`, then record its id with `sent`. Until then every round
asks again. A count that moved or a pull request that left makes no new card.

A tick runs `merge_routine.py merge URL --head SHA --base BRANCH [--past]
[--without MARK ...]`. It reads every fact and log again, refuses when the
commit or the target branch moved, when the proof is gone or when a required
check never ran that the tick did not name (one `MARK` each), puts
minor comments into one issue and answers each, merges, and stops the
unfinished runs of that commit. It uses `--admin` only for a tick that says it
merges past checks, and only when checks alone hold the pull request; it
never merges past a review.
