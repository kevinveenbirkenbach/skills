# 279 - Hub Rows Run Through the Queue

## User Story

As the operator, I want every command row I release in the hub to run as a
job of the shared queue, so that a two-second push never waits behind a
fifteen-minute gate and every running row shows in the Kanban board and the
queue line like every other job.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: call ebe417d5 2026-12-07. Quality's push row waited 13 min in
   the hub runner behind `operator/pkgmgr-gate-gc-default-branch-4` (14 min),
   and the dock said "Runner down" although the runner was busy. Causes,
   measured:
   - `runner.py` `cycle()` claims and runs one job at a time.
   - `runner_down()` reads `runner_seen.at`, which only polls set; a busy
     runner's beats did not count (fixed on `feature/hub-requirements-1201`,
     `jobs.py` `report()`, not installed).
2. **The queue decides**: the runner wraps each command row in
   `queue.py hold --kind <kind> --task <row task> --session <row session>`.
   The queue's admission (RAM, CPU, disk, exclusive and light kinds, override)
   decides when the row starts. Rows then run side by side, up to the
   runner's thread cap. Rejected:
   - fixed quick and long lanes, which double the queue's rules;
   - N parallel workers without the queue, which can push RAM over the band;
   - one row at a time, which keeps the wait.
3. **Kind per row**: `operator.py add` takes `--kind`. A row whose command
   `watch.light()` accepts runs as the light kind and self-admits. Any other
   row without `--kind` is refused when it is added, never guessed.
4. **No argv in the queue store**: the queue entry's command is the runner's
   row wrapper with the row slug only (`runner-row <job id>`). The row's argv,
   which may carry tokens, never enters `queue.json`, `queue.py list` or the
   queue line.
5. **Visible**: the row's queue entry carries the row's task, so the Kanban
   card of that task and the queue line show it waiting or running; the
   hub's row view shows the queue position while it waits.
6. **Runner down**: only when neither a poll nor a beat arrived for 60 s.
7. **Out of scope**: CLI-only rows (sudo, terminal input) the operator runs
   by hand; GitHub, source, queue and schedule jobs the runner runs itself.
8. **Order**: hub line, right after 281.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from call ebe417d5 and measurements"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧵 A · Runner through the queue"]
        A1["🏷️ operator.py add --kind, light by watch.light()"] --> A2["📦 runner wraps rows in queue.py hold, slug only"]
        A2 --> A3["🧵 rows run side by side up to the thread cap"]
        A3 --> A4["💓 Runner down only without poll and beat"]
        A4 --> A5{"🧪 Unit + integration green?"}
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> B1
    subgraph B["👀 B · Visible"]
        B1["📋 Kanban card and queue line show the row"] --> B2["🔢 row view shows queue position"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter to all agents"]
```

## Acceptance Criteria

### Admission

- [x] `operator.py add` with a command `watch.light()` accepts stores the
      light kind; one without `--kind` that it refuses exits non-zero with
      the reason.
- [x] A light row released while an exclusive gate row runs starts within
      one runner poll.
- [x] A heavy row released while the queue is drained waits with its queue
      position shown in the row view, and starts when the queue grants it.

### Secrets

- [x] After a row with a token in its argv ran, neither `queue.json` nor
      `queue.py list --json` contains that argv; the entry's command is
      `runner-row <job id>`.

### Runner

- [x] Two rows released together, one light and one heavy, run at the same
      time when the queue grants both.
- [x] `runner_down()` is false while beats arrive and true after 60 s
      without poll and beat.

- [x] A row whose files or merge changed while it waited never starts: it
      ends refused with the reason and stays open. Its card says that they
      changed and, taken anew, shows them as they are now. A command that
      ran and ended with the exit code of the row wrapper stays failed.

### Visible

- [x] The Kanban card of the row's task shows the row's queue entry, waiting
      or running.

### Tests

- Unit:
  - [x] kind derivation and refusal; negative control: today's `operator.py
        add` stores no kind.
  - [x] the wrapper argv carries the slug only.
  - [x] `runner_down()` with beats and without (test exists on the branch).
- Integration:
  - [x] a fake runner with a stub queue runs a light row beside a running
        heavy row; negative control: today's `cycle()` runs them one after
        the other.
- E2E:
  - [x] Chromium at 1366 px: a waiting row shows its queue position in the
        row view and its Kanban card; screenshot.
