# 303 - Master Cleanup Never Runs on Open

## User Story

As the operator, I want the master cleanup to show its last stored plan
when I open it and to plan again only when I click, so that looking at the
cleanup never starts work on my machine.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Last plan + Plan button**: opening the master cleanup runs nothing.
   It shows the stored plan and its age. A ↻ Plan button runs the dry
   runs and stores the new plan.
   - Rejected: none recorded with the 2026-12-07 pick.
2. **Rule**: skills never run without an operator click.
3. **State**: implemented; this requirement records the rule and pins it
   with tests.
4. **Relation**: refines requirements 198, 224 and 275 (master cleanup).
5. **Files**: `orchestrator/templates/page-master.js`, `page-cleanup.js`,
   `orchestrator/client/master.py`, `orchestrator/client/cleanup.py`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the 2026-12-07 picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧹 A · Cleanup sheet"]
        A1["📂 Open: load the stored plan and its age"] --> A2["↻ Plan button runs the dry runs"]
        A2 --> A3["🔍 Audit: no skill run without a click"]
        A3 --> A4{"🧪 Unit + integration + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (sheet screenshot with plan age)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Opening

- [x] Opening the master cleanup issues no request that starts a dry run
      or a skill; the hub log shows no run for that open.
- [x] The sheet shows the stored plan and its age (for example "planned
      3 h ago"): `masterAge()` in `page-master.js` reads the served
      `generated_at`.
- [x] With no stored plan, the sheet shows an empty state and the ↻ Plan
      button, and runs nothing.

### Planning

- [x] Clicking ↻ Plan runs the dry runs once and replaces the stored plan;
      the age resets.

### Rule

- [x] No code path of the cleanup starts a skill without an operator
      click event (checked by the integration test over every route the
      sheet calls).

### Tests

- Unit (`tests/test_hub_master.py`, `tests/test_master_cleanup.py`):
  - [ ] plan load with and without a stored plan, age formatting;
  - [x] negative control: an open handler that calls the planner fails
        the test.
- Integration:
  - [x] fake runner: opening the sheet records zero runs; ↻ Plan records
        exactly one dry-run set.
- E2E:
  - [ ] Chromium (`tests/e2e/test_master_cleanup_e2e.py`): open the
        sheet twice, assert no run and the shown age; click ↻ Plan,
        assert one run and a fresh age.
