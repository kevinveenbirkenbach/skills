# 186 - Review Range from the Merge Base

## User Story

As an agent pushing a branch, I want kvb-code-review to review exactly my
branch's own changes, so that a moved upstream never makes the review cover
or stamp the wrong range (Main 2.0's race, 2026-12-02).

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Bug first**: `review_scope.push_base()` returns the `@{u}` tip and a
   named range `a..b` reviews from `a`; both move with upstream. The range
   starts at `git merge-base <base> <head>` instead.
2. **Stable verdicts**: script lenses stay keyed per patch (`diff_state`),
   agent lenses per file blob, so the merge base changes no cached verdict
   of an unchanged patch.

## Approach

```mermaid
flowchart TD
    subgraph A["🐞 A · Fix"]
        A1["🔀 merge-base in named() and push_base()"] --> A2{"🧪 Unit tests + negative control green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> D1["🏁 MEDUSA, install, tell Main 2.0, commit with operator OK"]
```

## Acceptance Criteria

### Scope

- [x] With upstream moved two commits past the branch point, `review.py target` reviews only the branch's own commits.
- [x] A named range `a..b` whose `a` is not an ancestor of `b` reviews from their merge base.

### Tests

- [x] Unit: both cases in `tests/test_code_review.py`, each failing on the old code.
- [ ] Integration: a stamp made before upstream moved still verifies after it moved.
- [x] E2E: n/a: no hub page involved.
