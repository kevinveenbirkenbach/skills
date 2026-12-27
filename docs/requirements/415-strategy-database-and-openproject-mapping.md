# 415 - Strategy database with optional OpenProject mapping

## User Story

As the operator, I want vision, mission, strategy, tactics and OKRs in one
linked database in the hub, with one objective per agent tied to a company
key result, so that every agent and I see the same goals, and I can map any
item to OpenProject when a connection exists.

## Decisions (operator-confirmed 2026-12-19; do not re-litigate)

1. **SQLite in the hub state** (pick 18d69ae2). One file beside the hub's
   other stores, backed up with them; agents reach it only through the hub
   API and MCP, never the file. Rejected: PostgreSQL (a new service and
   credentials), a graph database (heavy for a shallow link depth).
2. **One item table plus typed links** (pick a1252315). Every item has a
   type (vision, mission, strategy, tactic, objective, key result,
   initiative, task, requirement, agent) and typed links (parent, serves,
   blocks, relates). Rejected: one table per level (a schema change per new
   type, no twin for every OpenProject type).
3. **Signed top, agents propose and report** (pick a043da82). Vision down to
   key results change only with the operator's passkey signature. Agents
   may link their tasks to a key result, report progress with a proof (a
   test, commit or run), and propose new items as cards. Every change goes
   to the audit log. Rejected: everything signed (too many cards), free
   agent edits (a forged goal acts before review).
4. **Objective per agent, linked to a company OKR** (pick fd9f3b7c). Each
   agent has one objective with up to three key results pointing to a
   company key result; the hub shows it beside the agent and injects it at
   session start; every card names the key result it serves. Rejected: goal
   per task only, a free-text goal line.
5. **Mapping is optional and per item** (pick e5b9c84d). Not every item maps.
   From an item one either links an existing OpenProject item or creates a
   new one, which is linked at once; both only while a connection exists.
   Any local item type maps to any OpenProject target (work package of any
   type, project, version).
6. **Agents propose, the operator signs the create** (pick c9c78580). An
   agent may propose linking or creating for an item it owns; the card shows
   target project, type and fields; the signature performs and links it.
7. **Status and progress sync, signed fields need a card** (pick 7165bfd8).
   Status, progress, comments and dates sync both ways at once; an
   OpenProject change to a signed field (title, goal text, parent link from
   vision to key result) arrives as a card, and until it is signed the hub
   keeps its value. Unlinking deletes nothing on either side.
8. **Every connection kind** (pick 0a573eff, "all 4 possible"): a dedicated
   bot user's API token in a read-only key file, the operator's own token,
   OAuth per user, or no connection. Without one the link and create
   actions are hidden. The token never reaches an agent; every OpenProject
   call is audited.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗄️ A · Store"]
        A1["🧩 SQLite items + links + audit"] --> A2["✍️ Signed changes, agent proposals"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🧑‍🚀 B · Agents"]
        B1["🎯 Objective per agent, session-start injection"] --> B2["🔗 Card names its key result"]
        B2 --> B3{"🧪 Tests green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🔄 C · OpenProject"]
        C1["🔌 Connection kinds, key file read-only"] --> C2["🔗 Link or create per item via card"]
        C2 --> C3["🔄 Two-way sync, signed fields as cards"]
        C3 --> C4{"🧪 Integration against a test OpenProject?"}
        C4 -- "🔴 no: fix" --> C1
    end
    C4 -- "🟢 yes" --> D1["🏁 Review, commit card, install card"]
```

## Acceptance Criteria

### Store

- [ ] The hub keeps items, links and the audit in one SQLite file in its
      state folder; no API or MCP route returns the file path.
- [ ] An item of any type in decision 2 can be created, linked and read
      through the API; an unknown type or link kind is refused.
- [ ] A change to a signed field of a vision to key result item without a
      passkey signature is refused and logged.
- [ ] An agent's progress report without a proof is refused; with one, the
      key result's progress and its proof show on the item.

### Agents

- [ ] Each agent has at most one objective with at most three key results,
      each linked to a company key result; a fourth is refused.
- [ ] A session start prints the agent's objective and key results.
- [ ] decision_request and the commit card accept a key result id and show
      it on the card; an unknown id is refused.
- [ ] The hub shows every agent's objective beside its name.

### OpenProject

- [ ] With no connection configured the link and create actions do not
      appear, and the API refuses them.
- [ ] Each of the four connection kinds of decision 8 connects in an
      integration test against a test OpenProject; the token never appears
      in an API answer, a log line or an MCP result.
- [ ] Linking an existing work package, project or version by id records
      the mapping; unlinking removes only the mapping.
- [ ] An agent's create proposal becomes a card; only its signature creates
      the OpenProject item and links it.
- [ ] A status or progress change on either side reaches the other within
      one sync cycle; an OpenProject change to a signed field becomes a card
      and the hub value stays until it is signed.

### Tests

- Unit: item and link validation, signature gate, proof gate, objective
  limits, mapping records, sync field classification, token redaction.
- Integration: a test OpenProject container: each connection kind, link,
  create via signed card, two-way status sync, signed-field card.
- E2E: Playwright on the hub: an agent's objective beside its name, a card
  naming its key result, the link and create buttons hidden without a
  connection; screenshots for the feedback checkpoint.
