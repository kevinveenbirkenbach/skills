# 331 - Serial or Parallel Execution

## User Story

As the operator, I want a work package to run either serially, one agent after another in one tree, or in parallel, in sidetrees merged at the end, chosen by the router of requirement 330, so that I trade merge conflicts and tokens against wall time per package instead of by habit.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Two mode skills beside the router** (card 094e7dbb836d8e3f): `kvb-org-parallel` is `kvb-org-swarm` renamed, `kvb-org-swarm` stays as an alias until every caller is migrated; `kvb-org-serial` is new: one package after another in one tree, no sidetrees, no merge, each step tested before the next starts. Rejected: modes inside the router skill (one larger skill), keeping `kvb-org-perform` separate.
2. **The router picks the mode** (card 8ff7d60c44e0b4b6): `kvb-org-route` scores `serial` and `parallel` per package with the triangle weights, from the evidence of past packages: minutes, tokens and the rate of merge conflicts and reruns. A package that touches files another running package touches is always `serial`, and so is a package that declares no files.
3. **Settable per level** (card e5ec36c9168fedcf): the mode and the maximum number of parallel lanes come from the effective setting of requirement 332, package over agent over general.
4. **Same bar in both modes**: serial and parallel keep the 90/5 bar and the review stage of `kvb-org-swarm`; serial skips only sidetree, merge and teardown.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔀 A · Rename and alias"]
        A1["🏷️ kvb-org-swarm becomes kvb-org-parallel"] --> A2["🔗 Alias kvb-org-swarm, callers migrated"]
        A2 --> A3{"🧪 Skill lint and tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["➡️ B · Serial skill"]
        B1["📝 kvb-org-serial: one tree, step, test, next"] --> B2{"🧪 Tests green?"}
        B2 -- "🔴 no: fix" --> B1
    end
    B2 -- "🟢 yes" --> C1
    subgraph C["🧮 C · Router picks the mode"]
        C1["📊 Mode evidence: minutes, tokens, conflicts, reruns"] --> C2["🚦 Overlapping files force serial"]
        C2 --> C3{"🧪 Tests green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Rename and alias

- [x] `skills/kvb-org-parallel/SKILL.md` holds the former swarm procedure; `skills/kvb-org-swarm/SKILL.md` is a short alias naming `kvb-org-parallel`.
- [x] No skill outside the alias names `kvb-org-swarm` as its procedure; `grep -rn 'kvb-org-swarm' skills/` lists only the alias and its changelog line.

### Serial skill

- [x] `skills/kvb-org-serial/SKILL.md` runs packages one after another in one tree: brief, change, targeted tests, next package; no sidetree, merge or teardown step.
- [x] Serial keeps the 90/5 bar and the independent review of the parallel skill.

### Router picks the mode

- [x] `route.py resolve` prints `mode: serial` or `mode: parallel` with the maximum lanes, and the reason.
- [x] Two packages that name an overlapping file resolve to `serial`, whatever the point; a package without declared files resolves to `serial`.
- [x] The spawn log records the mode and, per package, merge conflicts and reruns; the mode score reads them.

### Tests

- [x] Unit: mode score at both triangle corners; overlapping files force serial; the lane cap of the effective setting is honoured.
- [ ] Integration: a package resolved `parallel` creates sidetrees through `kvb-org-parallel`; one resolved `serial` runs in the caller's tree.
- [x] E2E: n/a; the hub views are requirement 332.
