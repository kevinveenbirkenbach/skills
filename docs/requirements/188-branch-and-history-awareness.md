# 188 - Branch and History Awareness

## User Story

As the operator, I want every commit in every repository checked against what
other branches, sidetrees, pull requests and the history already hold, so that
nobody builds a second implementation of something that exists (core PR 3374
added `meta/lifecycles.yml` while the IAM branch, PR 2006, already had
`meta/lifecycle.yml`; nothing flagged it).

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Extend find_fix**: `skills/kvb-git-merge-fix/scripts/aware.py` sits
   next to `find_fix.py` (CLI unchanged) and serves every repository;
   `kvb-git-commit-next` step 1 and the score call it. Core's legacy project
   skill `.claude/skills/commit-next` is retired in favour of the global
   one. Rejected: a separate `kvb-check-novelty` skill (two places would
   search branches) and a kvb-code-review lens (push time is too late).
2. **What is compared**: every local and remote ref; every worktree and
   sidetree on the host with its staged and unstaged changes (other
   agents' work in progress); open pull requests of origin, upstream and
   forks through `gh`. Matchers: `git patch-id --stable` per commit and per
   staged diff; added paths with a similar name (normalised basename:
   case, plural, separators; edit distance ≤ 2) in another ref's tree;
   content similarity of added files and hunks (shingled fingerprints).
   Rejected: refs only, and PRs without sidetrees.
3. **History**: the score drops when the change re-adds what a commit on the
   default branch removed or reverted, churns a file changed and reverted
   in the last 30 days, or repeats a subject of the last 90 days.
4. **Two fields and a gate**: 🌿 Branch (100 % = nothing similar elsewhere,
   an exact patch-id twin = 0 %) and 📜 History; the commit table names
   the best match (ref, path). Below 80 % on either stops the commit like
   `kvb-git-commit-next` step 2: `kvb-think-dialectic` on both candidates,
   then the operator's pick. The fields join `kvb-quality-score` (Quality
   repo, separate requirement).
5. **Shared SQLite cache**: one database in the shared agents directory
   (`agents-shared/aware.sqlite3`) for all repositories and sessions: per
   repository (keyed by root commit) and ref tip the patch-ids, added paths
   and fingerprints, extended incrementally from the last indexed tip; `gh`
   answers kept 15 minutes with ETag. No query runs twice for the same tip.
   Rejected: a JSON file per repository (no sharing across clones and
   forks) and no cache.
6. **Every repository**: nothing in `aware.py` names core; repository
   specifics (default branch, forks) come from git remotes and `gh`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗄️ A · Index and cache"]
        A1["🧮 SQLite schema, incremental ref indexing"] --> A2{"🧪 Unit tests green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🔎 B · Matchers"]
        B1["🧬 patch-id, similar paths, fingerprints"] --> B2["🌳 sidetrees + gh PRs"]
        B2 --> B3{"🧪 lifecycle vs lifecycles reproduced?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> C1
    subgraph C["📜 C · History and scores"]
        C1["↩️ re-add, churn, repeated subject"] --> C2["🌿📜 scores + gate in commit-next"]
        C2 --> C3{"🧪 Tests green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK, retire core commit-next"]
```

## Acceptance Criteria

### Index

- [x] `aware.py index --repo <r>` stores each ref tip once; a second run with unchanged tips runs no `git log` (counted by a test double).
- [x] Two clones of the same repository share one index (keyed by root commit).

### Matchers

- [x] Staging `meta/lifecycles.yml` in a fixture where another branch holds `meta/lifecycle.yml` gives 🌿 below 80 % and names that branch and path.
- [x] A staged diff with the same patch-id as a commit on another ref gives 🌿 0 %.
- [x] Staged changes in another worktree of the host count as a match (`aware.py` sidetree_matches; `tests/test_aware.py` TestSidetree).
- [x] An open PR whose diff holds the change counts as a match; a second check within 15 minutes makes no `gh` call (`aware.py` pr_matches; `tests/test_aware.py` TestPullRequests).

### History

- [x] Re-adding a file the default branch deleted lowers 📜 and names the deleting commit.
- [x] A change with no similar history keeps 📜 at 100 %.

### Gate

- [x] `kvb-git-commit-next` step 1 runs `aware.py score`; below 80 % it stops with both candidates for dialectic.

### Tests

- [ ] Unit: each matcher, the score formula, the cache hit, with negative controls.
- [ ] Integration: a fixture repository with three branches, a worktree and a stubbed `gh`.
- [x] E2E: n/a: no hub page; the hub shows the fields through the score block of the Quality requirement.
