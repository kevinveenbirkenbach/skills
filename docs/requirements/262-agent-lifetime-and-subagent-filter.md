# 262 - Agent Lifetime and Subagent Filter Everywhere

## User Story

As the operator, I want to hide every agent that has been silent longer
than a span I choose and to fold subagents into their parents, in every
area of the hub that shows agents, so that the lists show only the agents
that matter now.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator screenshots 2026-12-06 22:13. The Hierarchy's Agent
   Priority list shows 33 rows, among them subagents and long-dead
   sessions; the filter's Agents section lists dozens of agents with a
   count of 0. The operator asked that the filter apply to every area,
   the Hierarchy and the agents in particular.
2. **Lifetime row**: the filter's Agents section gets an "Active within"
   row. By default it follows the general time window
   (`page-time.js`) and names it, for example "Follow time window
   (6 d)". The chips 24 h, 48 h, 7 d, 30 d and a custom span decouple it
   from the window; "Follow time window" couples it again. The choice is
   stored with the shared filter of requirement 255, per browser.
3. **Active means the newest sign of life**: the newest of the agent's
   presence heartbeat, ask, card, radio post or call, queue job and
   register change. Rejected: the session heartbeat alone, which drops a
   parked agent that still talks on the radio.
4. **Subagents switch, default hidden** (on the board [480](480-the-board-steers-all-work.md) decision 9 adds marks and cards): a hidden subagent folds into its
   parent agent. Its rows and offices disappear; its counts, cards and
   messages count for the parent, so no total shrinks. Rejected: removing
   subagents outright (their counts would vanish) and showing them by
   default.
5. **Everywhere agents show**: the Hierarchy (organigram and Agent
   Priority; priority pins stay unchanged, hidden agents are only not
   drawn), the Agents overview and pages, the filter's own agent list,
   Stream, Queue, Radio and the charts. Match keeps every card of a silent
   agent, because the agent stands still until the operator decides
   (operator, chat 2026-12-29).
6. **Visible**: the filter badge counts hidden agents, and each area shows
   one line such as "12 agents hidden (silent > 48 h, subagents)" with
   Show all.
7. **Out of scope**: merging sessions that share a name, deleting agents
   or offices.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from screenshots + brainstorm"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⏱️ A · Lifetime and fold"]
        A1["🕓 Last sign of life per agent from the API"] --> A2["🎚️ Active within row: follow window, chips, custom"]
        A2 --> A3["🧬 Subagent switch folds into parent"]
        A3 --> A4{"🧪 Unit + integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🗺️ B · Every area"]
        B1["🏛️ Hierarchy, Agents, filter list"] --> B2["📰 Stream, Queue, Radio, charts"]
        B2 --> B3["🙈 N agents hidden line + Show all"]
        B3 --> B4{"🧪 E2E green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Lifetime

- [x] The Agents section shows "Active within" with "Follow time window"
      preselected and naming the window's span.
- [x] Changing the time window changes the lifetime while it follows; a
      picked chip keeps its span when the window changes afterwards.
- [x] With 48 h, an agent whose newest sign of life is 3 days old is
      hidden, and one that only posted on the radio an hour ago is shown.
- [x] The choice survives a reload in the same browser.

### Subagents

- [x] The Subagents switch is off by default and hides every subagent.
- [x] A hidden subagent's counts and cards count for its parent; the
      parent's total equals the sum shown with subagents.

### Areas

- [x] Hierarchy: neither the organigram nor Agent Priority draws a hidden
      agent; `rasci.py agents` order and pins are unchanged.
- [x] Agents overview, the filter's agent list, Stream, Queue, Radio and
      the charts leave hidden agents out; Match keeps their cards.
- [ ] ~~Each area shows "N agents hidden (…)" with Show all while one is
      hidden.~~ superseded by 298 (operator pick 2026-12-09)

### Tests

- Unit:
  - [x] the lifetime cut, follow and decouple, and the fold of counts into
        the parent, each with a negative control.
- Integration:
  - [x] the hub's agent data carries each agent's newest sign of life and
        whether it is a subagent with its parent.
- E2E:
  - [x] Chromium at 1366 and 390 px: 48 h hides an agent silent for 3 days
        in Hierarchy, Agents and Stream; the subagent switch folds
        a subagent into its parent; screenshots.
