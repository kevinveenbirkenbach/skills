# 195 - Artifacts Lane: Type Switch with Repo Relations

## User Story

As the operator, I want to switch the Artifacts lane between repositories,
branches and worktrees, and see in the repository list which repository is
a fork of which, so that I find any artifact and its lineage at a glance.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Switch**: one segmented bar at the top of the lane, Repos, Branches,
   Worktrees, each an icon with its count; the filter field stays and
   filters the active type. Rejected: drill-down (one path at a time hides
   the cross-repository list).
2. **Repos view**: a list by default, a fork indented under its upstream
   with a ⑂ badge, each row with the traffic lights of requirement 194
   aggregated over its branches; a list/graph toggle shows the same
   repositories as nodes with fork and mirror edges. Rejected: list only,
   graph only.
3. **Colours**: every list uses the lights and tooltips of requirement 194.
4. **Relations source**: the repository remotes pkgmgr reports (origin,
   upstream URLs); a repository whose upstream URL is another listed
   repository's origin is its fork.

## Approach

```mermaid
flowchart TD
    subgraph A["🛠️ A · Implementation"]
        A1["🎚️ segmented type bar"] --> A2["🗂️ repos list with fork indent"]
        A2 --> A3["◎ graph toggle"]
        A3 --> A4{"🧪 Unit tests green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Switch

- [x] The lane shows Repos, Branches and Worktrees as one segmented bar with counts; the choice persists per browser (`page-artifacts.js` kindSwitch, `keep("artifacts-kind")`).
- [x] The filter field filters only the active type (`page-tree.js` treeCards, flatCards).

### Repos

- [x] A fork is listed under its upstream with a ⑂ badge; a repository without a listed upstream stays top level (`repolinks.js` ordered).
- [x] Each repo row shows the worst light per column over its branches, with the 194 tooltips (`BranchLights.combined`).
- [x] The graph toggle draws one node per repository and one edge per fork relation (`page-artifacts.js` fork links).
- [ ] The live tree carries every remote: pkgmgr `branch tree` writes `remotes` per repository (package-manager `tree.py`, `test_json_names_every_remote_so_a_fork_finds_its_upstream`); live after the pkgmgr release and the skills lock pin. Hub side done: `tree.py` repo() passes `remotes` through and `repolinks.js` remotesOf reads it, falling back to `remote` as origin.

### Tests

- [x] Unit: the fork pairing from remote URLs, including a mirror and a repository without remotes.
- [x] Integration and E2E: `test_artifacts_kinds_e2e.py`, a fixture with a fork renders the indent and the badge; switching types keeps the filter text and shows the matching rows.
