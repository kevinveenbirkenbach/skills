# 276 - Leaked Credentials Tab

## User Story

As the operator, I want one hub tab that lists every leaked or flagged
credential with its owner, where and when it leaked and whether a verified
rotation closed it, and that warns while any leak is open, so that no leak
stays unrotated because it lived in one agent's memory.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: operator order 2026-12-07 through Main 2.0 (09:20), seeded by
   `~/.local/state/agents-shared/credential-rotation-register-20261207.md`
   with 17 leaked or flagged credentials, several never rotated.
2. **Own left tab**: "Leaked credentials", separate from security issues and
   code scanning, with a key icon. Columns: name, class (general or
   project), owner agent, where it leaked, when, rotated, rotation script.
3. **Store in the hub**: the hub keeps the leaks in its state directory.
   Agents write through MCP tools `credential_leak_report` and
   `credential_rotated` and through one CLI, `leaks.py report|rotated|list`,
   in a new skill `kvb-check-leaks`. The seed register is imported once.
   Rejected: CLI only, the markdown register as the source.
4. **Never a value**: no field takes a value. The hub refuses a report
   whose text matches a secret shape (token prefixes such as `gho_`,
   `ghp_`, `sk-`, private key headers, long high-entropy words) and says
   which field it refused, never echoing it.
5. **Rotated means proven**: a leak counts as rotated only when its rotation
   script ran as a hub job with exit 0 and the script's verify step passed
   (new credential accepted, old one refused); the row links that job.
   `credential_rotated` without such a job id is refused. Rejected: the
   operator's confirm card, the agent's word.
6. **Not needed**: a leak can be closed as "not needed" (never stored, public
   example value) only through an operator decision card; the row shows
   that card.
7. **Alert**: while any leak is open, the tab's key icon pulses red with a
   count badge, calm (about 2.5 s, opacity only, the pulse 274 reuses); reduced motion
   keeps it red and still. All closed: neutral icon, no badge.
8. **Order**: hub line, right after 277 and before 272 (security before UI
   polish); it builds the calm pulse that 274 reuses. Rejected: after 275.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from Main's order and brainstorm"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗄️ A · Store and tools"]
        A1["🗄️ Leak store in the hub state"] --> A2["🔌 MCP tools + leaks.py, secret-shape refusal"]
        A2 --> A3["📥 One-time import of the seed register"]
        A3 --> A4{"🧪 Unit + integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🔑 B · Tab"]
        B1["📋 Left tab with the table"] --> B2["💓 Red pulse + count while open"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter to all agents"]
```

## Acceptance Criteria

### Store and tools

- [x] `leaks.py report --name X --class general --owner PKGMGR --where W
      --when 2026-12-07T08:35` adds one open row; a second report of the
      same name and where adds no duplicate.
- [x] A report whose `--where` holds `gho_` followed by 20 or more word
      characters exits non-zero, names the field and prints no part of it.
- [x] `credential_rotated` with a job id whose job ended with exit 0 and a
      passed check closes the row; with a failed job, a missing job or no
      job id it is refused.
- [ ] The seed import yields 17 rows from Table A of the seed register,
      each with its class, owner, where and when; rows the register marks
      YES stay open until a rotation job or a not-needed card closes them.

### Tab

- [x] The left navigation shows "Leaked credentials" with a key icon apart
      from the security tabs.
- [x] With one open leak the key icon pulses red with badge `1`; `.calm`
      stops the pulse; with none open the icon is neutral without a badge.
- [x] Every row shows name, class, owner, where, when, rotated state and a
      link to its rotation job or decision card.

### Tests

- Unit:
  - [x] the secret-shape refusal for token prefixes, key headers and a
        high-entropy word; negative control: a plain path passes.
  - [x] the rotated rule: closed only by a passed job or a not-needed card.
- Integration:
  - [x] MCP `credential_leak_report` and `leaks.py report` land in the same
        store and show in the hub state.
- E2E:
  - [x] Chromium at 1366 and 390 px: the tab with a fixture of open and
        closed leaks, the pulse and badge, the links; screenshots.
