# 270 - Queue Learning by Layer, Window and Operator Override

## User Story

As the operator, I want the queue to learn per subkind, repository and
branch, to forget old runs, and to let me override any learned value for a
while, all visible in one table in Controls, so that parallelism follows
what jobs really cost now and I can steer it without editing config files.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: operator order relayed by Main 2.0 on 2026-12-07 08:17, picks
   08:3x.
   - Up to 6 test jobs should run in parallel (config cap `slot_limits.test`
     = 6).
   - Not every test costs the same.
   - The Settings view in Controls is overloaded.
   - Learned values never forget.
2. **Subkind, detected**: the queue derives the subkind from the command,
   for example `pytest tests/e2e` → `test/e2e`, `make lint` or `ruff` →
   `test/lint`, otherwise `test/unit`. `queue.py hold --kind test/<sub>`
   sets it explicitly. The detection rules live in one table that a test
   covers.
3. **Layers, specific to general**: a learned value comes from the most
   specific layer with enough runs:
   1. repository + branch + kind/subkind
   2. repository + kind/subkind
   3. kind/subkind
   4. kind

   A layer counts once it holds at least 3 runs inside the memory window
   (decision 5). The source layer of every value is shown and logged.
4. **Overrides**: per kind or subkind, optionally per repository, the
   operator sets slots, RAM share or CPU share. An override is time-bound by
   default (24 h, adjustable from 1 h to 7 d, or permanent by switch). It
   beats every learned layer; learning goes on underneath, and the learned
   value applies again when the override expires. Rejected: permanent by
   default.
5. **Memory window with Fibonacci weights**: only the last N runs of a layer
   count (default N = 10, set per kind). The newest run weighs F(N), the
   oldest 1; older runs drop out entirely, so values rise and fall with
   current use. Rejected: a time window, exponential decay.
6. **One table in Controls**: one row per kind and subkind, with columns
   slots, RAM % and CPU %, each as learned / override (with its expiry) /
   effective, and the source layer. A mini trend sits in each cell, and a
   click on a row shows its weighted run history. Band and guards move to a
   short general section above the table. Rejected: cards per kind,
   separate Settings and Learned tabs.
7. **Relation**: this builds on requirements 259 and 267 (per-job
   measuring, learning upward) and follows them in the queue line.
8. **Overrides from the queue job card** (operator addendum 2026-12-07 with
   a screenshot of the test-6401 detail card):
   - A thin slider sits right behind CPU, RAM and Disk, and behind Kind for
     the parallel slots, with a mark at the effective value.
   - Dragging only stages a change. One duration picker (1 h, 4 h, 24 h by
     default, 7 d, permanent) and one `Apply (N)` button with the passkey sit
     at the card's foot. Everything fits on the one open card.
   - A click on the Kind value (for example `test`) opens that kind's row in
     the Controls table.
   - Parallel slots always override the kind or subkind.
   - For CPU, RAM and Disk, a small ▾ beside each slider picks the scope:
     kind, subkind or this job only. The default scope is the layer that
     supplies the effective value now (decision 3).
   - A job-only override ends with the job.

   Rejected: an edit button that shows the sliders, a duration per value.
9. **Overrides visible and resettable** (operator addendum 2026-12-07):
   - Every value that an override sets carries an override symbol with the
     hub tooltip (scope, set by, expiry). A learned value carries a "learned"
     symbol, so every place that shows a queue value says whether it is
     dynamic or overridden: job cards, the Controls table and the queue
     list.
   - Controls → Queue gets an "Overrides" section listing every active
     override: scope, value, learned value beneath it, expiry and who set it.
     It has a reset per row and "Reset all", both signed.
   - The job card offers a reset beside each overridden value.
   - A reset brings back the learned value at the next poll.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the brainstorm picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧠 A · Learning"]
        A1["🏷️ Subkind detection table"] --> A2["🪜 Layer lookup branch → repo → subkind → kind"]
        A2 --> A3["🌀 Fibonacci window of N runs"]
        A3 --> A4["✋ Time-bound overrides"]
        A4 --> A5{"🧪 Unit green + negative controls?"}
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> B1
    subgraph B["📊 B · Controls table"]
        B1["📊 Learned / override / effective per row"] --> B2["📈 Trends and run history"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Learning

- [x] `pytest tests/e2e/x.py` is learned as `test/e2e`, `make lint` as
      `test/lint`, a plain pytest as `test/unit`; `--kind test/integration`
      wins over detection.
- [x] A branch with 3 runs uses its own value, and one with 2 runs uses its
      repository's; `queue.py list --json` names the source layer.
- [x] With N = 10, the 11th run drops the oldest; the weighted mean of runs
      [1 … 10] uses weights F(1) … F(10), newest highest.
- [x] An override of `test/e2e` slots = 3 for 2 h wins over the learned
      value and is gone after 2 h; a permanent one stays.

### Controls

- [x] Controls shows one row per kind and subkind with learned, override,
      effective and source layer for slots, RAM % and CPU %.
- [x] Setting an override from the table needs the passkey and shows its
      expiry.

### Queue job card

- [x] The detail card of a waiting or running job shows a slider behind
      CPU, RAM, Disk and the Kind's parallel slots, and the card still fits
      without inner scrolling at 1366 × 768.
- [x] The scope ▾ beside RAM preselects the layer named as the value's
      source, and switching it to "this job" books the override on the job
      only.
- [x] Two staged changes and `Apply (2)` sign one batch with the chosen
      duration; after it expires, the learned values apply again.
- [x] A click on the Kind value opens that row in the Controls table.

### Overrides overview

- [x] An overridden value shows the override symbol and a learned one the
      learned symbol, on the job card, in the Controls table and in the
      queue list.
- [x] Controls → Queue → Overrides lists every active override with scope,
      value, learned value, expiry and author.
- [x] A row reset there, or the reset beside a value on the job card, brings
      back the learned value at the next poll; "Reset all" clears every
      override under one passkey assertion.

### Tests

- Unit:
  - [x] subkind detection table, layer fallback, Fibonacci weights,
        override expiry; each with a negative control (the old kind-only
        learning returns the kind share for a test/lint job).
- Integration:
  - [x] two real holds of different subkinds learn separate values in a
        temporary history.
- E2E:
  - [x] Chromium at 1366 and 390 px: the Controls table, an override set
        and expiring, a row's history, and the queue job card's sliders with
        a scope switch and one Apply; screenshots.
