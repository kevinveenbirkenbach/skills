# 333 - Flow Time

## User Story

As the operator, I want to see how long every kind of work item takes from entering to done, split into waiting and working, in the burn charts, the queue clock, the Match deck, Home and the agent profiles, so that I see where work jams, including where it waits on me.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **A switch on the burn chart** (card 1970d2da7aa8f47f): the burndown and burnup view of requirement 001 decision 47 gets two more modes, `Flow` (a cumulative flow diagram: queued, running and done bands over time) and `Flow time` (a scatter of every finished item with p50, p85 and p95 lines and the trend selector of decision 55). Same scopes, hover and filters as the burn charts. Rejected: an own Flow sub-tab (one more tab), a Home tile only (no history).
2. **All kinds with wait and work** (card 06f80a8115d70ffb): queue jobs (queued, started, ended), register tasks (created, started, done), operator rows (queued, run), decision and commit cards (asked, picked), pull requests (opened, merged), subagent runs (decision 5). Each item has one flow record with its timestamps; wait time, work time and flow efficiency (work divided by total) derive from it; every view reads that record (SPOT). A filter picks the kinds. Rejected: queue and tasks only (hides the time work waits on the operator), totals only.
3. **Ring and p50 in the queue clock's centre** (card 4724ebc93b26e530): amends requirement 316 decision on the centre, see there.
4. **Match, Home, agent profile and routing** (card 5ee6154f1a0eb39a): a Match card carries an age badge (how long it has waited on the operator) and the deck head shows "you answer in p50 X"; Home gets a "waits on you" tile with p50 and p85 of operator rows and cards, slowest item first; an agent profile shows median flow time and efficiency of its items; the routing evidence of requirement 330 reads its minutes per run from the same flow records. Rejected: Match and Home only, nothing else.
5. **Combined burn, new kind `run`** (operator-confirmed 2026-12-11, pick 676802c4, decision a25f07bd): (a) the burn chart keeps one combined Burndown and burnup mode (the one view with both curves, decision 1's base, which the specs read); the four separate burn modes the Flow lane once built are rejected. (b) A seventh flow kind `run`, one subagent run, built from the `run` lines of the kvb-org-perform spawn log (`log.py`: time, minutes, description or task): entered = started = time minus minutes, done = time, so the routing evidence of requirement 330 and the flow records share one time source and no second measurement exists. Decision 2's list of kinds gains `run` (subagent runs; started, ended).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧾 A · Flow records"]
        A1["⏱️ One flow record per item: kind, entered, started, done"] --> A2["🧮 Wait, work, efficiency, percentiles"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["📈 B · Burn chart modes"]
        B1["🌊 Flow: cumulative flow diagram"] --> B2["🔵 Flow time: scatter, p50 p85 p95, trend"]
        B2 --> B3{"🧪 Unit and E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🃏 C · Match, Home, agent, routing"]
        C1["🏷️ Match age badge, head p50"] --> C2["🏠 Home tile waits on you"]
        C2 --> C3["🧑‍✈️ Agent profile median and efficiency"]
        C3 --> C4["🧭 Routing minutes from flow records"]
        C4 --> C5{"🧪 Unit and E2E green?"}
        C5 -- "🔴 no: fix" --> C1
        C5 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Flow records

- [x] Every queue job, register task, operator row, decision card, commit card and pull request the hub knows has one flow record with kind, entered, started (where the kind has one) and done timestamps (`flowtime.py`, `/api/flow`; queue history rows carry `enqueued` and `name`, register rows `created`).
- [x] Wait time is started minus entered, work time done minus started, flow time done minus entered; a kind without a start reports flow time only and no efficiency.
- [x] p50, p85 and p95 per kind come from one function every view calls (`flowtime.summary()`).

### Burn chart modes

- [x] The burn chart view has the modes Burndown and burnup (the one view of requirement 001 decision 47 with both curves), Flow and Flow time; the mode survives a reload (`page-flowchart.js`, localStorage `burn.mode`).
- [x] Flow draws queued, running and done as stacked bands over the shown window.
- [x] Flow time draws one dot per finished item, coloured by kind, with p50, p85 and p95 lines; hovering a dot names the item and its wait and work time.
- [x] The kind filter and the scopes of the burn charts apply to both new modes (an agent or line scope limits `/api/flow` to that agent).

### Match, Home, agent profile and routing

- [x] Every Match card shows an age badge with the time it has waited on the operator; the deck head shows the p50 answer time of the shown kinds (`match-age`; `matchAnswers()` over `FlowTime.matchKinds()` of the dealt cards, a command card counting as an operator row).
- [x] Home has a "waits on you" tile with p50 and p85 of operator rows and cards and the slowest open item first (the existing Waits on Operator tile gained the head and the order).
- [x] An agent profile shows the median flow time and the flow efficiency of the items that agent owns.
- [x] The routing evidence of requirement 330 reads minutes per run from the flow records; no second time measurement exists (`grep` finds one writer of flow timestamps per kind).

### Tests

- [x] Unit: wait, work, flow time and efficiency per kind, a kind without start, percentiles on fixed fixtures, the filter.
- [x] Integration: a queue job that runs and ends produces one flow record the burn chart, the queue clock and the routing evidence read alike.
- [ ] E2E: switch the burn chart to Flow and Flow time, hover a dot, read a Match age badge, the Home tile and an agent profile's median.
