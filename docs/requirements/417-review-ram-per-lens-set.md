# 417 - Review RAM per lens set

## User Story

As the operator, I want the queue to book a review run the RAM its own kind of run takes, learned per lens set or range size and with a margin that falls as fast as it rises, so that a light review no longer books more than half the host's RAM and keeps every other job out.

## Decisions (night lane Q, 2026-12-21; Main 2.0's measurement)

1. **Evidence**: review-24031 (`review/s`) booked 55.6 % RAM and review-24024 41.3 % while the host used 37 %. The `review/s` runs of one signature took 0.7 % to 37.9 %: the lens set decides. Today the footprint is the p95 over every run of the signature, whatever its subkind, times a margin that grows by the overshoot ratio and shrinks by only 0.05 per run, and a heavy kind never books less than the signature's pooled share (`booked_before()`).
2. **Learning key = the review entry's subkind**: a review entry records `subkind` `review/<size bucket>` (`s` up to 20 files, `m` up to 150, `l` above; `review_lenses.size_bucket()`), its signature (`review.py held-<mode>`) and its repository, but not its lens set. The queue learns per `(subkind, signature)` over the review rows naming a subkind (`learning.subkinded()`), so a lens set reaches the learning as soon as the review names it in the subkind; the queue needs no change for that.
3. **Own subkind replaces kind and pool**: once its subkind holds `history.MIN_RUNS` runs of its signature, a waiting review books that subkind's p95 times that subkind's margin, in place of the kind's and the pooled share of every alias (`load.narrowed()`). The pooled floor of decision 1 then no longer applies, since the subkind's own runs are the evidence; below `MIN_RUNS` everything stays as today. Other kinds keep today's learning: their subkind follows from the command, which the signature already separates.
4. **Symmetric margin**: after every run with `predicted`, the margin is multiplied by the ratio of what the run took to what its grant booked, overshoot and undershoot alike, still within 1.0 and 2.0 (`history.margin()`); `MARGIN_SHRINK` goes. The ratio was the largest over RAM and CPU until requirement 428 gave each resource its own margin.
5. **Follow-up outside the queue**: `review_lenses.hold()` of `kvb-code-review` names the lens set beside the size bucket in the subkind (lower case, at most 32 characters, `history.SUBKIND_NAME`), so two lens sets of one size bucket learn apart.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement 417"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧠 A · Queue learning"]
        A1["📊 Review rows learned per subkind and signature"] --> A2["🎯 A waiting review books its own subkind's share"]
        A2 --> A3["⚖️ Margin times the run's ratio both ways"]
        A3 --> A4{"🧪 Unit green with negative controls?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🔎 B · Lens set in the subkind"]
        B1["🏷️ review_lenses.hold() names the lens set"] --> B2{"🧪 Unit green?"}
        B2 -- "🔴 no: fix" --> B1
    end
    B2 -- "🟢 yes" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Learning per subkind

- [x] Review rows of one signature in `review/s` (2 %) and `review/l` (38 %) teach `(review/s, signature)` and `(review/l, signature)` stats of their own runs, beside the pooled `(review, signature)` stats (unit).
- [x] A waiting `review/s` entry books 2 % RAM and a `review/l` entry 76 % (38 % times its own margin 2.0), the `review/s` margin staying 1.0 (unit).
- [x] A review whose subkind has fewer than `MIN_RUNS` runs books the pooled signature as today (unit, negative control).
- [x] Rows of other kinds learn no subkind stats, and a test entry keeps its signatures map (unit).
- [x] `learned()` of the queue carries the subkind stats beside the signature ones (unit).

### Margin

- [x] After a run at 180 % of its booking and one at 75 %, the margin is 1.35; a margin at 2.0 falls to 1.5 after a run at 75 % (unit).
- [x] Margin and footprint of the self-tuning tests follow the symmetric rule (unit, `test_aimd.py`).

### Lens set

- [x] `review_lenses.hold()` names the lens that decides the RAM in the subkind (`review/s-quality`), and a review with it learns apart from one without (unit, `test_code_review.py`, `test_code_review_hold.py`; requirement 428, decision 6).

### Tests

- **Unit**: `tests/kvb_org_queue/test_review_ram_learning.py` (per subkind, pooled fallback, other kinds, `learned()`), `tests/kvb_org_queue/test_aimd.py` (symmetric margin).
- **Negative controls**: with `narrowed()` returning its input the `review/s` entry books 76 % and the test fails; without the `subkinded()` join `learned()` lacks the subkind stats and the test fails; the old shrink by 0.05 leaves 1.95 where the test expects 1.5.
