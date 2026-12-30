# 485 - A Change of the Account Is a Guided List

## User Story

The operator changes the Claude account several times a week, and each time
the same small things have to be remembered: which cloud agents stay behind,
which browser is signed in where, which setting the cloud needs. What is
forgotten stops agents hours later. After this change the hub shows one list
that knows what is open, and does by itself what needs no person.

As the operator, I want to start the change of the account in the hub and
tick off what only I can do, so that nothing is forgotten and all agents go
on.

## Decisions (operator-confirmed 2026-12-27, answer `8623b5d140439010` checked by the coordinator; do not re-litigate)

1. **A guided change in the hub**: a button shows what has to be finished
   before and opens Anthropic's sign-in. The operator signs in; after that
   the board moves and all agents are told by themselves.
2. **One Chromium profile for each account**: each account stays signed in in
   its own profile, so the change is one click, without a mail and without an
   extension.
3. **Not picked: a program that reads the sign-in mail and signs in.** The
   terms of use forbid access by a program of that kind.

## Decisions (operator-confirmed 2026-12-26, decision `4380e747ed472010`, answer `cf4f5258d1efa45d`; do not re-litigate)

1. **After every change a hint card** names three things: the browser is
   signed in at claude.ai/code with GitHub connected; the cloud environment
   has its settings and its setup script; agents that already run stay on
   the old account.
2. **The change is noticed by a hash of the account's id.** The id itself is
   never printed.

## Decisions of the agent (not confirmed)

1. **No program signs in or out.** The list opens Anthropic's own page, and
   the operator signs in there. No program reads the sign-in mail, keeps a
   session or picks the next account. The profiles are ordinary profiles of
   the browser, and the hub reads nothing inside them.
2. **Three parts**: before, the sign-in, after. The part after it starts
   only when the hub sees the new account, never by the tick alone.
3. **Before** the hub shows what the change would hurt: running cloud agents
   and their open handovers (439), rounds that are being started, and
   operator rows that write to a session. It stops nothing by itself.
4. **After** it runs by itself: the use of the new account is read (484), the
   board is built anew, every agent gets one message, and the hint card
   appears.
5. **A list that was left** stays open with its ticks and goes on where it
   stopped, also after the hub starts again.
6. **A change outside the list** still brings the part after it.
7. **A profile is named by the short label of the account**, never by its
   mail address.

## Approach

```mermaid
flowchart TD
    subgraph A["🧭 A · Before"]
        A1["🔁 Operator starts the change"] --> A2["📋 What still runs, what is open"]
        A2 --> A3{"✅ Go on?"}
    end
    A3 -- "🟢 yes" --> B1["🌐 Browser profile, Anthropic's own sign-in"]
    A3 -- "🔴 no" --> A2
    B1 --> B2{"🔎 New account seen?"}
    B2 -- "🔴 not yet" --> B1
    B2 -- "🟢 yes" --> C1
    subgraph C["🤖 C · After, by itself"]
        C1["📊 Read the use"] --> C2["🗂️ Build the board anew"]
        C2 --> C3["📻 One message to every agent"]
        C3 --> C4["💡 Hint card"]
    end
```

## Acceptance Criteria

### Before

- [ ] The list names each running cloud agent, each open handover, each
      round being started and each row that writes to a session, or says
      that there is none.
- [ ] It stops no agent, row or round.

### Sign-in

- [ ] The button opens Anthropic's page in the profile of the chosen
      account; an account without a profile gets one first.
- [ ] Neither the hub nor a script reads a mail, a cookie or a token, or
      signs in or out.
- [ ] Until the hub sees another account, the part after it does not start,
      also when the operator ticks the step.

### After

- [ ] After a change the use is read, the board shows the new account, every
      agent got one message, and one hint card is there.
- [ ] The same holds for a change made outside the list.
- [ ] Two starts of the hub during the change bring neither a second message
      nor a second card.
- [ ] The guided list, its logs and its messages show neither the id nor the
      mail address of an account; the chip and the Accounts table of
      [110](110-account-usage-by-pace.md) keep the address they show.

### Tests

- Unit:
  - [ ] the steps and their order, a list that was left, the hash of the
        account.
- Integration:
  - [ ] a change inside and outside the list, a start of the hub in between.
- E2E:
  - [ ] the list from the start to the hint card, with a stand-in for the
        sign-in page.
