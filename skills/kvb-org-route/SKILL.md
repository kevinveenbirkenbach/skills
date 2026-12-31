---
name: kvb-org-route
metadata:
  cloud: true
description: >
  Pick model and effort of every subagent from the routing matrix. Run
  AUTOMATICALLY before every spawn.
---

A subagent runs on the caller's model and effort unless the spawn names
others. `matrix.json` beside this file is the one table: per task class a
tier (`fast`, `balanced`, `deep`), an effort (`low`, `medium`, `high`), an
optional pin `harness:model`, the flags `planned` and `checked`, and the
agent place `local` or `cloud`. A class with a `part` is a part of a code
review; its effort comes from the occasion of the review.
In a cloud session (`CLAUDE_CODE_REMOTE=true`) read `cloud.md` beside this file first.

## Spawn

1. List the classes with `${CLAUDE_SKILL_DIR}/scripts/route.py classes` and
   pick one; a task that mixes classes, or whose class you hesitate over, is
   `judgement`.
2. Start the brief with `task-class: <class>`.
3. Run `${CLAUDE_SKILL_DIR}/scripts/route.py resolve <class> --harness
   <claude-code|codex|hermes|openclaw|gemini-cli> --agent <you> --package <task id>
   --files <paths> --busy <paths of running packages> --log
   "<description>" [--branch feature/<topic>] [--needs <need>]` and set exactly the model and
   effort lines it prints; a
   missing line means set none (`inherit`). A `harness:` line means the pin
   moves the spawn to that harness. A class marked `checked` starts one tier
   lower; when its check comes back red, resolve again with `--red` for the
   one escalation, never a second. A `planned` class first spawns its
   planner (`--planner`), whose brief the executor runs. Claude Code's
   spawn hook fills a missing model and effort itself.
4. `mode: serial` runs the packages one after another through
   `kvb-org-serial`; `mode: parallel, lanes N` through `kvb-org-parallel`
   with at most N lanes. The brief names the exact files, lines and claims
   to check, what is ruled out, and an answer cap.
5. Enter the spawn in the `kvb-org-rasci` register: the subagent as R and as
   `--worker "subagent <type> (<model>, <effort>)"` of the task it serves.
6. `where: cloud` needs `--branch feature/<topic>`, one per lane, and files
   tracked, clean and pushed to an opted-in GitHub repository. Never start
   a cloud session yourself: the sandbox hides the Claude login.
   `start: operator-row <slug>` means the operator starts it from that row,
   raised once per `--round`; `start: operator-row once ...` names what that
   row waits for, such as its round file (`rounds.md` of
   `kvb-org-parallel`); `start: hub` means the hub starts it. Record
   its URL with `route.py session <task> --harness <harness> --agent
   <subagent name> --url <URL>` and `--closed` once it ended. `where:
   local` spawns here as before; the reason line names the first check that
   kept it.
7. `job:` names where the package's builds, tests and deploys run: `queue`
   through `kvb-org-queue`, `vm` inside the cloud session, `ci` on the
   branch's workflow. `--needs` names what they need beyond the class (`router.md`).

- An agent type whose definition sets its own model keeps it; pass neither.
- Never pass a model that costs more than the caller's own.
- A `fast` agent that reports judgement is needed, or returns an incomplete
  result, is continued by the caller, never retried on `fast`.
- Never change the harness default itself; this skill only chooses per call.

Read `router.md` beside this file before you question a reason line, an
`effective:` level or an adapter.

## Evidence

After judging a result, log it: `kvb-org-perform/scripts/log.py run
--description "<description>" --minutes M --tokens N|unknown --outcome
ok|rework|failed|escalated [--task <id>] [--planner <task>]`; after a
package, `log.py package --package <id> --mode <mode> --minutes M --tokens
N|unknown --conflicts N --reruns N`. `route.py downgrades --card --dir
<skills repo>` raises one decision card per class whose next cheaper tier
holds 20 tasks at 90 % `ok`; only the operator's pick changes the matrix.
