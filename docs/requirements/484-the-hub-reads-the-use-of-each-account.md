# 484 - The Hub Reads the Use of Each Account

## User Story

Today the operator looks up how much of an account's week is used and drags
the bar to that value. When nobody does it, the hub counts on by itself and
drifts: on 27 December a stored value said 32 percent while the account
stood at 76. After this change the hub reads the number itself and says how
old it is and when the week will be used up.

As the operator, I want the hub to read the use of each account by itself
and to tell me when it runs out, so that I plan the next change in time.

## Decisions (operator-confirmed 2026-12-27, answer `8623b5d140439010` checked by the coordinator; do not re-litigate)

1. **The use of the signed-in account is read by itself** and written into
   the resource settings.
2. **By hand only on purpose**: a double click opens the value, and a
   question comes before it is stored. This replaces the drag of 069,
   decision 2, and of 110, decision 1.
3. **A forecast for each account**: when it is used up, which account is
   filled up next, and which one to take now.
4. **An account that is not signed in** shows its last read value with the
   time.

## Decisions of the agent (not confirmed)

1. **The source is `/usage`**, asked by a timer of the hub on the host.
   Claude Code answers with the report that its Agent SDK describes as
   `usage_report`: for each meter its kind, the used percent and the time of
   the reset. The type is marked experimental. Rejected: the status line,
   which runs only in an open terminal session; the stored value in
   `~/.claude.json`, which is hours old most of the time.
2. **No program touches the sign-in.** The timer starts `claude` as the
   operator would and reads its answer. It never opens the credential file
   and stores no token. This replaces "a provider usage API (subscriptions
   have none)" in 028, decision 3.
3. **The call is no agent**: it runs without the session hooks, so it
   appears in no list of agents and claims no place.
4. **Every 15 minutes**, and at once after a change of the account (485).
   After a refusal the hub waits an hour.
5. **Three kinds of value, never mixed** (438, added point 6): read, by
   hand, estimated. Each shows its kind and its age. The next read value
   replaces the one by hand.
6. **After the reset of an account that is not signed in** the page says
   "reset, not read since", because another computer may use the account.
7. **The forecast rests on read values**: the rate of the last 24 hours and
   of the week so far, shown as "full on <day time>" or "lasts until the
   reset". With fewer than two read values since the reset there is none,
   and the page says so. It replaces the count of tokens in 069, decision 5.
8. **Which one to take now**: the account whose week ends first among those
   with something left, since what is left there is lost at the reset. The
   page says why. It is advice; the hub changes no account (485).
9. **A meter for one model** (`weekly_scoped`) gets its own line below the
   account and never changes the account's bar.

## Measured on 27 December 2026

One run on the operator's computer with Claude Code 2.1.357:

- `claude -p /usage --output-format stream-json --verbose --strict-mcp-config
  --no-session-persistence` with all hooks off ends with exit 0, without a
  turn, a token or a cost.
- The numbers stand in `usage_report.rate_limits.limits[]`: `kind`, `percent`
  as a whole number, `resets_at` as an ISO time with its zone. The list held
  `weekly_all` and `weekly_scoped`, no meter for the session.
- The answer also holds when the sign-in expires, and a text with the use of
  single skills and projects. The hub reads the field alone and neither
  stores nor shows the rest.

Not known: how often one may ask.

## Approach

```mermaid
flowchart TD
    subgraph A["⏱️ A · Read"]
        A1["⏰ Timer on the host"] --> A2["💬 claude answers /usage"]
        A2 --> A3{"🧾 Known form?"}
    end
    A3 -- "🟢 yes" --> B1["💾 Value, time, reset"]
    A3 -- "🔴 no" --> B2["🕰️ Last value stays with its age"]
    B1 --> C1["📊 Bar of the account"]
    B2 --> C1
    C2["✏️ Double click, question"] --> C1
    C1 --> D1["🔮 Full on day and time"]
```

## Acceptance Criteria

### Read

- [x] After one run of the timer the signed-in account shows the percent and
      the reset that `/usage` prints.
- [x] An answer in another form, no answer within the time limit or a
      missing sign-in leaves the last value in place, and the page names the
      reason.
- [x] The timer opens no credential file, and neither its log nor the hub's
      state holds a token, the end of the sign-in or the text of the answer.
- [x] A run ends without a turn and without a token used.
- [x] The list of agents is the same before and after a run.
- [ ] The newest reading is written as `rate-limits.json`, as `limits.py`
      reads it, so the usage gate of 348 judges a start by it. (open: the
      answer names no meter of the 5-hour window, and without one the gate
      refuses by decision 2 of 348)

### Show

- [x] Each value says read, by hand or estimated, and its age.
- [x] Every bar begins at the same place, whatever its row says. The cell
      names the percent alone; its tooltip names the tokens (operator, 31
      December 2026).
- [x] A drag changes nothing; a double click opens the value, and only the
      answered question stores it.
- [x] A read value that arrives after one by hand replaces it.
- [x] An account that is not signed in shows its last read value, and after
      its reset "reset, not read since".
- [x] A meter for one model stands on its own line.

### Forecast

- [x] With two read values since the reset the page names the day and time
      the week is used up, or that it lasts until the reset.
- [x] With fewer it says that there is none yet.
- [x] The page names the account that is filled up next, with day and time.
- [x] It names one account to take now with the reason, or says that every
      account is used up and when the first one is filled again. When every
      account has a reset that was not read since, it says that the use is
      unknown and names none.
- [x] Requirements 028, 069 and 110 name this one at the replaced decisions.

### Tests

- Unit:
  - [x] the known forms of the report, an unknown one, the order of the
        three kinds, the forecast over a reset, the account to take now.
- Integration:
  - [x] a `claude` that answers, one that fails and one that never ends.
- E2E:
  - [x] double click, question, value by hand, then the next read value.
