# 338 - Hub Line Quality Debt

## User Story

As the operator, I want the medium and low Quality findings the hub line
160-336 brought in cleared after its merge, so that the Quality job of later
pull requests runs green without a waiver.

## Decisions (operator-confirmed 2026-12-12; do not re-litigate)

1. **Scope**: the medium and low findings of the PR 24 Quality run
   49002138378 (4001 medium, 535 low). Critical and high were fixed or waived
   before the merge (cards fb847a54, 536255a7). Rejected: fixing all before the
   merge (blocks the release for days); waiving without a follow-up (the debt
   would stay).
2. **Order**: after PR 24 is merged and released; one pull request per rule
   family, largest first.

### Defaults (agent; the operator may override at the plan)

1. **Families**: `clean.clones` (2387), `clean.default-value` (973),
   `clean.complexity` (346), then `clean.parameters`, `clean.file-lines`,
   `clean.prefix-groups`, `clean.function-length`, `clean.folder-items`,
   `clean.tool-pragma`, `test.text-presence`, then the low findings.
2. **Fix over waive**: a finding gets a code change; a waiver only where the
   rule does not fit, as a `.qualityignore.yml` entry with its reason.
   `test.text-presence` takes no waiver: those tests are deleted or rewritten.
3. **Behaviour**: refactors only; the unit and e2e suites stay green on every
   pull request.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Count findings per family on master"] --> P2{"✅ Operator approves order?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · One family per pull request"]
        A1["🧩 Fix or waive one family"] --> A2{"🧪 quality check --rule green, suites green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
        AF -- "👍 next family" --> A1
    end
    AF -- "🏁 all families done" --> D1["🏁 Quality job green on master without a waiver"]
```

## Acceptance Criteria

### Findings

- [ ] `quality check --all` on master reports 0 medium findings.
- [ ] `quality check --all` on master reports 0 low findings, or each remaining
      one has a `.qualityignore.yml` entry with a reason.
- [ ] No `test.text-presence` finding is waived.

### Process

- [ ] Each family landed in its own pull request, named after the rule.
- [ ] The Quality job of the last of those pull requests ran green without a
      waiver.

### Tests

- Unit: `make unit` green on every family pull request.
- Integration: n/a: no new integration surface; refactors keep behaviour.
- E2E: `make e2e` green on every family pull request that touches
  `orchestrator/templates`.
