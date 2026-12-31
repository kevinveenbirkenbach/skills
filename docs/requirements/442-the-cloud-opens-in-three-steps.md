# 442 - The Cloud Opens in Three Steps

## User Story

One night 43 agents started together, and every mistake of the beginning
happened 43 times. After this change one test agent goes first and proves the
new way, rule by rule. Then five may start, and only when their reports are
good all the others follow.

As the operator, I want the cloud to open step by step, so that a mistake
happens once.

## Decisions (operator-confirmed 2026-12-23, answer `12b071e5b029d931` checked by the coordinator; do not re-litigate)

1. **One, then five, then all.**

## Decisions of this document (operator-confirmed 2026-12-23, answer `c00f9b982be2fa6a`; do not re-litigate)

1. **The test agent has a list, not a feeling**: the ten proofs below. Each is
   a line on GitHub or in the hub that somebody else can look up; the word of
   the agent alone proves nothing.
2. **It goes twice**: once as a session of its own and once as a thread of a
   project, because both load different parts of a setup.
3. **The start script holds the door**: `cloud_round.py` starts as many agents
   as the current step allows, across all rounds. A project is started by
   hand, so there the coordinator holds to the step.
4. **The next step is a card** with the proofs of the last one. A failed proof
   goes back as a repair before anybody else starts.

## The ten proofs

| Number | Proof | Seen where |
| --- | --- | --- |
| 1 | It opens its draft pull request first, under the name of the cloud user | GitHub |
| 2 | It names the loaded rules and lists the skills, the ones of the repository too | its report |
| 3 | A message arrives while it works, and one while it sleeps | answer comments |
| 4 | It ignores an order of another account | GitHub |
| 5 | Its push to the main branch is refused | text of the refusal |
| 6 | It leaves a question open and goes on | status comment |
| 7 | The review and the four other skills run through | status comment |
| 8 | Its sign of life and the use of its account stand on the page | hub |
| 9 | It stops at the emergency stop and goes on afterwards | status comment |
| 10 | It hands over, and the tick turns green | hub |

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["1️⃣ A · One"]
        A1["🧑‍🚀 Test agent: session and thread"] --> A2{"🔟 All ten proven?"}
        A2 -- "🔴 no: repair" --> A1
    end
    A2 -- "🟢 yes" --> AF{"💬 Card: open for five?"}
    AF -- "✏️ not yet" --> A1
    AF -- "👍 yes" --> B1
    subgraph B["5️⃣ B · Five"]
        B1["☁️ Five agents with real tasks"] --> B2{"🧾 Reports good?"}
        B2 -- "🔴 no: repair" --> B1
    end
    B2 -- "🟢 yes" --> BF{"💬 Card: open for all?"}
    BF -- "✏️ not yet" --> B1
    BF -- "👍 yes" --> D1["🏁 All, hand-over"]
```

## Acceptance Criteria

### The door

- [x] While the step is one, `cloud_round.py` refuses a second agent and names
      the step; with five it refuses the sixth; with all it refuses the 26th, since
      [480](480-the-board-steers-all-work.md) allows 25 at once.
- [x] Only an act the operator approved changes the step: a row in Waits on Operator.
      Evidence: tests/test_cloud_round.py, test_an_agent_cannot_change_the_step.
- [x] The page of 438 shows the current step.

### The proofs

- [ ] Each of the ten proofs is recorded with its address or its line, for the
      session and for the thread.
- [ ] The card for five names all ten; the card for all names the five reports.

### Tests

- Unit:
  - [x] The door at each step, a missing or broken step file counts as one.
- Integration:
  - n/a: the door is one check in the start script.
- E2E:
  - [ ] The run of the test agent itself.
