# 263 - CLI and GUI See Each Other's Running Jobs

## User Story

As the operator, I want the terminal and the hub to know when an operator
row already runs in the other one, so that the CLI skips it and the hub
shows it as running, and no row ever runs twice.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator order 2026-12-06 ~23:45, translated: "GUI and CLI
   shall be aware when a job runs in the other one. Then the CLI skips the
   job and the GUI marks it as Running. This holds for every CLI job."
   Today the shell hook
   (`kvb-org-operator/hooks/cli-mark.sh`) and `operator.py run` /
   `granted` mark a row through `climark.py`, and Match greys its card as
   running "in CLI" (`jobs.py` `cli_marks()`). Missing: `operator.py`
   never reads the hub's jobs, so `operator.py run` can start a row the
   hub runner already runs; a hub job leaves no mark on the row; the
   running state shows only in Match.
2. **One mark per row**: the row's mark names its source, `cli` or
   `gui`, with state (queued or running), process id, host and start.
   The hub runner writes a `gui` mark when its job starts and drops it
   when the job ends, fails or the runner restarts (the orphan guard).
   `climark.py` stays the one module that writes and sweeps marks (SPOT).
3. **CLI skips GUI jobs**: `operator.py run`, `granted` and the printed
   bash blocks skip a row with a live `gui` mark and print "running in
   the hub since N min", and `list` shows it. A command pasted by hand
   that matches such a row gets the same warning from the shell hook;
   the hook cannot stop a pasted command, so it warns and leaves it.
4. **GUI shows CLI jobs**: every CLI job, `--cli` rows included, shows as
   RUNNING (or QUEUED) "in CLI" with its age wherever the hub shows
   operator rows (Match, Waits on Operator, Tasks, Home tiles), and the
   hub refuses its release while the mark lives.
5. **Stale marks**: a mark whose process is gone on its host is swept by
   the next runner cycle or `climark.py sweep`; a mark of another host
   stays until that host sweeps it.
6. **Out of scope**: stopping a running job from the other side.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Gaps measured: CLI blind to hub jobs, hub jobs unmarked"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔁 A · Shared mark"]
        A1["🏷️ Mark carries source cli or gui"] --> A2["🖥️ Hub runner marks gui on start, drops on end"]
        A2 --> A3["⏭️ operator.py run, granted, blocks skip gui-marked rows"]
        A3 --> A4["🐚 Shell hook warns on a pasted gui-running row"]
        A4 --> A5{"🧪 Unit + integration green?"}
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> B1
    subgraph B["🟢 B · Hub shows CLI jobs"]
        B1["🔖 RUNNING in CLI on every view of operator rows"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Shared mark

- [x] A row the hub runner runs carries a `gui` mark with state running,
      process id, host and start while the job runs, and none after it.
- [x] A runner restart drops the `gui` marks its dead jobs left.

### CLI

- [x] `operator.py run` skips a row with a live `gui` mark, prints
      "running in the hub since N min" and runs the next row.
- [x] `granted` runs nothing for such a row; the printed bash blocks
      leave it out.
- [x] The shell hook prints the warning when a pasted command matches a
      `gui`-running row.

### GUI

- [x] A row run through `operator.py run`, `granted`, a printed block or
      a pasted command shows RUNNING "in CLI" with its age in Match, Waits
      on Operator, Tasks and the Home tiles, and its release is refused.
- [x] A `--cli` row run in the terminal shows the same.

### Tests

- Unit:
  - [x] `climark.py` writes, reads and sweeps `cli` and `gui` marks; a
        foreign host's mark stays; negative control: a dead local pid is
        swept.
  - [x] `operator.py run` skips a `gui`-marked row; negative control: the
        same row without the mark runs.
- Integration:
  - [x] the hub runner sets and drops the `gui` mark around a real job.
- E2E:
  - [x] Chromium at 1366 and 390 px: a row marked running in CLI shows
        RUNNING "in CLI" in Match, Waits on Operator and Tasks, and its
        release is refused; screenshots.
