# 226 - Internal and External

## User Story

As the operator, I want everyone the hub knows to be internal or external,
whether human or AI, so that rights and views follow who belongs to us, not
what kind of mind acts.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **One list of principals** (card bb1fbe667a532db9): the people of 192
   and the agents become one list of principals; each is `internal` (the
   operator, the agents, the crew) or `external` (outside contributors and
   Matrix users). Human or AI is no category anywhere, the Agents overview
   included; rights come from roles (operator, agent, guest). The operator
   may itself be an agent later. Rejected: keeping a human/agent split, one
   gateway account.
2. **Quiet marking**: diagrams and lists show internal and external
   unobtrusively (an outline style or a small mark on the face, explained in
   the legend and tooltip), never as a loud colour.
3. Storage stays in `people.db` through the shared SQLite module of 192.
4. **New principals start external** (card 0a37edd8e5b1be6c): a newly
   confirmed principal is an external guest, least privilege; the operator
   raises it to internal with the passkey. Rejected: starting internal.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm + cards"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["👥 A · Principals"]
        A1["🗃️ people.db: scope internal/external, roles"] --> A2["🖼️ Views: no human/AI split, quiet scope mark"]
        A2 --> A3{"🧪 Unit, integration and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] Every principal carries `scope` (`internal` or `external`) and roles;
      existing people and agents migrate to `internal`, unknown outside
      accounts to `external` (`people.py` PRINCIPAL_COLUMNS, People.migrated,
      roles_problem; `graph.py` nodes; `participants.py` participants;
      `humans.py` node_of;
      a newly confirmed principal starts external, the signed
      `/api/humans/principal` changes scope and roles).
- [x] No view filters, groups or labels by human versus AI; the Agents
      overview groups by internal and external (`humanagents.js` FILTERS,
      shown, merged: internal records on the inner ring, external on the
      outer; `page-humans.js` scopeSwitch, principalForm;
      `page-constants.js` NODE_KINDS; `page-home.js` person tile).
- [x] Orbit, chord, swimlane and lists mark external principals with one
      quiet style, named in the legend and the tooltip (a dashed ring:
      `page-graph-layout.js` nodeMark, `page-graph-charts.js` swimlane and
      legend, `page-dom.js` face, agentLink, agentFace; `style-humans.css`
      scope-ring, scope-swatch).

### Tests

- Unit:
  - [x] the migration of today's people and agents into principals, with a
        negative control (`tests/test_hub_principals.py` TestMigration,
        TestRoles, TestViews; `tests/test_hub_humans.py`,
        `tests/test_hub_people_mapping.py` TestOrbit).
- Integration:
  - [x] the people API returns scope and roles; a role change needs the
        operator's signature (`tests/test_hub_principals.py`
        TestPrincipalHub).
- E2E:
  - [x] Chromium: Agents overview groups internal and external, the legend
        names the mark, no human/AI switch remains
        (`tests/e2e/test_internal_external_e2e.py`,
        `tests/e2e/test_human_agents_e2e.py`; runs after the install).
