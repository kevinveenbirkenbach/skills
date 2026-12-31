# 489 - A Cloud Round Is One Piece

## User Story

A round of cloud agents is ten or twenty tasks that belong together, but nothing treats them so.
Two tasks change the same file and nobody sees it before both are done, and at the end somebody
counts by hand whether every task came back. After this change a round is written, checked,
started and closed as one piece.

As the operator, I want one card for a round with a tick per task, so that one click starts what
I want and nothing else.

As a line that orders a round, I want my tasks compared with each other before the start and a
list of what is still out at the end, so that no work is done twice or lost.

As a cloud agent, I want a task that names what the others of my round do, so that I keep my
hands off their files.

## What Exists and What Is Missing

Most of this tool stands elsewhere and stays there. This document holds only the round.

| Part | Where | State |
| --- | --- | --- |
| Text of one task and its order | `brief.py`, `package_norm.py order`, [464](464-packages-of-cloud-agents.md), [468](468-a-cloud-agent-checks-before-it-hands-in.md) | there |
| Start after one click | `cloud_round.py`, [426](426-cloud-starts-that-explain-themselves.md); waiting list, `cloudpart_waiting.py`, [480](480-the-board-steers-all-work.md) | there |
| Questions and answers | [437](437-a-cloud-agent-never-waits-for-an-answer.md), `cloud_message` of the hub, [449](449-a-cloud-agent-asks-and-the-hub-answers.md), inbox of 464 | there as public comments; the inbox is open |
| Shape and check of one package | `package_norm.py check`, 464 | there |
| Collecting the packages without a model | `cloudpart_packages.py`, [439](439-a-handover-before-the-account-is-full.md); store and calls of 464, `cloudpart_store.py` and `cloudpart_calls.py` | there |
| Sign of life | `cloudstat.py`, [438](438-every-cloud-agent-with-its-sign-of-life.md) | there, with the call to the coordinator after 60 minutes |
| Files of parallel lanes compared | `route.py` through `cloud_brief.py` | there, within one session |
| Tasks compared, one card with ticks, an end of the round | nowhere | **this document** |

## Decisions (from the task, 2026-12-27)

The tool is one of seven picked with the signed answer `dd9a303fda38db6f`, as the task says.

1. **The way**: "write tasks, start them after one click, answer questions, check and collect
   the packages".
2. **"Nothing about accounts belongs into it."**

## Decisions of the agent (not confirmed)

1. **A thin document.** Rejected: writing packages, answers and signs of life a second time.
   Open question: is a document of its own wanted, or do its criteria move to 464?
2. **The tasks of a round are compared before the card**: the same branch (already refused),
   the same file, the same number of a requirement, the same issue. Each task names the files it
   will touch, and the rule of `route.py` compares them; what is named twice stops the round, with
   both names. A list that every task adds an entry to, such as the index of the requirements, is
   named once for the round, and the agent on the laptop that ordered it adds the entries.
3. **One card with a tick per task** ([414](414-multi-select-decision-cards.md)): goal,
   repository, branch, model, minutes. The signature covers the checksum of every task text.
4. **Accounts leave the round file.** Today it must name a label such as `account-1` for the
   log. The start writes that label by itself. Which account, how full it is and how to change
   it stay with 438, 439 and 480.
5. **Answers go into the inbox of 464**, which only the agent reads: signed, at most three
   without a click, no right widened. An answer as a comment on a pull request is a public
   write and needs a click. That changes `cloud_message`
   ([435](435-talk-with-a-cloud-agent-on-its-pull-request.md), decision 6 of its document) and the
   hub's own request to hand over (439, decision 1), which goes into the inbox too. Open question:
   may an agent write on GitHub without a click at all?
6. **A round has an end.** Each task ends as `ready`, `proposal`, `abandoned`, `not started` or
   `lost`. Lost means silent beyond the second step of 438 without a finished package; its
   newest saved state is named. The round closes when every task has one of these.
7. **No new program.** `cloud_round.py` compares and starts, `cloudstat.py ROUND --closed` says
   what is still out.
8. **A package is read, never run**, until the line has checked it, as the third wall of 464
   says.

## Alone and With a Click

| Alone | Only with a signed click | Never |
| --- | --- | --- |
| write and compare tasks, send the card, up to three answers into the inbox, fetch, check and file packages, close the round | each start, a fourth answer, an answer in public, all that goes from a package to GitHub | choose or change an account, widen a right by an answer, run a file of a package unread |

## Approach

```mermaid
flowchart TD
    subgraph A["📝 A · Write"]
        A1["🧾 One file per task"] --> A2{"🔎 Two tasks, one file, number or issue?"}
        A2 -- "yes: names both" --> A1
        A2 -- "no" --> A3["🃏 One card, a tick per task"]
    end
    A3 --> B1["🔑 One click"]
    subgraph B["☁️ B · While it runs"]
        B1 --> B2["🚀 Only ticked tasks start"]
        B2 --> B3{"❓ A question?"}
        B3 -- "small" --> B4["✉️ Line answers into the inbox"]
        B3 -- "for the operator alone" --> B5["🃏 Card"]
        B4 --> B2
        B5 --> B2
    end
    B2 --> C1
    subgraph C["📦 C · Collect"]
        C1["🔐 Package checked, not run"] --> C2{"🧪 Fits norm and order?"}
        C2 -- "no" --> C3["↩️ Back to its agent"]
        C2 -- "yes" --> C4["🧑‍⚖️ To its line"]
        C4 --> C5{"🏁 Every task has an end?"}
        C5 -- "no" --> C6["📋 Names who is still out"]
        C5 -- "yes" --> C7["🗄️ Round closed"]
    end
```

## Acceptance Criteria

### Before the Start

- [ ] Two tasks that name the same file, requirement number or issue are refused before the card,
      with both topics.
- [ ] A task without the list of its files is refused; `none` needs its reason.
- [ ] Two tasks that both add an entry to a list named for the round are not refused.
- [ ] A task without a tick starts no session, and a text changed after the signature starts none.
- [ ] A round file without an account starts, and one that names an account is refused.

### While It Runs

- [ ] An answer reaches the inbox of its agent and leaves no comment on GitHub.
- [ ] An answer meant for a public comment writes nothing without a signature.

### The End

- [ ] `cloudstat.py ROUND --closed` ends with 0 only when every ticked task has one of the five
      ends, and names each other one on a line.
- [ ] A ticked task whose start failed counts as `not started` and is named.
- [ ] A silent task without a package counts as `lost`, and the line names its newest saved state.
- [ ] A broken package is no end, and one for a topic outside the round is not collected.
- [ ] A package whose test file would write a mark when run leaves no mark after the check.

### Tests

- Unit: the comparison of tasks with a counter-check per kind; the five ends; the round file.
- Integration: a round of three against a stand-in for the store: one ready, one broken, one lost.
- E2E: the card with twelve tasks at 390 and 1280 pixels, by keyboard alone.
