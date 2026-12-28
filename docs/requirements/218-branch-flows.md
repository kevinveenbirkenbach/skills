# 218 - Branch Flows

## User Story

As the operator, I want to declare which branch flows into which, see the
whole flow as a diagram under Artifacts, and have new commits merged along it
automatically, so that, for example, IAM reaches the Store feature branch and
the HA database branch, and all three reach a further agent's branches,
without any agent having to remember it.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Manual edges between two branches**: an edge names a source branch and
   a target branch of one repository. Edges are set by hand in the diagram
   or through the skill's script; no automatic grouping by agent or name
   pattern. Rejected: selectors by agent or glob ("only an example").
2. **A database**: edges live in an SQLite table next to the hub's other
   databases (192's shared module), written through the hub after a passkey
   signature or through the skill's script on the host; agents read them
   with the same script (`--json`). Rejected: pkgmgr's per-worktree
   `flow.yml` as the source (it vanishes with the worktree); the script
   mirrors an edge's pull side into it so `pkgmgr worktree flow` shows it.
3. **Deterministic executor**: one script merges every edge whose source has
   commits the target lacks: `git merge --no-edit <source>` in the target's
   worktree, local only. Pushing stays an operator row (AGENTS.md).
4. **Busy target waits, conflict becomes a card** (operator pick): a target
   with uncommitted changes, an unfinished merge or a queue job running in
   its worktree is skipped until the next run. A conflict merges nothing
   (`git merge --abort`), turns the edge red, raises a hub card listing the
   conflicting files and sends a radio call to the agent working in the
   target worktree. A target branch without a worktree gets a merge in a
   temporary worktree that is removed afterwards.
5. **Timer plus hook** (operator pick): a host timer runs the executor every
   2 minutes; a `reference-transaction` hook nudges it at once when a source
   branch moves, installed only where the repository has no such hook of its
   own (else the timer alone serves it).
6. **Diagram under Artifacts**: a fourth type "Flow" next to Repos, Branches
   and Worktrees: a left-to-right layered graph per repository, nodes are
   branches with the lights of 194 and their behind count, edges show their
   last result (green merged, grey waiting, red conflict). Dragging from one
   node onto another proposes an edge; a click on an edge offers Remove and
   Run now. Simple first: automatic layout, no free placement; cycles are
   refused when the edge is added.
7. **The skill** `kvb-git-flow`: `flow.py add|remove|list|apply|status`
   with `--json`, the single entry for agents and for the host units.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm + questions"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["🗄️ A · Store and executor"]
        A1["🧱 flows table, flow.py add/remove/list"] --> A2["🔀 apply: behind check, busy skip, merge, abort on conflict"]
        A2 --> A3["⏱️ timer, reference-transaction nudge"]
        A3 --> A4{"🧪 Unit and integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🕸️ B · Diagram"]
        B1["🗺️ Flow type: layered graph, drag to connect, edge actions"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Store and script

- [x] `flow.py add --repo R --from A --to B` stores one edge; a second
      identical edge, an edge onto itself and an edge that closes a cycle are
      refused with exit 2 (`flow.py` cmd_add, `flows.py` refusal and
      Flows.add under an immediate transaction; `tests/test_flow.py`
      TestScript test_add_refuses_with_exit_2_and_mirrors_the_pull_list).
- [x] `flow.py list --json` prints every edge with its last run, result and
      conflicting files; agents read flows only through it (`flow.py`
      cmd_list, `flows.py` Flows.listed, `kvb-git-flow/SKILL.md` Rules).
- [x] The hub's `/api/flows` lists the same edges; adding or removing one
      there needs the operator's passkey signature over exactly that change
      (`flowing.py` flows_view, sign_flow, change_flow over `flows.py` item;
      `tests/test_hub_flows.py`).
- [x] Adding an edge mirrors the source into the target worktree's pkgmgr
      `flow.yml` pull list when that worktree exists (`flow.py` mirror
      through `pkgmgr worktree flow set`; an edge the hub added is mirrored
      by the next `apply`).

### Executor

- [x] `flow.py apply` merges each edge whose source has commits the target
      lacks, in topological order, so IAM → Store → further branches arrive
      in one run (`flow.py` apply, `merging.py` apply_edge, `flows.py` ordered;
      `tests/test_flow.py` TestApply
      test_one_run_merges_iam_through_store_and_ha_into_further_and_pushes_nothing).
- [x] A target with uncommitted changes, an unfinished merge or a running
      queue job in its worktree is skipped and stays grey (`merging.py` busy;
      `tests/test_flow.py` TestBusy, test_a_dirty_target_waits_and_merges_once_clean).
- [x] A conflict leaves the target unchanged (`git merge --abort`), marks
      the edge red with the files, raises a hub card and sends a radio call
      to the agent working there (`merging.py` merge_in, `flow.py` conflict_notices: a
      `kvb-org-operator` decision row `flow-<id>` and `radio.py send call`
      to the register's worker of that worktree, once per pair of heads;
      `tests/test_flow.py` TestApply
      test_a_conflict_leaves_the_target_unchanged_turns_the_edge_red_and_raises_card_and_call_once).
- [x] A target without a worktree merges in a temporary worktree that is
      removed afterwards, also after a failure (`merging.py` scratch_worktree;
      `tests/test_flow.py` TestApply
      test_a_temporary_worktree_is_removed_after_a_merge_and_after_a_failure).
- [x] Nothing is pushed (`flow.py` runs no push; the same test compares the
      remote's refs before and after).
- [x] The timer runs `flow.py apply` every 2 minutes; the hook nudges it
      when a source ref moves and is installed only where no
      `reference-transaction` hook exists (`kvb-orchestrator-flows.timer`,
      `.service`, `.path`, `scripts/orchestrator.sh` flows_units, only beside
      the installed skill scripts of the same tree; `flow.py`
      hook_state and HOOK_TEXT; `tests/test_flow.py` TestScript
      test_the_hook_nudges_only_for_a_source_branch_and_never_replaces_a_hook_of_the_repository).

### Diagram

- [x] Artifacts has the type Flow; it draws each repository's branches with
      edges left to right, lights and behind counts on the nodes, edge
      colours by last result (`page-state.js` ART_LISTS, `page-tree.js`
      treeCards, `page-flowgraph.js` flowCards, flowGroup, flowNode,
      flowEdge over `flowlayout.js` layout by longest path;
      `tests/test_hub_flow_layout.py` TestFlowLayout, TestFlowCards;
      negative control: a shortest-path layering puts the further branch
      beside the Store branch; the 217 filter gets the edges through
      `page-artfilter.js` artFilterContext and FlowLayout.context).
- [x] Dragging one node onto another opens a signed "Add edge" step; a
      click on an edge offers Remove and Run now (`page-flowgraph.js`
      flowDrag, changeFlow over `/api/flows/sign` and the passkey, flowSheet;
      the keyboard and 390 px way is the Add edge form, flowForm; runs after
      the install).
- [x] A cycle is refused before anything is signed (`page-flowgraph.js`
      changeFlow asks `/api/flows/sign` first and toasts its 409 reason
      through flowRefused; the drop target turns red through
      `flowlayout.js` refusal, which `tests/test_hub_flow_layout.py`
      test_refusals_mirror_the_hubs_refusal_case_by_case holds to
      `flows.py` refusal; negative control: a reverse-edge check misses the
      indirect cycle; `tests/test_hub_flows.py`
      test_a_cycle_a_self_edge_and_a_duplicate_are_refused_before_signing).

### Tests

- Unit:
  - [x] edge validation (duplicate, self, cycle), topological order, the
        busy checks; negative control: a cycle check that misses an
        indirect cycle (`tests/test_flow.py` TestEdgeValidation, TestOrder,
        TestStore, TestBusy).
- Integration:
  - [x] a fixture repository with IAM, Store, HA and a further branch:
        `apply` merges along the flow, a dirty target waits, a conflicting
        target stays unchanged and its edge turns red (`tests/test_flow.py`
        TestApply, TestScript).
- E2E:
  - [x] Chromium: the Flow type shows a fixture flow, an edge is added by
        drag and signed, a red edge shows its files, at 1366 and 390
        (`tests/e2e/test_artifacts_flow_e2e.py`; runs after the install).
