# 491 - Every Standstill Is Told

## User Story

An agent asks something in its own window, nobody looks there, and two hours later somebody
wonders why nothing moves. A step fails, its agent gets the message and does nothing, and that
goes unseen as well. After this change small programs look for exactly these moments and tell the
one who can end them, and a list shows when each of these programs last looked.

As the operator, I want to hear of a standstill within minutes and only once, so that I do not
have to walk through windows.

As a line, I want to be called for my own refused row, failure or order and for nothing else, so
that I lose no work and no turn.

As an agent that waits, I want somebody to know that I wait and for what, so that my question gets
an answer.

## What Exists and What Is Missing

| What is watched | Where | State |
| --- | --- | --- |
| A question only the window can answer | the permission hook sends a card that grants nothing (`told()` in `permission_hook.py`) | there, if the hook runs |
| A cloud agent that is silent or asks | [438](438-every-cloud-agent-with-its-sign-of-life.md), [449](449-a-cloud-agent-asks-and-the-hub-answers.md) | partly there |
| A job in the queue that hangs | `standstill.py` of `kvb-org-queue` | there |
| A session no call can wake, or without its hooks | `listenbeat.py`, `wakegap.py`, `hookhealth.py` of the hub | there, in the dock |
| A row that failed or was refused | [183](183-failed-rows-drop-filter-and-agent-duty.md), [278](278-row-results-wake-their-agent.md) | there: the agent is called, and reminded at the end of each turn |
| A new failure on GitHub | [466](466-a-repository-is-watched-and-the-right-line-is-told.md), [481](481-the-observer-tells-every-owner.md) | there; 481 open |
| A new order for an agent | inbox of [464](464-packages-of-cloud-agents.md), radio, [459](459-mail-costs-an-agent-no-turn.md) | open |
| A window that hangs without a hook, an agent that ends no turn or ignores its news, a watcher that died | nowhere | **this document** |

## Decisions (from the task, 2026-12-27)

The tool is one of seven picked with the signed answer `dd9a303fda38db6f`, as the task says.

1. **Four things are watched**: "a session that hangs in a window, a row that was refused, a new
   failure, a new order."

## Decisions of the agent (not confirmed)

1. **No second watcher for what has one.** Failures stay with 481, orders with 464 and 459, row
   results with 278. This document adds the last line of the table and one list over all of them.
   Rejected: one large watcher, since its fault would silence everything at once.
2. **No model looks.** A program finds and tells, as in 481.
3. **A session stands still** when it says that it works or waits, but for ten minutes no step
   ended, its record did not grow, and it names nothing it waits for: a job of its own in the
   queue, or an open card or row. A long test is work, and who waits for the operator is not stuck.
   A card it does not name as the reason, or one whose approval lapsed, does not count.
4. **Each runtime says how it is measured** in an adapter of its own. A runtime without one shows
   "not measured", never "works" and never "hangs".
5. **News without an effect counts as a standstill too**: a failed row its agent neither added
   again nor dismissed within 30 minutes; an order nobody has fetched within 30 minutes.
6. **Who is told**: first the agent, if a call can reach it; else its line, else the chairman of
   480. When nothing has changed 30 minutes later, the dock of the hub shows it to the operator.
   One event is told once per step. Open question: after which time does the operator hear of it?
7. **The message holds kind, name and time**, and for a window the name of the program. A command
   may begin with `KEY=value`, so what stands before the program is left out. Never what the window
   shows, what a command printed or what a person wrote.
8. **A watcher only tells.** Here that means a program on a timer: the new one, 466 and 481. It
   runs without a key that signs and may start two things only: the look, and a call or post. So
   it can answer no window, end no session, add no row and give no permission. `standstill.py`,
   which ends a hung job after an hour, belongs to the queue and is none of them.
9. **A watcher shows its last look.** A page lists each one with its interval, last look and last
   news. The page works out the age from the file, so no watcher has to watch the watchers. One
   that missed three looks is red.

## Alone and With a Click

| Alone | Only with a signed click | Never |
| --- | --- | --- |
| look, compare, call an agent or a line, show a line in the dock, show its own age | whatever ends the standstill and needs a click today: an answer to a card, a row, a stop | answer for somebody, end a session, run a failed row again, pass on the text of a window |

## Approach

```mermaid
flowchart TD
    subgraph W["👀 A · Programs that look"]
        W1["🪟 Session in a window"]
        W2["🚫 Row that failed or was refused"]
        W3["🔴 Failure on GitHub, 481"]
        W4["📬 Order, 464 and 459"]
    end
    W1 --> N{"🆕 New, and not told yet?"}
    W2 --> N
    W3 --> N
    W4 --> N
    N -- "no" --> Z["😴 Silent, writes its last look"]
    N -- "yes" --> T1
    subgraph T["📣 B · Who is told"]
        T1{"📞 Can the agent be reached?"}
        T1 -- "yes" --> T2["🤖 Its agent"]
        T1 -- "no" --> T3["🧭 Its line, else the chairman"]
        T2 --> T4{"⏱️ Changed after 30 minutes?"}
        T3 --> T4
        T4 -- "no" --> T5["🧑 One line in the dock"]
    end
    T4 -- "yes" --> Z
    Z --> P["📋 Page: every watcher and its age"]
```

## Acceptance Criteria

### A Session in a Window

- [ ] A session with an open question in its window and no hook is told within twelve minutes.
- [ ] A session whose test runs or waits in the queue for two hours is not told, nor one that waits
      for its open card or row; one that hangs beside another open card of its own is told.
- [ ] A session of a runtime without an adapter shows "not measured".
- [ ] The message holds no word of a planted text in the window but the name of the program, also
      for a command that begins with `KEY=value`.

### Rows and Orders

- [ ] A failed row nobody touched for 30 minutes is told once more; one that was added again or
      dismissed is not.
- [ ] An order nobody fetched for 30 minutes is told once, with its number and never its text.

### Telling

- [ ] The same event seen in five looks causes one message per step, also after a restart.
- [ ] An event without an agent and without a line reaches the chairman.
- [ ] No watcher can reach a call that answers, signs, approves, ends or runs something: each such
      call from a watcher is refused.

### The Watchers Themselves

- [ ] A watcher that is stopped turns red on the page after three of its intervals, without another
      program at work.
- [ ] The page shows the new watcher and that of 481, or that of 466 as long as 481 is not installed.
- [ ] Every point on the page is reached with the keyboard alone, and red is also a word.

### Tests

- Unit: the measure of a standstill with one counter-check per sign; the steps of telling; the
  words of a message with a planted secret.
- Integration: three made-up sessions over an hour of made-up time: one hangs, one works, one waits
  in the queue; a watcher that dies.
- E2E: the page at 390 and 1280 pixels, light and dark.
