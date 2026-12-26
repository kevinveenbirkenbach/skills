# 309 - Rank badge under every avatar

## User Story

As the operator, I want every agent avatar to carry a rank badge right below it, so that I can read each agent's place in the hierarchy and its priority at a glance, wherever the agent appears.

## Decisions (operator-confirmed 2026-12-08; do not re-litigate)

1. **Library**: [kevinveenbirkenbach/rank](https://github.com/kevinveenbirkenbach/rank) `agent-rank-insignia.mjs`, pinned at commit `8773bb7` (allows priority `0`). Vendored into the hub as one static file with its MIT licence header and a test that pins its sha256. A CDN load was rejected: the hub works offline and signs what it serves.
2. **Format**: `digits: 3`, `base: 36`, `theme: "ceremonial"`, no flavor (neutral).
3. **Number = priority**: the agent's place in the operator's agent order (Agent priority page), 1-based, shown as `001`, `002`, … `00Z`, `010`. The operator is always `000`. An agent without a place counts after the ordered ones. A subagent shows its parent agent's number.
4. **Level = hierarchy** (pick "Stufe = Ranggruppe"): each organigram tier owns a rank group, and inside a tier the agent order picks the exact level:

   | Organigram tier | Level |
   | --- | --- |
   | Operator | 1 General |
   | Chair (top of the organigram) | 2 Lieutenant General |
   | Staff (organizers, single-segment offices) | 3 Major General, then 4 Brigadier General for the rest |
   | Line units (domain chairs, presidents) | 5 Colonel, 6 Lieutenant Colonel, then 7 Major for the rest |
   | Agent without an office | 9 Captain, 10 First Lieutenant, then 11 Second Lieutenant for the rest |
   | Subagent | 15 Senior Sergeant |
   | Unknown or "Unassigned" | 26 Rifleman |

   An agent holding several offices takes its highest tier. Rejected: levels in depth order (almost every agent a general, no visible difference), levels by agent order alone (rank would mirror priority, not hierarchy).
5. **Colour by domain**: each organigram dimension (domain) gets its own colour from one fixed palette, assigned by the domain name so it stays stable across reloads. Fixed colours: Operator, Chair, Staff, and a neutral grey for agents without an office. A subagent takes its parent's colour. Every colour keeps the library's ink contrast. Rejected: the agent's own colour (no group meaning), one colour per rank group (duplicates the insignia), one house colour (rank only by the symbol).
6. **Shapes by context**: `rounded` directly under every avatar; `shield` in the agent detail view (the popup that opens on a click on an agent). Other shapes stay available to later contexts through the same component.
7. **One avatar component**: the badge joins the existing ringed avatar (305: mode ring, priority ring), so `ringedFace` becomes one avatar component that draws face, rings and badge. Every call site uses it; no view draws a badge on its own. Refactored in a sidetree (`/kvb-code-refactor` rules: same behaviour plus the badge).
8. **Always readable**: the badge scales with the avatar and keeps its full title (`Level 9, Captain, priority 10, displayed as 00A in base 36`) as the quiet tooltip and `aria-label`. Below 20 px avatar size the badge still shows; the tooltip carries the detail.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Rank model"]
        A1["📦 Vendor rank 8773bb7 + sha256 pin"] --> A2["🧮 rank.js: level, number, colour per agent"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A2
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🎖️ B · One avatar component"]
        B1["🧩 Avatar = face + rings + badge"] --> B2["🔁 Every call site uses it"]
        B2 --> B3["🛡️ Shield in the agent detail view"]
        B3 --> B4{"🧪 Unit + e2e green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Library

- [ ] ~~The vendored file's sha256 equals that of `agent-rank-insignia.mjs` at rank commit `8773bb7`; a test fails on any other content.~~ superseded by 312 (operator pick 2026-12-09)
- [x] The hub serves the badge without any network request outside the hub (e2e: no request to github.com or a CDN).

### Rank model

- [x] The operator renders as level 1 with label `000`.
- [x] The chair renders as level 2; staff, line units and agents without an office follow the table in decision 4, the exact level inside a tier set by the agent order.
- [x] An agent's label is its 1-based place in the agent order in base 36, three digits; reordering on the Agent priority page changes the label, not the level.
- [x] A subagent shows level 15 with its parent's number and colour.
- [x] Two agents of the same domain share a colour; agents of two domains differ; the colour of a domain is the same after a reload.

### Avatar component

- [x] Every agent avatar in the hub (lists, queue cards, Match head and deck, radio rows, bubbles, hierarchy, agent detail) has the badge directly below it, drawn by the one avatar component.
- [x] The agent detail view shows the shield shape; every other place shows rounded.
- [x] Each badge has a quiet tooltip and `aria-label` with level name and priority; no native `title` is added.
- [x] No badge bursts its frame and no name wraps (306 design check stays green without new ALLOWED entries).

### Tests

- Unit: rank model table for each tier with a negative control (tier ignored → wrong level), label from the agent order with a negative control (fixed label), domain colour stability, sha256 pin with a negative control (edited vendor file fails).
- Integration: the avatar component renders face, rings and badge in a node probe for agent list, queue card and hierarchy; negative control: component bypassed, no badge.
- E2E: at 900 and 1440 px every avatar on Agents, Tasks, Match and Stream has a badge below it, the agent detail shows a shield, and a reorder on the Agent priority page changes the label after the signature.
