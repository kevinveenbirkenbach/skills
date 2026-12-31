# 350 - One Routing Table in Controls

## User Story

As the operator, I want one table under Controls that sets the model, the
effort and the place of each kind of work, per repository and with its
limits, so that I steer local, cloud and CI work from one page and see why
every cell holds its value.

## Decisions (operator-confirmed 2026-12-13; do not re-litigate)

1. **One page** (pick 42fb367c): Controls › Routing replaces Rules › Routing
   and Controls › Models. The task classes of `matrix.json` and the purposes
   of `models.json` become one list of work classes: the names both use
   (lookup, mechanical-edit, judgement) become one row each, review-small and
   review-full become the two tiers of review-lens, and score-fill, language
   and speech show as hub-internal, always local. The secret rules of 341
   decision 4 move with Rules › Routing into this page. Rejected: two pages with
   place columns (the name overlap stays); a repositories × classes grid
   (hard to edit); a read-only file view.
2. **Columns**: tier with the resolved model per harness, effort, agent place
   (auto, local, cloud), job place (auto, queue, vm, ci) and evidence (ok
   share, minutes, tokens from evidence.py).
3. **Levels**: matrix, general, repository, agent, package; the repository
   level is new. A repository row shows its visibility, the Claude GitHub App
   and ruleset state, its default place and its start mode; the hub fetches
   those facts from GitHub and caches them in the routing setting, so
   `route.py` stays offline (plan pick dbe62393 D8).
   Every effective cell shows the level it comes from and, when locked, the
   rule that locks it (secret rule, missing ruleset, private repository).
4. **auto matches needs to abilities**: a class declares what it needs
   (secrets, host state, privileged Docker, expected minutes), a place
   declares what it offers; auto takes the first place that offers all, and
   the cell says why. The class defaults follow pick 68e1d226: lookup and
   mechanical-edit local, the long classes cloud for public repositories.
5. **Limits and switches**: the Limits tab edits the gate of 348 (cloud
   fuse, 0 for none and by default; usage threshold; CI caps; lanes) and
   holds the stage-2 Auto-start switch and the cloud environment pin of 347.
6. **One source**: `route.py`, `modelmap.py` and the cloud starter read the
   same routing setting (`mirror_routing`); the `models.json` purposes are
   derived from it, and no second editor exists.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗂️ A · One setting"]
        A1["🔗 Merge classes and purposes into work classes"] --> A2["🏢 Repository level, needs and abilities"]
        A2 --> A3["🧮 route.py, modelmap.py and the starter read one setting"]
        A3 --> A4{"🧪 Unit and integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🗺️ B · Controls › Routing page"]
        B1["📊 Work, Repositories, Limits and Audit tabs"] --> B2["🔒 Source level and lock reason per cell"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Page

- [ ] Controls has one Routing page with the tabs Work, Repositories, Limits
      and Audit; Rules › Routing and Controls › Models no longer exist and
      their old links open the new page.
- [ ] Each effective cell's tooltip names its source level, and a locked
      cell names the rule that locks it.

### One source

- [x] Changing a class's agent place to local makes the next
      `route.py resolve` of that class print `where: local` without a
      release.
- [x] `modelmap.py` and `route.py` return the same model for every class and
      harness.
- [ ] `models.json` has no editor of its own; its purposes are derived from
      the routing setting.

### Repositories

- [ ] A repository row shows its visibility as GitHub reports it, the App and
      ruleset state and its default place.
- [x] A private repository resolves to local until the operator opts it in.

### auto

- [ ] A class that needs privileged Docker resolves to vm only while the 347
      smoke record says privileged containers run, else to ci.
- [x] A class whose files match a secret rule resolves to local, and its
      cell names the rule.

### Tests

- Unit:
  - [ ] The class and purpose merge, the level order, needs against
        abilities, the lock reasons.
- Integration:
  - [x] A routing setting saved through the hub API is what `route.py` and
        `modelmap.py` read.
- E2E:
  - [x] In the hub, editing a cell and reloading keeps the value, and
        `route.py resolve` follows it (`tests/e2e/test_routing_tab_e2e.py`,
        whose second step opens the page anew and reads every edited cell, then
        asks `route.py resolve`).
