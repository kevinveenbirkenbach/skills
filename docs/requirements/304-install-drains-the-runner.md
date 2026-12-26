# 304 - Install Drains the Runner

## User Story

As the operator, I want `make orchestrator-install` to drain the hub
runner instead of refusing while rows run, so that an install goes through
on a busy machine without killing a running row and without me hunting
for a gap between agents' jobs.

## Decisions (operator-confirmed 2026-12-09: "Confirm, build it"; operator pick 2026-12-09)

1. **Problem**: `idle()` in `scripts/orchestrator.sh` refuses the install
   while any runner marker (`runner-job.json`, `runner-jobs/*.json`)
   names a live pid. A row that waits in the queue (`queue.py hold`)
   keeps a live marker too, so it counts as running. With many agents
   there is never a gap: install runs 1-5 on 2026-12-07 were refused.
2. **Proposal, drain flag**: the install sets a drain flag. While it is
   set the runner starts no new rows. Rows already running finish. Rows
   only waiting in the queue stay queued and do not block. Once no row
   runs, the install proceeds and clears the flag; the runner then
   resumes the queued rows.
   - Alternatives to weigh at confirmation: keep refusing (today, never
     finds a gap); stop the runner and kill rows (loses work, against
     requirement 157); a scheduled install window.
3. **Bootstrap**: the first install of this change needs one terminal
   install, since the installed runner does not know the flag yet.
4. **Files**: `scripts/orchestrator.sh` (`idle`, `runner`, install),
   `orchestrator/client/runner.py`, `orchestrator/client/runner-row`,
   `orchestrator/client/runner-admit`.
5. **make install** (operator pick 2026-12-09): "Yes, drain in make install
   too".

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Proposal draft"] --> P2{"✅ Operator confirms the drain design?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🚰 A · Drain"]
        A1["🚩 Install sets the drain flag"] --> A2["⛔ Runner starts no new row while flagged"]
        A2 --> A3["⏳ Wait only for running rows, not queue-waiting ones"]
        A3 --> A4["📦 Install, clear flag, runner resumes"]
        A4 --> A5{"🧪 Unit + integration green?"}
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> B1
    subgraph B["🖥️ B · First rollout"]
        B1["⌨️ One terminal install of this change"] --> B2["🔁 Next install via a hub row while rows wait"]
        B2 --> BF{"💬 Operator feedback (install log)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, newsletter"]
```

## Acceptance Criteria

### Drain

- [x] `make orchestrator-install` with one running row and three
      queue-waiting rows waits for the running row only, then installs;
      the log names the drain and the row it waits for.
- [x] While the drain flag is set, the runner starts no new row; a row
      released during the drain stays queued.
- [x] After the install the flag is gone and the queued rows start
      without a requeue.
- [x] No row process is killed by the install.

### Waiting rows

- [x] A row waiting in `queue.py hold` does not delay the install.

### Failure

- [x] If the install fails, the flag is cleared and the runner resumes;
      the failure is logged.

### make install

- [x] `make install` with a running row and queue-waiting rows waits
      for the running row only, then installs; the waiting rows stay
      queued and the runner is never stopped.
- [x] A second `make install` is refused while the first drains.
- [x] A failed or signalled `make install` ends the drain.
- [x] While the installed runner predates the drain, `make install`
      refuses like `idle`.

### Tests

- Unit:
  - [x] the idle check: running marker blocks, queue-waiting marker does
        not;
  - [x] negative control: today's `idle()` reports the queue-waiting
        marker as running.
- Integration:
  - [x] fake runner with one running and two waiting rows: install sets
        the flag, waits, installs, clears; no new row starts during the
        drain (`tests/test_install_drain.py`, `tests/test_runner_drain.py`);
        `make install` drains the same way (`tests/test_install.py`,
        TestHomeInstallDrain).
- E2E: n/a: no browser surface; the install is a host command.
