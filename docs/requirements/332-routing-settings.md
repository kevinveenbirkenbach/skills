# 332 - Routing Settings in the Hub

## User Story

As the operator, I want to place a point in a quality, speed and tokens triangle and edit the routing matrix under Rules, and override both per agent profile and per work package, so that the router of requirements 330 and 331 follows my trade-off and I always see which value applies and where it comes from.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **General setting under Rules, sub-tab Routing** (answer to card bbe8fe8ea12f0e78): the triangle, the matrix of requirement 330 with tier, effort, pin and live numbers per cell, the default mode and the maximum parallel lanes.
2. **Triangle corners Quality, Speed, Tokens** (card 8a1d896090a302a8): the operator drags one point; its weights `q + s + t = 1` are shown as numbers next to it.
3. **Package over agent over general** (card e5ec36c9168fedcf): an agent profile may set its own point, mode, allowed tiers and pins; a work package (register task, queue job, card) may set mode, tier and pin wherever the spawn path can carry them. The most specific set value wins; the hub shows the effective value and its source level. Rejected: agent and general only, package and general only.
4. **Signed settings**: every change at every level is a signed hub setting, like every other control.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔺 A · Rules sub-tab Routing"]
        A1["🎯 Triangle with draggable point and weights"] --> A2["🗂️ Matrix: tier, effort, pin, live numbers"]
        A2 --> A3["🔀 Default mode and lane cap"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["👤 B · Agent profile and packages"]
        B1["🧑‍✈️ Agent profile: point, mode, tiers, pins"] --> B2["📦 Package: mode, tier, pin where carried"]
        B2 --> B3["🧾 Effective value with source level"]
        B3 --> B4{"🧪 Unit and E2E green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Rules sub-tab Routing

- [x] Rules has a sub-tab Routing with a triangle whose corners read Quality, Speed and Tokens; dragging the point updates the three weights, which always sum to 1.
- [x] The matrix shows per task class tier, effort, pin, runs, success rate, tokens per run and minutes per run; editing a cell saves a signed setting.
- [x] A pin to a harness without adapter is refused with the reason.
- [x] Default mode (`serial`, `parallel`) and the maximum parallel lanes are set here.

### Agent profile and packages

- [x] An agent profile can set its own point, mode, allowed tiers and pins; unset fields show the inherited value greyed with its source.
- [x] A register task, a queue job and a card can carry mode, tier and pin; a level the spawn path cannot carry shows no field (the spawn path carries a register task id as `--package`: the task card's menu and a queue job's sheet edit `routing.packages[<task>]` through one signed routing save; an operator row, a job without a task and a Match card show no field).
- [x] `route.py resolve --agent <name> --package <id>` prints each effective value with its source level (`package`, `agent`, `general`).

### Tests

- [ ] Unit: precedence package over agent over general for point, mode, tier and pin; weights sum to 1 after any drag; refused pin.
- [ ] Integration: a saved setting at each level reaches `route.py resolve`; a signature check rejects an unsigned change.
- [ ] E2E: drag the point, edit a matrix cell, set an agent override and a package override, and read the effective value with its source in the hub.
