# 496 - The Board Knows Every Account

## User Story

Remote agents run on several Claude accounts at once, for the ones already
started stay on their old account when the laptop changes to another. The
board of [480](480-the-board-steers-all-work.md) does not say which account
an agent runs on, and it counts all of them together, so free places look
taken. The coordinator keeps a page of its own with scripts and draws it
again after every change.

As the operator, I want the board of the hub to show on which account each
remote agent runs, to count the places of each account and to draw itself
again, so that I see at any time how much can still be started, and no
session has to keep a page.

## Decisions (operator-confirmed 2026-12-27, decision `779c2bd611a99325`, answer `ff7e54062a240911`; do not re-litigate)

1. **Three values set the places**: a start value of 25, one more for each
   hour, and a highest number. This replaces the fixed 25 of 480, "Added on
   25 December 2026", point 1.
2. **All three are set in the hub.**

## Orders of the operator through the coordinator (chat 2026-12-27, not signed)

1. **The places count per account**, not over all accounts together.
2. **Each card shows its account**, by name and by colour.
3. **The board draws itself again** each time agents start.
4. **Everything is done by programs.** Until this board shows all of it, the
   local page of the coordinator stays in use.

## Decisions of the agent (not confirmed)

1. **The highest number is 29 at first**, because Claude refused starts while
   30 agents of one account were at work. A higher value can be set; the page
   then says that starts may be refused.
2. **The hours count from the first start on an account** after its week
   began anew. When the week begins anew, the number falls back to the start
   value; agents that run go on.
3. **The brake stays above it**: 85 and 90 percent of an account (480,
   decision 11) stop new starts also when places are free.
4. **The account is written down at the start** of an agent and never guessed
   later. For an agent from before this change it is derived once from the
   time of its start and the times of the account changes; the card says
   "derived", and it takes a place there. Only where that gives nothing does
   the card say "account unknown", and the bar counts these agents apart.
5. **A colour belongs to an account for good** and never stands alone; the
   name is beside it. An account nobody named shows as "new account" until
   the operator names it.
6. **Drawn from the state**, after every start, end, answer, change of a
   package and change of the account, with a timer as the fallback. No
   session, no model and no click takes part.
7. **Use and forecast are only shown here**: they come from
   [484](484-the-hub-reads-the-use-of-each-account.md) and 494.

## Approach

```mermaid
flowchart TD
    subgraph A["🗂️ A · State"]
        A1["🚀 Start writes agent and account"] --> A3["🧮 Places of each account"]
        A2["🎚️ Start value, step, highest number"] --> A3
    end
    A3 --> B1
    subgraph B["🖥️ B · Board"]
        B1["🔔 Every change draws again, timer as fallback"] --> B2["📊 Bar with one field for each account"]
        B2 --> B3["🃏 Cards with name and colour of the account"]
        B3 --> B4{"🧪 Tests green?"}
        B4 -- "🔴 no: fix" --> B1
    end
    B4 -- "🟢 yes" --> C1{"💬 Shows all the local page shows?"}
    C1 -- "✏️ no" --> B2
    C1 -- "👍 yes" --> C2["🏁 The local page is switched off"]
```

## Acceptance Criteria

### Places

- [ ] With ten agents on account A and a change to account B, B shows 0 places
      taken and may start its full number, and A still shows ten.
- [ ] With 25, one per hour and 29, an account may hold 25 agents at first, 27
      after two hours and 29 after four hours and after every later one.
- [ ] An agent started before this change takes a place on the account the
      laptop was signed in to at that time, and its card says "derived".
- [ ] A change of one of the three values holds for the next start, without a
      restart of the hub; running agents go on.
- [ ] A start above the number waits and says until when.
- [ ] At 90 percent of an account nothing starts there, although places are
      free.

### Bar and cards

- [ ] The bar has one field for each account: name, whether the laptop is
      signed in there, places taken and in all, next refill, measured use with
      its time, forecast. A click filters the board.
- [ ] An agent started on A keeps the name and the colour of A after two
      changes of the account.
- [ ] A card shows its version, the last sign of life, what it waits for in
      words and whether that is a click of the operator; after 90 silent
      minutes it carries the word "silent" and a colour.
- [ ] A card has a field for a message to its agent, which says beforehand on
      which account the laptop has to be.
- [ ] Every state can be read without colour.

### Lanes and rounds

- [ ] The Priority lane (480) names the goal and how many jobs are green, red
      and running; a program reads these numbers from GitHub.
- [ ] Waiting tasks stand in the order in which they will start.
- [ ] Each lane and each area shows how many tasks are done, handed in and
      open; declined ones are counted and not shown.
- [ ] A round is made on the board from waiting cards; its one card shows
      cost and probable end before the click.
- [ ] The state of a package is set by a command and by a button on its card,
      and the card shows who set it.
- [ ] The board names the hour at which the laptop has to change the account
      and warns before it; a program tells the agents of the laptop.

### Drawing

- [ ] A start, a new package and a change of the account each draw the board
      again without a session.
- [ ] The same state drawn twice gives the same page, apart from the time.
- [ ] The page names the time of its state and warns when it is older than
      ten minutes; an open page renews itself and keeps filter, search and
      place.
- [ ] The board, its logs and its messages hold no mail address, no id of an
      account and no token; the chip and the Accounts table of
      [110](110-account-usage-by-pace.md) keep the address they show.

### Tests

- Unit:
  - [ ] the number of places for an hour, with each of the three values
        changed, and after the week began anew.
  - [ ] the account of an agent after changes, and an agent without one.
- Integration:
  - [ ] start, package and change of the account each lead to a new drawing;
        without them the timer does.
- E2E:
  - [ ] bar, filter by account, the three values in the settings, and a card
        with a message field.
