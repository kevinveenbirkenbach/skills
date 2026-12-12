# 169 - Connect from the Hub

## User Story

As the operator, I want hub menu items that connect the board to OpenProject
and Matrix, so that I never type the setup commands by hand while every
token is still entered only in my terminal.

## Decisions (operator-confirmed 2026-12-01; do not re-litigate)

1. **CLI only**: a menu item adds an operator row with `--cli`
   (requirement 160); the hub greys it as BLOCKED IN CLI and the operator
   runs it with `operator.py run`. Rejected: running it from the GUI, as
   the operator ordered.
2. **One host script**: `client/connect.py` with `openproject --url`,
   `matrix --homeserver` and `hooks`. It refuses inside an agent or its
   sandbox, validates before it writes, and lets `secret-tool` ask for the
   token, so no token reaches the hub, an agent or a shell history.
3. **OpenProject keeps the ticks**: the same URL keeps the ticked projects
   and boards; a new URL starts without ticks.
4. **Strict URL at the hub**: the hub accepts only an https base the
   OpenProject host file accepts, so nothing in the row reaches the shell.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔌 A · Connect"]
        A1["🧾 Menu form posts kind and url"] --> A2["🖥️ Hub adds the CLI row"]
        A2 --> A3["🔑 connect.py writes the file, secret-tool asks"]
        A3 --> A4{"🧪 Unit green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Hub

- [x] The OpenProject menu and the person popup (while Matrix is not set
      up) show a URL field with Connect.
- [x] `POST /api/operator/connect` adds `connect-openproject` or
      `connect-matrix` with `--cli`; a URL with a shell character, http, a
      query or a trailing slash, an unknown kind or an extra key adds
      nothing (400).
- [x] The GitHub token row of the Tree view carries `--cli` as well.

### Host

- [x] `connect.py` exits 2 without a change when CLAUDECODE or
      SANDBOX_RUNTIME is set.
- [x] `matrix` writes `matrix.json` mode 0600 that `matrix.homeserver_of()`
      reads back, then runs the keyring store; a refused homeserver keeps
      the old file and leaves no temporary.
- [x] `openproject` runs `openproject.py pick` and the keyring store.

### Tests

- Unit:
  - [x] `test_hub_connect.py`: the script's refusals, files and steps.
- Integration:
  - [x] `test_hub_connect.py`: the route, its rows and refusals, the page's
        forms; negative control without the URL check fails.
- E2E:
  - n/a: the forms post one fixed request; the route test covers it.
