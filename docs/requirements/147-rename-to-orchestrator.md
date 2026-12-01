# 147 - Rename to Orchestrator

## User Story

As the operator, I want the hub called "Orchestrator" everywhere I read its
name, so that its name fits a tool that manages people and agents alike.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Visible names now**: the page title, heading, passkey display name,
   docs, skill texts and service descriptions say "Orchestrator" instead
   of "Agent Orchestrator".
2. **Technical ids stay**: `kvb-orchestrator` services, container, image,
   the `kvb_orchestrator` package and saved browser keys keep their names,
   so nothing breaks. Rejected: a full rename with migration.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🏷️ A · Rename"]
        A1["✏️ Visible strings to Orchestrator"] --> A2{"🧪 Unit and E2E green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Names

- [x] `grep -rn "Agent Orchestrator"` over the repository finds only
      changelog or history entries.
- [x] The page title, heading and passkey display name read "Orchestrator".
- [ ] Service names, the container, the package and storage keys are
      unchanged.

### Tests

- Unit:
  - [x] A check that no visible "Agent Orchestrator" string remains, with a
        negative control.
- Integration:
  - n/a: no behaviour change.
- E2E:
  - [ ] The page title and heading read "Orchestrator".
