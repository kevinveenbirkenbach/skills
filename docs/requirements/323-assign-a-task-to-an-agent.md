# 323 - Assign a Task to an Agent

## User Story

As the operator, I want to hand a task, or the task behind a queue job, to
another agent with one passkey signature, by a task's menu in Row mode or by
dragging a crate onto a worker in the Harbour, so that work moves to the
agent I choose and both agents learn it at once.

## Decisions (proposal of 2026-12-09; pending operator confirmation)

1. **Own requirement, inert until then** (operator pick 2026-12-09, card
   95c13c5f553d28f7 "Keep inert, own requirements"): dragging a crate onto
   a worker stays visible and sends nothing until this requirement lands;
   nothing security-relevant is built without a requirement. Rejected by
   the pick: building it inside the 317 line without a requirement;
   dropping it from 317.
2. **Signed exactly like its Row-mode twin** (317 decision 14,
   operator-confirmed): the Harbour drag and its Row-mode twin send the
   same signed request.
3. **Today** (context, no decision): tasks have no worker flag the hub
   signs. `signing.task_argv()` (`orchestrator/client/signing.py`, with
   `board_flags()`) accepts `--prio`, `--unpin`, `--status`, `--after`,
   `--drop-after`, `--ref`, `--drop-ref`, estimates and `keep`, never
   `--worker`. Signed task changes go through `Tasking.task_changes()` and
   `change_tasks()` (`orchestrator/kvb_orchestrator/tasking.py`) to the
   runner (`task_refusal()`, `change()` in `orchestrator/client/runner.py`),
   which runs `rasci.py set`; `tell_workers()` with `affected()` then posts
   "Operator changed your tasks" to the worker the row names after the
   change. Two paths already set a worker: `ExternalAgents.assign_change()`,
   `sign_assign()` and `confirm_assign()`
   (`orchestrator/kvb_orchestrator/externalagents.py`) for an assignable
   external principal of 318 only, running `rasci.py set --worker` inside
   the hub; and `follow_args()` (`following.py`) for the new
   `follow/<card>-<n>` tasks of a signed follow-up. A queue job's worker is
   the session that holds it (`queue_row()` in `tasks.py`, `editable:
   False`); its register task is the entry's `task` (`queue.parent`). The
   Harbour builds the drop in `HarbourSteer.drop()` with `SEAMS.assign`
   (`orchestrator/templates/harbour/steer/plan.js`) on a worker entity
   offering `HarbourLayout.ASSIGN` (`harbour/scene/layout.js`), and only
   toasts "Assign <job>: not sent" (`harbour/steer/page.js`).
4. **A crate assigns its task** (proposal): dropping a crate on a worker
   assigns the crate's register task (`queue.parent`) to that worker. The
   queue job itself cannot move: a hold is the holding session's own
   process (`queue.py hold`), and no other process can take it over. What
   happens to the job is decided in decision 9.
5. **One more shape of the task route** (proposal):
   `rasci.py set <task> --worker <name>` becomes one more shape of
   `signing.task_argv()`, signed as `{kind: "task", id, argv}` and run by
   the runner like every task change. Rejected: a route of its own (a
   second path for the same register write).
6. **Only known agent names** (proposal): at sign time the hub accepts only
   a name of its agent list (live claims and the agent order of 251) and
   refuses anything else with the reason; `task_argv()` checks the shape
   (one line, 1 to 64 characters, no leading dash, no `;`), so the runner
   refuses a forged argv. Rejected: the free text `rasci.py` itself takes.
7. **Both agents are told** (proposal): the previous and the new worker
   each get one post naming the task and the change; today
   `tell_workers()` reaches only the worker the row names after the change.
8. **Refused tasks** (proposal): tasks under `operator/` and `hotfix/` and
   ended tasks are refused, as `task_argv()` and `changeable()` already do
   for every other task change; assigning a task to its current worker is
   refused as no change.
9. **The job stays with its holder** (operator pick 2026-12-09, card
   685521776c7d7280 "Job stays with its holder"): only the task's worker
   changes; the waiting or running job stays with the agent that queued
   it, which decides whether to cancel it. Rejected: cancelling a waiting
   job as an operator cancel so the new worker queues it again, and
   refusing drops on a running job while cancelling waiting ones (both
   throw away a queue place the holder may still need, and the job is the
   holder's own process).
10. **Assign entry in menus** (operator pick 2026-12-09, card
    3df094b6465570a8 "Assign entry in menus"): the Row-mode twin is an
    "Assign to…" entry with the agent list in the task card's menu on the
    board (`page-kanban.js`, the move menu) and in the queue job sheet
    (`orchestrator/templates/queue/sheet.js`), each sending the same signed
    item as the crate drop. Rejected: a new Kanban lane mode "Agent"
    (`Kanban.LANE_MODES`) where a drag across lanes assigns, and both
    together (a second way to the same change, and a lane mode that turns
    every drag into a reassignment).
11. **318's route stays** (operator pick 2026-12-09, card bd231420df94296c
    "Keep 318's route"): assignable external principals keep their own
    signed route of 318 (`sign_assign()`, `confirm_assign()`); the new task
    shape takes agent names only, and the hub refuses a principal's name
    there. Rejected: merging both into the task route and removing 318's
    route (it would reopen a confirmed requirement for no new capability).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["✍️ A · Signed worker change"]
        A1["🧾 task_argv accepts set --worker"] --> A2["👥 Hub checks the name against the agent list, refuses principals"]
        A2 --> A3["📨 Old and new worker told"]
        A3 --> A4{"🧪 Unit + integration green, negative control red?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🗂️ B · Row-mode twin"]
        B1["📋 Assign to… in the card menu and the job sheet"] --> B2["🔏 One passkey per assignment"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["⚓ C · Harbour drag"]
        C1["📦 Crate on worker sends the Row-mode item"] --> C2["🧭 The crate's job stays with its holder"]
        C2 --> C3{"🧪 Harbour steer E2E green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback on Harbour screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Signing

- [x] `signing.task_argv("t1", ["set", "t1", "--worker", "Stage 2.0"])`
      returns the argv; a worker with `;`, a newline, a leading dash or
      more than 64 characters raises `Refused`.
- [x] `Tasking.task_changes()` refuses a worker that is no name of the
      hub's agent list, naming the reason; `operator/` and `hotfix/` tasks,
      ended tasks and the current worker are refused too.
- [x] `Tasking.task_changes()` refuses the name of an external principal
      with a reason that points to the principal sheet; 318's assign tests
      stay green unchanged.
- [x] A signed worker change reaches the runner, and the register row of
      t1 (`read_register()`) then holds the new worker; a tampered argv is
      refused by `task_refusal()` and the register is unchanged.

### Telling

- [x] After the change the previous and the new worker each have exactly
      one radio post naming the task and the change.

### Row mode

- [x] The task card's menu on the board has "Assign to…" listing the agent
      names; after one passkey prompt the card shows the new worker within
      one poll.
- [x] The queue job sheet has the same "Assign to…" entry; it assigns the
      job's parent task and sends the same item as the board entry.
- [x] The board offers no lane mode "Agent".

### Harbour

- [x] Dropping a waiting crate on a worker sends the same `{kind: "task",
      id, argv}` item as the Row-mode twin for the crate's parent task
      (integration test compares both payloads).
- [x] After the drop, `queue.py list` shows the crate's job unchanged under
      its old holder, waiting or running, and no cancel was sent
      (`tests/test_hub_queue_assign.py`
      test_a_signed_worker_change_leaves_the_tasks_queue_jobs_under_their_holder_while_a_cancel_would_not;
      no queue post follows the drop,
      `tests/e2e/test_harbour_steer_e2e.py`).
- [x] A crate whose job has no register task, or an `operator/` one, shows
      a refusal toast that names why and sends nothing.
- [x] `SEAMS.assign` and the "not sent" toast are gone (the crate menu's
      Assign to… opens the job sheet's entry).

### Tests

- Unit: `task_argv()` worker shapes accepted and refused; the agent-list
  check and the refused principal name; both workers told once; each with
  a negative control that fails on HEAD (today `--worker` is refused, so a
  signed assignment never runs).
- Integration: a fake runner applies a signed worker change through the hub
  handler and `rasci.py` on a temp register; a forged argv with a free-text
  worker is refused by the runner; a crate's queue entry is unchanged after
  the assignment.
- E2E: `tests/e2e/test_harbour_steer_e2e.py` extended (crate on worker,
  keyboard path), a Row-mode assign from the card menu and from the job
  sheet, one passkey each, screenshots at 1366 and 390; 306 design check
  green.
