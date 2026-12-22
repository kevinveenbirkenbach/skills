# 341 - Cloud Funnel for Swarms

## User Story

As the operator, I want almost every swarm subagent to run in a cloud session, on any harness, with only work that touches real secrets kept on my host, every routing decision logged and visible in the Harbour and the agent panels, so that my machine stops carrying the swarm's load while I can still audit where each task ran and why.

## Decisions (operator-confirmed 2026-12-13; do not re-litigate)

1. **Default where = cloud**: a swarm subagent runs remote unless the
   security line of decision 3 keeps it local. Extends requirement 340,
   whose scope rule 5 ("light, self-contained work") becomes this rule.
2. **Who starts (F1)**: by default the agent starts its own cloud session
   (`claude --cloud` under `script`, requirement 340 decision 1). The other
   mode, one operator row per swarm round, stays selectable and configurable
   in the hub. Supersedes 340's "operator rows only" for the start; every
   other 340 decision (fork-only push target, no secrets in the session,
   scan before a card, session deleted afterwards, cap in the hub) stays.
3. **Secret line (F2, F2b)**: only real secrets stay local, never code that
   merely handles or contains secret-handling logic. A task stays local when
   (a) a file it needs matches a secret rule (defaults: `inventories/**`,
   vault files, `.env*`, `*.pem`, `*.key`, credential stores, `~/.ssh`,
   KeePass databases), or (b) `leaks.py` (kvb-check-leaks) finds a real
   secret in a file it needs. Rejected: path rules only (a secret outside
   known paths would leave), and agent self-declaration (trust-based).
4. **Rules in the hub**: the secret rules live in a hub tab "Rules ›
   Routing", editable, default "secrets only".
5. **Routing log**: every routing decision appends one line to
   `routing.jsonl`: time, task, harness, class, `where`, the matched rule or
   the scan finding by name only (never a value), session id. An audit view
   in the hub filters, counts and explains each decision, with an "adjust
   rule" action.
6. **Harness-agnostic (F3)**: one adapter per harness in the routing matrix
   (requirement 330): each adapter declares how it starts a cloud session
   and its smoke-test result; a harness without a passing smoke test
   resolves to `local` (340 decision 11).
7. **Harbour (F4)**: a cloud task is a ship that sails from the island to a
   cloud island and back with its result.
8. **Agent panels (F5)**: a remote agent's avatar carries a cloud plate
   (requirement 342 plate, cloud glyph instead of a rank number) plus a link
   to its cloud session.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔐 A · Secret line and log"]
        A1["📜 Secret rules file, default secrets only"] --> A2["🔎 route.py: rules, then leaks scan on needed files"]
        A2 --> A3["🧾 routing.jsonl, names only"]
        A3 --> A4{"🧪 Unit green, negative control fails?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["☁️ B · Cloud start per harness"]
        B1["🧩 Adapter per harness, smoke result"] --> B2["🚀 Agent starts its session, or operator row mode"]
        B2 --> B3{"🧪 Unit green?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> C1
    subgraph C["🖥️ C · Hub"]
        C1["⚙️ Rules › Routing tab and audit view"] --> C2["🪪 Cloud plate plus session link"]
        C2 --> C3{"🧪 E2E in CI green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, own PR, merge into local"]
```

## Acceptance Criteria

### Secret line

- [x] A task whose files include `inventories/x.yml` routes `local` with `rule: "inventories/**"` in its log line (unit).
- [x] A task whose only file is Python code reading `os.environ["TOKEN"]` routes `cloud` (unit).
- [x] A task whose file holds a real token found by `leaks.py` routes `local` with the finding's name and no value in the log (unit; grep of the log for the value finds nothing).
- [x] Editing a rule in Rules › Routing changes the next decision without a restart (integration).

### Routing log and audit

- [x] Every `route.py` decision writes exactly one `routing.jsonl` line with time, task, harness, class, where, rule or scan, session (unit).
- [x] The audit view shows counts per `where` and per rule for a chosen range and links each line to its rule (e2e in CI).

### Start and harnesses

- [ ] With the default mode the agent starts its cloud session itself; with operator-row mode `route.py` adds one row per swarm round instead (unit per mode).
- [x] A harness adapter without a passing smoke result resolves `where: local` (unit).

### Display

- [x] A remote agent's avatar shows the cloud plate and a link to its session (e2e in CI).
- [ ] The Harbour shows a ship to the cloud island per running cloud task (Harbour requirement 346, its e2e).

### Tests

- Unit: route.py rules, scan, modes, adapters, log lines; negative controls per rule kind.
- Integration: Rules › Routing edit reaches route.py.
- E2E: in CI only: audit view, cloud plate and link.
