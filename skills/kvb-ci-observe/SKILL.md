---
name: kvb-ci-observe
description: >
  Watch CI runs, PRs, issues, alerts or logs; triage new failures. Trigger
  to keep monitoring.
---

Keep a target under watch and act only when it degrades: the loop watches,
triage responds. Never re-investigate a failure already resolved this
session, and never poll work the harness will notify you about.

## Before you start: fix the target

Restate the operator's target in one line (a run, a pull request, a branch,
a build, a log file) and record the current failure set as the baseline.
Every observation is diffed against it; a stale baseline re-triages solved
failures.

## Route

GitHub targets run on `${CLAUDE_SKILL_DIR}/scripts/track.py`; follow the
sub-skill for the target:

| Target | Sub-skill |
| --- | --- |
| Review comments and threads of a pull request | `kvb-ci-observe-comments` |
| A pull request's checks, or one Actions run | `kvb-ci-observe-prs` |
| Open issues | `kvb-ci-observe-issues` |
| The runs of a branch head | `kvb-ci-observe-branch` |
| Code scanning and secret scanning alerts | `kvb-ci-observe-secrets` |

`add` prints the target id; `wait` runs as a background task and its exit
code is the wake-up: 10 new clusters (one line each), 20 every target
terminal and acked, 30 terminal with a cluster unacked, 3 gh failed, 0
timeout. The docstring holds the full contract. Every call is fixed and
read-only; the operator allows it once in `settings.json`, so a watch asks
nothing.

Any other target (another CI system, a build, a log file, a queue job, an
operator row, a git ref) runs on `${CLAUDE_SKILL_DIR}/scripts/wait.py`; see
Non-GitHub targets.

## Non-GitHub targets

`wait.py` reads fixed local probes, prints nothing while they stay as at the
start, and on the first change prints one `<probe>: <old> -> <new>` line per
changed probe and exits. Run it as a background task; its exit wakes you.

```bash
wait.py --interval <s> --timeout <s> PROBE...
```

| Probe | Value watched |
| --- | --- |
| `queue:<job id>` | the job's status in the queue, `absent` once it left |
| `row:<slug>` | the operator row's status, `absent` without it |
| `log:<path>:<regex>` | count of matching lines; a missing file is 0 |
| `ref:<repo dir>:<ref>` | the commit `git rev-parse` names |
| `mtime:<path>` | the file's mtime, `absent` without it |

Exit 10: a probe changed. Exit 0: the timeout passed, nothing printed. Exit 3:
a probe could not be read at the start. The docstring holds the full
contract.

- One call per wait, all probes at once; never start a second watcher on the
  same state.
- After an exit 10, act on the lines, then start a new wait: the next
  baseline is the new state.
- No radio unread count and no decision-card probe: neither has a read-only
  file source.

## The loop

1. **Poll**: the lines `wait` printed, elsewhere the job list, check
   conclusions or log tail. Failures are failure, cancelled and timed-out; a
   downstream aggregate failing only because an upstream did is not its own.
2. **Diff against the baseline**: new only if neither in the baseline nor
   triaged this session. Nothing new: one short line, then wait again.
3. **Triage each new failure** with the `kvb-ci-triage` skill to a ~99% root
   cause and a real fix; never mask (retry-until-pass, a disabled check, a
   soft skip). Post failure and verdict by radio, never with a wake:
   `${CLAUDE_SKILL_DIR}/../kvb-org-radio/scripts/radio.py post "<target>: <job> <line> -> <verdict>"`.
   Then `track.py ack <fingerprint> --verdict '<verdict>'`: it silences the
   fingerprint in every target and is refused without a verdict.
4. **Wait again**: about 300 s for a running matrix, 1800 s for comments,
   issues or alerts. Stop at a terminal state (`wait` exit 20, a pipeline
   finished) once every failure has a verified fix.

## Rules

- A timed wake-up only for state neither the harness nor `track.py` can
  see; otherwise wait for the notification.
- Executed evidence beats reasoning: the failing log line and the artifact
  (`kvb-ci-artifacts`), not the job title.
- One baseline, updated in place, or a flaky-then-fixed failure reappears
  every cycle.
- Report only on change: a new failure with its verdict, or "target is
  green, watch closed".
- Never invent results for a run in progress.
- `track.py` lines are masked leads, never a secret value; never widen them
  with the raw log. Confirm a hotfix hint with `hotfix.py match --repo
  <worktree>` before you sync.
