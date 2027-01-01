# 390 - Guided Account Setup Cards

## User Story

As the operator, I want every account the hub is not connected to
(Matrix, OpenProject, GitHub, Gravatar) to show up as a Match card whose
D adds one interactive terminal row that walks me through the whole
registration in plain words and tests it at the end, so that I never have
to think about how an account is set up or keep track of when a login runs
out.

## Decisions (operator-confirmed 2026-12-16; do not re-litigate)

1. **Connect, and guide the sign-up** (pick 7c13824f): the row connects an
   existing account; when there is none, it opens the sign-up page, says
   exactly what to click and type, waits, then connects. The default
   server of every service is its infinito.nexus instance; the server is
   configurable per service in the hub's Settings and on the row's command
   line. Keys go into this computer's Secret Service through `secret-tool`,
   never into the hub, an agent or a shell history. Rejected: connect
   existing accounts only (stops the operator at the first missing
   account); create accounts automatically (needs admin keys on this
   computer).
2. **GitHub by browser login code** (pick 493e0977): the row runs the
   device flow into the agents' own gh config dir (`~/.config/gh-agents`,
   the fixed dir of requirement 378): it shows the code, opens
   `github.com/login/device`, and waits for Authorize. Rejected: a pasted
   fine-grained token (copy-paste step).
3. **One card per unconnected service, plus a login countdown** (pick
   4aef7ef5): every service that is not connected has one Match card; A
   hides it hub-wide for 7 days (requirement 388), D adds the row. A
   service whose login expires shows how long it is still valid, as a live
   countdown in its account-menu row and on its card. An expired login is
   not connected, so its card comes back by itself. Rejected: a card only
   when an agent needs the account.
4. **Test it, the card leaves by itself** (pick 02390b94): the row ends with
   one real call to the service and prints either `Done: connected as
   <account>` in green or a plain-language fix-it hint with a retry; the
   card leaves the deck once `/api/connections` reports the service
   connected. Rejected: a printed summary only.
5. **Interactive by design**: unlike every other operator row, this row
   kind reads from the operator's terminal. It refuses to run inside an
   agent or a sandbox (`CLAUDECODE`, `SANDBOX_RUNTIME`), as
   `orchestrator/client/connect.py` already does.
6. **Fix the stuck states**: no account row stays at `Checking …` once
   `/api/connections` answered or failed; a failure shows `Unknown` with
   its reason.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧙 A · Guided setup row"]
        A1["🧩 connect.py wizard: matrix, openproject, github, gravatar, default servers, sign-up guidance, final test"] --> A2{"🧪 Unit green, negative control red on base?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🃏 B · Cards and countdown"]
        B1["🃏 one card per unconnected service, D adds the row, A hides 7 days"] --> B2["⏳ countdown in account row and card"]
        B2 --> B3{"🧪 Integration + E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots and one real run?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit card, install from local"]
```

## Acceptance Criteria

### Guided row

- [ ] `connect.py github` runs the gh device flow with
      `GH_CONFIG_DIR=~/.config/gh-agents`, prints the code and the URL, and
      exits 0 only after `gh api user` answers in that dir (unit, gh
      stubbed).
- [ ] `connect.py gravatar` asks for the e-mail, stores it, and checks the
      picture URL answers (unit, HTTP stubbed).
- [ ] `connect.py matrix` and `connect.py openproject` without `--homeserver`
      or `--url` use the infinito.nexus default from the settings file; a
      value set in Settings or on the command line wins (unit).
- [ ] When the operator answers "no account" the row opens the service's
      sign-up page and prints numbered steps before it continues (unit).
- [ ] Every row ends with one real call and prints `Done: connected as
      <account>` or a fix-it hint plus a retry prompt; a refused token is
      never stored (unit).
- [x] Inside `CLAUDECODE` or `SANDBOX_RUNTIME` the row exits 2 and touches
      nothing (unit) (`tests/test_hub_connect.py`
      `test_inside_an_agent_or_its_sandbox_it_refuses_before_touching_anything` and
      `test_no_row_writes_or_runs_anything_inside_an_agent_or_its_sandbox`).
- [ ] No token appears on stdout, in argv or in the hub (unit: argv and
      output scanned for the stub token).

### Cards and countdown

- [ ] `/api/match` serves one setup card per service that
      `/api/connections` reports not connected, and none for a connected
      one (integration).
- [ ] D on a setup card adds exactly one operator row with the service's
      `connect.py` command; a second D adds none (integration).
- [ ] A on a setup card hides it hub-wide for 7 days (integration).
- [ ] The card leaves the deck within one poll after the service reports
      connected (E2E).
- [ ] An account row with an expiry shows a live countdown that ticks down
      without a reload, and the card of that service shows the same value
      (E2E).
- [ ] No account row shows `Checking …` after `/api/connections` answered
      or failed (E2E, endpoint stubbed to fail).

### Tests

- Unit: each service's wizard path, default and configured servers,
  sign-up branch, final test, refusal in agents, no token leak; a negative
  control proving the tests fail on the base code.
- Integration: setup cards from `/api/connections`, D adds one row, A
  hides for 7 days.
- E2E: one Chromium spec for the cards, the countdown and the stuck state,
  with screenshots for the operator's feedback checkpoint.
