# 196 - Branch Rows with Traffic Lights

## User Story

As the operator, I want each branch row of a repository to show the four
traffic lights of requirement 194 instead of a mini graph and four "none (no
rule)" chips, so that a repository card reads at a glance.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Lights**: each branch row starts with the lights Tree, Merge, Remote and
   Upstream of requirement 194, with their tooltips.
2. **Rules only if set**: a commit, merge, push or pr chip appears only for a
   rule that exists; "none (no rule)" chips go. Rejected: a grey rule column
   (noise for the common case).
3. **No mini graph**: the circle row of branch names above the rows goes.
4. **Worktree**: a slim sub-row under its branch with its own Tree light.

## Approach

```mermaid
flowchart TD
    subgraph A["🛠️ A · Implementation"]
        A1["🚦 lights in branch rows"] --> A2["🧹 drop no-rule chips and mini graph"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] Every branch row renders four lights from `BranchLights.lights()` (`page-tree.js` branchRow).
- [x] A branch without any lane rule shows no rule chip; the `none` chips appear only on hover or focus, so a rule can still be set (`style-ancestry.css`).
- [x] The repository card renders no branch circle row (Home tiles keep it).

### Tests

- [x] Unit: a branch with and without rules, the lights per row.
- [x] Integration: n/a: covered by the page render test.
- [x] E2E: the computer-inventory card from the operator's screenshot fits one screen height.
