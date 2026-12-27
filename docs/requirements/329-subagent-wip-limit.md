# 329 - Subagent WIP Limit as a Signed Hub Setting

## User Story

As the operator, I want the number of live subagents to be a work-in-progress
limit I set once in the hub, signed with my passkey and shown on the Tasks
board, which every agent's spawn gate reads, so that the cap is deterministic,
visible and out of reach of the agents it limits.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **A signed hub setting** (since [480](480-the-board-steers-all-work.md) decision 8 the chairman changes limits of the board too). Two values: live subagents per session and a
   hub-wide ceiling over all sessions. Changed only by a passkey-signed
   operator action like every other hub setting. Rejected: a constant in
   kvb-org-perform (needs a commit to change); a key in the agent-writable
   `limits.json` (an agent could raise its own cap).
2. **WIP units by model (operator pick 2026-12-09).** A subagent counts by its model: opus
   1, sonnet 0.5, haiku 0.25; the limit is in these units, so the interim cap
   of 4 opus stays 4. Rejected: one unit for every model (cheap models would
   be capped like expensive ones).
3. **Defaults (operator pick 2026-12-09).** 4 per session, 12 hub-wide. The hub-wide ceiling
   is shared first come, first served; a session at its own limit waits even
   if the hub has room.
4. **On the board** (replaced by [480](480-the-board-steers-all-work.md) decision 7: the limit stands on the column). The Tasks kanban shows per session "n of limit" beside
   its running column and the hub-wide sum in the board's header; a session
   at its limit shows the WIP mark.
5. **Read by the spawn gate.** The spawn and resume gate of requirement 326
   reads the setting from the hub; hub unreachable or the setting missing
   means the default (fail closed), named in the refusal line.
6. **Later (not in this requirement):** a memory budget that derives the cap
   from the editor's free memory and the measured cost per spawn, once 326
   records those costs.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⚙️ A · Setting"]
        A1["🔏 Signed setting: per session, hub-wide"] --> A2["📡 Read route for the spawn gate"]
        A2 --> A3{"🧪 Unit green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["📋 B · Board"]
        B1["🧮 WIP n of limit per session on the kanban"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshot of the board)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Setting

- [x] The setting changes only through a passkey-signed operator action; an
      unsigned or replayed change is refused (settings key `wip`, signed
      item kind `wip`, form under Rules › Routing).
- [x] The read route returns both values and the units per model
      (`GET /api/wip`).
- [x] Without the setting the read route answers the defaults.

### Gate

- [x] The spawn gate of 326 refuses the fifth opus spawn of a session at
      limit 4, and an eighth sonnet spawn of a session already holding two
      opus (by the units the fifth sonnet is already refused).
- [x] With the hub unreachable the gate applies the defaults and says so.

### Board

- [x] The Tasks kanban shows "n of limit" per session and the hub-wide sum;
      a session at its limit carries the WIP mark (`GET /api/wip` carries
      `live` from the spawn gate's ledgers; per-session pills beside the
      Running column head, the hub-wide pill in the board bar).

### Tests

- Unit: setting store and signature check; WIP arithmetic with the model
  units; gate decisions from a fake hub answer, each with a negative
  control.
- Integration: hub route served by the test hub, read by the gate's client.
- E2E: Playwright spec: the board shows "n of limit" and the WIP mark.
