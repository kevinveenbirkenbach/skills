# 251 - Agent Priority: Search, Rank Field, One Order

## User Story

As the operator, I want to find an agent in the priority list, type its
rank, and see the same order in Hierarchy and in the widget, so that I
place agents quickly and trust that every view shows one order.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator screenshots 2026-12-06 ~19:20. The list
   (`page-agent-order.js`, `state.agent_order`) holds 32 entries,
   subagents (`subagent general-purpose (opus) x2`) and dead sessions
   (`Main (session af1817ec)`) among them; Hierarchy (`organigram.js`)
   orders faces by office type and name instead.
2. **Live main agents, search, rank field, Hierarchy follows** (card
   270e969a705748ba): the list shows only live main agents; subagents
   follow their parent and are not listed; a dead session keeps its stored
   place but is hidden. A search field filters the list by name. Each row
   has an editable rank number: typing 3 moves the agent to place 3, one
   passkey signature as today. Hierarchy orders the faces within each
   level by the same priority and shows `#rank` on each; the page and the
   widget read the same list. Rejected: all 32 entries with search only,
   drag and arrows without a rank field.
3. **Out of scope**: the queue's use of the order (unchanged), the global
   filter (requirement 255).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Analysis + decision card"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🏅 A · One order"]
        A1["🧹 Live main agents only"] --> A2["🔎 Search field"]
        A2 --> A3["🔢 Rank field, signed"]
        A3 --> A4["🏢 Hierarchy sorts by priority, shows #rank"]
        A4 --> A5{"🧪 Unit + E2E green?"}
        A5 -- "🔴 no: fix" --> A1
        A5 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### List

- [x] `state.agent_order` as shown lists no `subagent …` entry and no
      session that `council.py list` does not report live; a hidden dead
      session keeps its stored place in `agent-order.json`.
- [ ] ~~Typing in the search field shows only agents whose name contains the
      text, case-insensitive.~~ superseded by 298 (operator pick 2026-12-09)
- [ ] ~~Entering rank 3 for an agent moves it to place 3 after one passkey
      signature; `rasci.py agents` shows the same order.~~ superseded by 305
      (operator pick 2026-12-09)

### One order

- [x] Within each Hierarchy level the faces stand in priority order, each
      with `#rank`; the Agents › Hierarchy page, the priority page and the
      widget show the same ranks for the same state.

### Tests

- Unit:
  - [x] the shown list drops subagents and dead sessions and keeps the
        stored order; negative control: without the filter the subagent
        entry appears.
  - [x] Hierarchy ordering within a level follows the priority list.
- Integration:
  - [ ] ~~the order action with a rank moves the agent and the next state
        reflects it.~~ superseded by 305 (operator pick 2026-12-09)
- E2E:
  - [ ] ~~Chromium at 1366 and 390 px: search, rank change, Hierarchy shows
        the same ranks; screenshots.~~ superseded by 298 (operator pick
        2026-12-09)
