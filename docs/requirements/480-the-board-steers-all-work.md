# 480 - The Board Steers All Work

## User Story

As the operator, I want one board that fills the page, shows every task of every worker and
steers how much is worked on at once, so that I see all tasks at a glance and neither I nor
an agent has to build a page or count places by hand.

Evidence: on 25 December the head of the column Running held 17 marks with a limit per
session, one below the other. They pushed the cards into the lower half of the page, where a
third of the window stayed empty and two of 309 tasks showed. Remote agents had no card at
all; the coordinator drew a board of its own for them (`kanban.js`, `page-kanban.js`).

## Decisions (operator-confirmed 2026-12-25, decisions 16bcf12da78a88bc, 364b03ba850b0a04, 275c9960e63395aa, 38ee548d7dabd8bf, 8fb36b7d641a4df3 and bd5fd32817ca1cce, and chat; do not re-litigate)

1. **The place for every task**: "The board shall be the place where I survey all tasks
   quickly." It fills the whole page at every window size.
2. **Five kinds of workers**: Operator, Internal (a session on this laptop), Remote (a
   session in the cloud), Subagent (a helper of either, named with the one it works for) and
   External: everybody from outside, people and foreign AI services alike.
3. **Remote work is a column of its own** beside the work on the laptop.
4. **Columns are dynamic**: they come from what the shown sources hold, the statuses of
   OpenProject included. Rejected: a fixed set of five, seven or ten.
5. **Columns, lanes and cards fold**: an empty column folds to a narrow strip by itself, each
   lane folds, and a click opens a card in its place. Rejected: columns of one width; a small
   board that opens to the full page.
6. **Two lanes, Priority above Regular.** Queue, starts of remote agents and board follow the
   same lane.
7. **Limits stand on the column and steer**: each column has a limit of its work in progress
   that is changed right there. The limit of Remote decides how many remote agents work at the
   same time. This replaces the limits per session in the head of the column (329 decision 4).
8. **Operator and chairman steer**: both move tasks between the lanes and change limits; the
   chairman "may always steer everything". This amends 329 decision 1. Rejected: the operator
   alone, who would become the bottleneck; every session for its own tasks.
9. **Subagents both ways**: marks on the card of the one they work for, which open on a click,
   and a switch that turns them into cards of their own. This adds to 262 decision 4.
10. **The hub does five things without a model**: remote agents as cards that move by
    themselves; one waiting list that is approved with one click and fills free places,
    Priority first; an existing session that knows the topic is proposed before a new one; use
    per account with a forecast and a brake; a finished package or a question calls the line
    that owns it.
11. **The brake**: at 85 percent of an account a warning shows and the Regular lane starts
    nothing new, at 90 percent the Priority lane starts nothing new either. The waiting list
    starts at most 30 at once. This replaces the 15 of 464 decision 12.
12. **An old way goes when its replacement is installed**, so no task has two.

## Decisions of the agent (operator-confirmed 2026-12-26, answer `a82d638a9dda6a29`; do not re-litigate)

1. **Where a column comes from**: Waits on you, Laptop, Remote and Done always exist. Every
   other column exists while a shown card has that state. A status of OpenProject that a
   column stands for already (152) lands there; any other one becomes a column with its own
   name, between Open and Done in the order OpenProject gives.
2. **What a limit does to running work**: nothing. Work above a lowered limit ends normally,
   and the next start waits. A column that no program starts, such as Review, turns red above
   its limit and stops nobody.
3. **Who is the chairman**: the session that holds the office at that moment, proven by the
   key its hub calls are signed with, never by a name in a message. A change by the chairman
   needs no passkey; it shows in the history with name, time, old and new value, and the
   operator can take it back with one click.
4. **What the chairman does not get with it**: permissions, approvals, merges, installations,
   the brake of decision 11 and the approval of a waiting list stay with the operator.
5. **A card of a remote agent** moves by its package (464) and its pull request: waits, works,
   is checked, done. Done means merged, or declined with a reason.
6. **The limits per session of 329** go on to count at the start of a subagent. They leave the
   head of the column and stand on the card of the session.
7. **No second store**: lane and column are read from the register, the packages and the pull
   requests. The board keeps only what is folded, per browser.

## Added on 25 December 2026 (operator-confirmed 2026-12-25, answer `44428e1eb4b72e97` checked by EOC; do not re-litigate)

1. **At most 25 remote agents at once.** This replaces the 30 of decision 11.
   **Replaced by [496](496-the-board-knows-every-account.md):** the number grows by the hour up to a highest one, all set in the hub.
2. **Two lanes on this board, no second one** (answer `0f7a09dfebd0d63f`): the queue of the
   laptop and the remote agents show in the same lanes, Priority above Regular.
3. **One click per round**: free places fill from the approved list.
4. **A finished agent gets its next fitting task** from its inbox
   ([464](464-packages-of-cloud-agents.md)).
5. **Before a change of the Claude account** the hub checks that every remote agent saved its
   state, and shows green.
6. **Work that stopped on the old account goes on under the new one** from the saved state,
   after a card.

## Added on 25 December 2026 from a day of use (operator-confirmed 2026-12-26, answer `a82d638a9dda6a29`; do not re-litigate)

1. **A refused start is tried again by itself**, and the card says when.
2. **An agent without a first sign ten minutes after its start** shows as not started.
3. **The card shows the last line of the agent and its age**, and whether it can finish alone
   ([438](438-every-cloud-agent-with-its-sign-of-life.md)).
4. **A button "Change account"** on the board does it. It asks all sessions of the laptop to save,
   tells each remote agent to save, waits for the first saved state of each and copies it to
   the laptop, then turns green: "you can change now". The order matters, for after the
   change no message reaches an agent of the old account.
5. **A card that starts something says what a written answer does**: it starts nothing, and
   the asker sends a new card.
6. **The end of a wait is told at once**, by the program that watches and without a model.

## Approach

```mermaid
flowchart TD
    subgraph S["📚 Sources that exist"]
        S1["🗂️ Register of tasks"]
        S2["📦 Packages of remote agents"]
        S3["🔀 Pull requests and issues"]
        S4["📋 OpenProject"]
    end
    S1 --> B["🧮 One list of cards: worker, lane, column"]
    S2 --> B
    S3 --> B
    S4 --> B
    B --> K["🖥️ Board on the whole page"]
    K -- "✋ operator or chairman moves a card or a limit" --> L["🚦 Lanes and limits"]
    L --> Q["⏳ Queue on the laptop"]
    L --> R["☁️ Waiting list of remote agents"]
    U["📊 Use per account"] -- "🛑 85 and 90 percent" --> R
    R -- "🟢 place free: Priority first" --> S2
```

## Acceptance Criteria

### Board

- [ ] At 1920×1310, 1366×768 and 390×844 the board reaches from the top bar to the bottom bar, and the head of a column is at most two lines high.
- [ ] With 300 tasks in four filled columns at 1920×1310, at least 40 cards show at once.
- [ ] A column without a card is a strip that shows its name and limit; it opens by itself when a card arrives, and a click opens or folds any column.
- [ ] A lane folds to one line with its number of cards, and the choice is there after a reload.
- [ ] A click or Enter opens a card in its place with task, worker, model, last sign of life and links; a second one folds it.
- [ ] A status of OpenProject without a column of its own on the board shows as a column under its name, and disappears with its last card.
- [ ] Everything works with the keyboard alone.

### Workers

- [ ] Each card names one of the five kinds of decision 2.
- [ ] A session with helpers shows their number, and opens to a list with task and model of each.
- [ ] With the switch on, each helper is a card that names the one it works for; the numbers of the columns do not count a helper twice.
- [ ] A remote agent that waits, works, handed in a package, has an open pull request or is merged stands in the column of that state without anybody moving it.

### Lanes and limits

- [ ] A task moved to the other lane is taken in that order by the queue and by the next start of a remote agent.
- [ ] The head of each column shows "n of limit", and a click changes the limit there.
- [ ] With the limit of Remote at the number that works, no further remote agent starts; one place more starts the next waiting one of the Priority lane.
- [ ] A limit below the number that works stops nobody who works.
- [ ] The session that holds the office of chairman changes a lane and a limit; another session is refused, also when it calls itself chairman.
- [ ] The chairman's key is refused for every action that decision 4 of the agent leaves with the operator.
- [ ] The history names who changed what, and one click of the operator takes a change back.

### Without a model

- [ ] One approval of a waiting list starts its tasks one after the other as places get free, and none that was not on the approved list.
- [ ] A task on the waiting list names the finished session it goes to, or the reason for a new one.
- [ ] The board shows the use of each account and when it runs out at the present pace.
- [ ] At 85 and at 90 percent the starts stop as decision 11 says, and work that runs goes on.
- [ ] Without a figure for the use nothing new starts, and the board says why.
- [ ] A finished package and a new question each call their line once.

### Added on 25 December

- [ ] A start that Claude refuses is tried again without a click and starts once.
- [ ] "Change account" turns green only when a saved state of every working remote agent lies
      on the laptop; one that does not answer is named, and the operator can go on without it.
- [ ] After the change each remote agent that worked before still shows its newest line.
- [ ] A stopped task goes on under the new account from its saved state after one click, and
      without that click nothing starts.
- [ ] With as many remote agents at work as the places of an account allow
      ([496](496-the-board-knows-every-account.md), 25 at the start), no further one starts on it.

### Tests

- Unit:
  - [ ] columns from the states of each source, an unknown status, folding of empty columns, order of lanes, limit reached, lowered and raised, brake at 84, 85, 89 and 90 percent.
- Integration:
  - [ ] a signed change by the operator, by the chairman, by a former chairman and by another session.
  - [ ] a waiting list with a full, a freed and a refused place.
- E2E:
  - [ ] the board at three window sizes with 300 tasks: fold, open, move a card, change a limit, by mouse and by keyboard.
