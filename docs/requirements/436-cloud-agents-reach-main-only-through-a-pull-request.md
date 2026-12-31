# 436 - Cloud Agents Reach Main Only Through a Pull Request

## User Story

A cloud agent that writes to GitHub under the name of a person can do whatever
this person can. One mistake of one agent could change the software of every
customer while nobody looks. With this change the agents have a name of their
own, GitHub itself turns them away at the main branch, and the operator still
works as before.

As the operator, I want GitHub to refuse every direct change of a cloud agent
to a main branch, so that nothing reaches it without a pull request and a
merge I allowed.

## Decisions (operator-confirmed 2026-12-23, answer `c227e0a35b020077` checked by the coordinator; do not re-litigate)

1. **One GitHub user of their own for all cloud agents**, with the right to
   write and without the rights of an administrator. The operator keeps
   working as before, releases included.

## Decisions of this document (operator-confirmed 2026-12-23, answer `c00f9b982be2fa6a`; do not re-litigate)

1. **One user, not one per account**: GitHub allows one free machine account
   beside a personal one. All Claude accounts connect to it.
2. **Only where cloud agents work**: the user is invited to the repositories
   of one list, `skills/kvb-org-parallel/cloud-repositories.json`. Everywhere
   else GitHub already refuses it. infinito-nexus/core first stood there
   without lock and invitation, as its own rule already locked its main
   branch. Since the evening of 23 December 2026 it has both like the others;
   its entry names the bots that go on merging there.
3. **One rule per repository**: the default branch and the release branches
   change only through a pull request and cannot be overwritten or deleted.
   Where nobody but the operator merged in the last 90 days, nobody else can
   merge: a user who may write could otherwise merge its own pull request.
   In cosmos, horizon and gui bots merge; there rules of their own already
   demand an approval that the cloud user cannot give.
4. **The exception is one person**: GitHub lets a rule name a single user, so
   it names the operator and nobody else, not the role of administrators and
   no app. Measured on 2026-12-23 over 37 repositories and 30 days: every
   direct push to a default branch came from the operator, and every bot
   merged through a pull request. The rule therefore breaks nobody's work.
   On tags and all other branches the exception is what GitHub calls
   `exempt`. On the default branch and the release branches it is
   `pull_request` (changed the same evening): the operator merges a pull
   request there as before, and a direct push is refused for them too.
5. **No demanded checks of its own** (changed while building): the exception
   holds for the whole rule set, so a check demanded here would bind nobody
   who merges. Where bots merge, the rules of the repository already demand
   its checks, and these stay untouched.
6. **One script, three words**: `plan` shows per repository what exists, who
   pushed directly, and what would change; `apply` sets exactly the shown
   plan as an operator row, reads each rule back and invites the user only
   where it holds; `check` tells the hub each day which repository
   is open again. A second `apply` changes nothing.
7. **The agent checks its own name**: the first draft pull request shows under
   which user it works. Is it the operator, the agent closes the draft, says
   which account is connected wrongly, and stops.
8. **Tags** have a rule of their own, outside of this document.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔐 A · The rule"]
        A1["🔎 plan over the list"] --> A2{"🧪 Unit green, plan read?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🙋 B · The operator, once"]
        B1["👤 Create the GitHub user with the click guide"] --> B2["✉️ Row: invite it and set the rules"]
        B2 --> B3["🔗 Connect it in each Claude account"]
    end
    B3 --> C1["🧑‍🚀 Test agent tries to push to main"]
    C1 --> C2{"⛔ Refused?"}
    C2 -- "🔴 no" --> A1
    C2 -- "🟢 yes" --> CF{"💬 Operator feedback?"}
    CF -- "✏️ changes" --> A1
    CF -- "👍 fits" --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### The rule

- [x] `plan` changes nothing and names per repository: existing rules, who
      pushed directly in the last 90 days, who merged, and the rule to
      be set (`tests/test_cloud_rules.py`).
- [ ] After `apply` GitHub returns for every repository of the list a rule
      whose only exception is the user number of the operator.
- [x] A second `apply` sends no change, and no rule of another name is ever
      changed or removed.
- [x] A repository in which somebody else pushed directly in the last 90 days
      is left out and named, never locked by surprise.
- [x] `check` names every repository of the list whose rule is missing, off or
      wider than planned, and the page of 438 shows it.

### The user

- [ ] The click guide leads to the user in German, one action per step, with
      the address of every page and what the operator sees afterwards.
- [ ] A push of the cloud user to a main branch is refused by GitHub, proven
      by the text of the refusal in the report of the test agent.
- [x] A release still goes out: the version comes in through a pull request
      and the operator pushes the tag (0.4.0 on 27 December 2026: pull request
      #132 brought its entry, and `v0.4.0` stands on the merge commit while the
      rule for tags lets nobody but the operator set one).
- [x] No name a cloud agent may give its branch is one the lock leaves out
      for robots.
- [x] An agent that finds itself under the operator's name closes its draft
      and stops.

### Tests

- Unit:
  - [x] Plan, apply and check against a stand-in for GitHub: no rule, own
        rule, foreign rule, weak rule, merging bot, foreign pusher.
- Integration:
  - n/a: the script speaks with GitHub alone, which the unit tests stand for.
- E2E:
  - [ ] The test agent of 442 is refused on main, and one release of the
        operator goes through afterwards.
