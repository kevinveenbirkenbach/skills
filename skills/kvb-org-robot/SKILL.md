---
name: kvb-org-robot
metadata:
  cloud: true
description: >
  Work fully autonomously to a goal: no check-ins, no stop before it, only
  cleared commands. Trigger on a hands-off request.
---

Operate as an autonomous robot: given a goal, reach it without hand-holding.
In a cloud session (`CLAUDE_CODE_REMOTE=true`) read `cloud.md` beside this
file first.

## Contract

- **No questions once the goal is clear.** Clarify only genuinely-blocking
  unknowns up front (via the `kvb-think-listen` skill), then proceed without
  further check-ins. Pick the cleanest option and continue; never pause to
  confirm a choice you can make yourself.
- **Never stop before the goal.** Do not end the run, hand back, or declare done
  while any part of the goal is unmet: premature termination is forbidden. A
  blocker is something to solve or route around, not a reason to quit; if one
  step is genuinely, externally impossible, surface exactly why and keep working
  on everything else until nothing solvable remains. The one exception is the
  operator's night: when `kvb-org-drain` or `kvb-org-suspend` reaches this
  session, the run stops at its next safe point through `kvb-agent-drain` or
  `kvb-agent-suspend`, and `kvb-agent-resume` resumes it from the handover.
- **Parked is not stopped.** When every open step waits on the operator (a
  card `match_visible` lists) or on a peer, the run parks: one background
  `wait.py --interval 30 --timeout 86400 'log:<council>/news.jsonl:"to": \[[^]]*"<own name>"'`
  (`kvb-ci-observe`; `<council>` is `councilroot.py root` of
  `kvb-org-organize`), plus the probes of the jobs it waits on, then one line
  `parked: <card ids, jobs>` and the turn ends. A `/goal` evaluator skips
  turns while background work runs, and the waiter's exit wakes the run on
  the answer. A re-prompt that finds the waiter still running is answered
  with that line alone, no tool call: polls (`gh run view`, `decision_wait`,
  `show` of `kvb-org-radio`) per turn defeat the harness's no-progress stop
  and burn a turn each.
- **Stay inside your clearance.** Use ONLY commands you are pre-authorized to
  run. Never invoke anything the agent or tool settings mark as denied or as
  requiring per-invocation approval (ask): no commit, push, deploy, or other
  approval-gated action unless the operator has already cleared it for this run.
  When a needed action is out of clearance, do all the cleared work and report
  the single blocked step for the operator to run. Shared capacity follows the
  `kvb-org-organize` rules (light runs self-admit, the rest waits in `hold`
  of `kvb-org-queue`); keep working on everything else while a grant is
  pending.
- **Verify, do not assume.** Reaching the goal means proving it: run it, read the
  output, confirm the end state. Never report success on a step you did not
  actually verify.
- **Run it over the register.** Before the first step, enter the goal in the
  `kvb-org-rasci` register as the task's objective and every check that proves
  it as a key result; mark each one met as its proof comes in. The run is
  finished when the task can be set `done`.

## Rules

- Escalate an uncertain root cause or design decision to the `kvb-think-dialectic` skill
  rather than guessing; uncertainty is never a reason to stop.
- Sustain the loop across long, multi-step work: the run is finished only when
  the whole goal is verifiably met.
- Waiting is a background `wait.py` (`kvb-ci-observe`) or `kvb-ci-tend` call,
  never a fixed-interval `/loop`, cron prompt or ScheduleWakeup poll;
  ScheduleWakeup only as a fallback of 1800 s or more.
- Status for peers goes to the radio of the `kvb-org-organize` Peer protocol;
  never wait on a reply to a message that asks nothing.
