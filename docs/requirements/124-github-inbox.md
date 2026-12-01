# 124 - GitHub Inbox across Accounts

## User Story

As the operator, I want every pull request, issue, review request and
mention of all repositories I can reach, under infinito-nexus and
kevinveenbirkenbach, in the hub's Tasks page and statistics, so that I see
all important GitHub communication without another tab.

## Decisions (operator-confirmed 2026-11-29; do not re-litigate)

1. **Host sampler, read-only**: a host service reads GitHub with the
   operator's existing `gh` login and writes `github.json` into the kept
   directory the hub mounts read-only, like the resources sampler. No token
   enters the hub container. Rejected: a token stored in the hub; an own
   GitHub App.
2. **Sources, configurable**: owners infinito-nexus and kevinveenbirkenbach
   by default; per source a switch: waits on me (review requested, assigned,
   mentioned, own PRs with new reviews or red checks; on by default), all
   issues of repositories where I am admin, all open PRs, issues and PRs I
   created. The switches live in the hub settings.
3. **Tasks page source**: GitHub items join the Tasks page as a source next
   to agent tasks (list and board), with the filter chip `Source: Agents |
   GitHub PRs | GitHub issues`; each item links to GitHub and, for
   infinito-nexus/core and its forks, to MIG for Infinito detail (image
   pins, Playwright results) instead of copying that logic. No new tab.
4. **Statistics**: a GitHub tile on Home (open PRs, issues, waiting on me,
   oldest age) and a GitHub panel in Resources (counts and age over the
   window of 119).
5. **Budget**: the sampler uses conditional requests and GraphQL batches,
   polls every 5 minutes, and stays under 10 % of the hourly rate limit;
   the tile shows the last sample time.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📥 A · Sampler"]
        A1["🛰️ Host sampler with gh login"] --> A2["⚙️ Source switches"]
        A2 --> A3{"🧪 Unit green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["📋 B · Tasks and stats"]
        B1["🗂️ GitHub source on the Tasks page"] --> B2["📊 Home tile and Resources panel"]
        B2 --> B3{"🧪 Unit and E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Sampler

- [x] One sampler run writes `github.json` with the open PRs and issues of
      both owners as a fixture-recorded GraphQL answer defines them.
- [x] The hub container has no GitHub token and makes no GitHub request.
- [x] Switching a source off removes its items at the next sample.

### Tasks and stats

- [x] The Tasks filter chip `GitHub PRs` shows only PRs; each row links to
      GitHub, core and fork PRs also to MIG.
- [ ] The Home tile shows open PRs, issues, waiting on me and the oldest
      age; Resources draws the counts over the chosen window.

### Tests

- Unit:
  - [x] Sampler parsing over recorded answers, source switches, rate
        budget (python); the source chip and tile (node).
- Integration:
  - [x] The hub serves the sampled file through its API with no network.
- E2E:
  - [ ] A Tasks spec with a fixture file filters by source and opens an
        item's links.
