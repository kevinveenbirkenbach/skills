# 327 - Swap-Aware Admission

## User Story

As the operator, I want the queue and the subagent spawn gate to count swap
use and the swap-out rate, and every job to be charged with its own memory
instead of the host's change, so that a machine already paging hard admits
nothing new and the queue never blames a small job for someone else's growth.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Two swap signals.** Swap used in percent (`SwapTotal`, `SwapFree` of
   `/proc/meminfo`) and the swap-out rate in MB per minute (delta of
   `pswpout` in `/proc/vmstat` times the page size, over the watch's last
   minute). Evidence: at 2026-12-09 09:2x swap was 57.6 of 64 GB and swap-out
   18 GB/min while MemAvailable alone still let grants through. Rejected:
   MemAvailable alone.
2. **Hold, never kill.** Above either line no new grant and no new subagent
   spawn; running jobs and running subagents go on. Proposal for the lines:
   swap used above 70 %, or swap-out above 1 GB/min for two samples in a row.
3. **Lines in one place.** Both lines live in the queue's limits table
   beside the RAM band, read by queue admission and by the spawn gate of
   requirement 326. Rejected: a copy per script.
4. **Charge the job, not the host.** Queue history keeps the job's own
   `tree_rss_max` as its memory cost and learns from it; `mem_before` and
   `mem_max` stay as host context only. Evidence: test-8832 had a tree RSS
   of 95 MB while the host rose by 25 GB.
5. **Visible.** `queue.py list` and the hub's Controls show the swap line
   and the reason when it holds a grant.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧮 A · Signals"]
        A1["💽 Swap used and swap-out rate in the watch"] --> A2["🚦 Hold grants and spawns above a line"]
        A2 --> A3["🧾 Job cost = own tree RSS"]
        A3 --> A4{"🧪 Unit green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["👀 B · Visible"]
        B1["📋 Reason in queue list and Controls"] --> BF{"💬 Operator feedback?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Admission

- [x] With a fake meminfo at 75 % swap used, `queue.py hold` waits and its
      line names the swap reason; at 60 % it is granted (`swapgate.py`
      joins the live guard, `queue.py list` heads with the line).
- [x] Two fake vmstat samples one minute apart with 1.5 GB of swap-out hold
      the next grant; one such sample alone does not.
- [x] A running job is never stopped or signalled because of swap.
- [x] Admission sums the learned memory (the RAM share history learns from
      `tree_rss_max`; `need_gb` is the job's disk need) of every granted
      job whose hold runs inside the editor's `app-code-oss-*.scope`, each
      at least its resident tree now, plus the editor's memory outside
      those jobs, and refuses a grant that would cross the editor line
      (35 GB), independent of host MemAvailable (Main 2.0, 2026-12-09: two
      granted jobs of 15 and 9 GB drove the editor from 14 to 39.8 GB); a
      job alone in the editor always fits.
- [x] The spawn gate of 326 refuses a spawn for the same reasons and names
      them (`spawnguard.lines()` reads the lines from `load_limits` of the
      config, shipped in `config.default.json`; `swap_used()`,
      `swap_rates()` and `swap_hot()` are there for queue admission too).

### Attribution

- [x] Queue history learns a job's memory from `tree_rss_max`; a job whose
      host delta is 25 GB and tree RSS 95 MB is learned at about 95 MB.

### Tests

- Unit: watch, queue admission and the spawn gate against temporary proc
  files, each with a negative control.
- Integration: `queue.py hold` with a temporary queue root and fake proc.
- E2E: Playwright spec: the Controls tab shows the swap hold reason.
