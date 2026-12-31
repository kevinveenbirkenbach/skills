# 459 - Mail Costs an Agent No Turn

## User Story

An agent reads a mail, and at the end of its turn the same mail comes back.
Agents also pass a fixed line to each other so that the other one wakes up, and
each of these lines costs a whole turn of a large model.

As the operator, I want programs to carry the mail and agents to read it once,
so that turns are spent on work.

## Decisions (order of the operator through EOC, 2026-12-23; do not re-litigate)

1. **What stops the agents is prevented by mechanisms**, not by rules in a text.
2. **What another agent writes stays data**
   ([289](289-radio-peer-text-untrusted.md)).

## Decisions of the agent (not confirmed)

1. **`radio.py show --full` marks as read what it showed whole.** A line it cut
   stays unread. The mark belongs to the session that read it. Without
   `--full`, and with `--all`, nothing is marked, as a pipe may cut the output.
2. **A program delivers the wake line**: the hub's host runner wakes the named
   session by the way the runtime offers. Only when that fails, an agent is
   asked, once. While a turn it started still runs, it starts no second one.
3. **Mail of a running order arrives during the turn**: an agent sets
   `--order <message id>` on a mail that belongs to an order the operator
   signed. The hook hands it over at the next tool call. The id is checked, so
   nobody makes his mail urgent by a word.
4. **Everything else waits for the end of the turn**, as today, joined to one
   text.
5. **The hub shows what mail costs**: turns that only read or passed mail, per
   day.

## Approach

```mermaid
flowchart TD
    A1["✉️ Mail"] --> A2{"🔑 Belongs to a signed order?"}
    A2 -- "yes" --> A3["⚡ At the next tool call"]
    A2 -- "no" --> A4["📬 At the end of the turn, joined"]
    A3 --> B1["✅ Read once"]
    A4 --> B1
    C1["😴 Agent sleeps"] --> C2["🤖 Program wakes it"]
    C2 -- "fails" --> C3["🙋 One agent is asked, once"]
```

## Acceptance Criteria

- [x] A mail shown by `show --full` does not come back at the end of the turn; a
      cut one does.
      (`tests/test_radio_read_once.py`)
- [x] A read mark of one session hides nothing from another.
      (`tests/test_radio_read_once.py`, `tests/test_hub_receipts_readers.py`)
- [x] A call wakes a sleeping session without a turn of another agent, by the
      command the council's `config.json` names for its runtime.
      (`tests/test_radio_read_once.py`, `tests/test_radio_wake_runner.py`)
- [ ] The operator names that command on his computer for each runtime he uses,
      and a call wakes a real session there.
- [x] A mail with the id of a signed order arrives during the turn; one with an
      invented id at its end.
      (`tests/test_radio_read_once.py`, `tests/test_hub_operator_message_once.py`,
      `tests/test_mcp_proxy.py`)
- [x] The hub shows the number of turns that only handled mail.
      (`tests/test_radio_read_once.py`, `tests/test_usage_route.py`,
      `tests/test_hub_usage_charts.py`)

### Tests

- Unit: read marks, cut lines, the check of the id with an invented one as
  negative control.
- Integration: two sessions in a temporary council folder.
- E2E: n/a: no page changes besides one number.
