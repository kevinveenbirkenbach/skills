---
name: kvb-check-leaks
metadata:
  cloud: true
description: >
  Leaked credentials.
---

Every leaked or flagged credential lives in the hub's 🔑 Leaked credentials
tab, never in one agent's memory. Report a leak the moment you see it; the
key pulses red while any row is open.

With `CLAUDE_CODE_REMOTE=true` (cloud) there is no hub: run only `scan`, and
name a key you found in `PRIVATE.md` of the handover, never in public.

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/leaks.py report --name <what> --class general|project --owner <agent> --where <transcript, log or file> --when <ISO time> [--script <rotation script>]
python3 ${CLAUDE_SKILL_DIR}/scripts/leaks.py rotated --id <row> --job <hub job>
python3 ${CLAUDE_SKILL_DIR}/scripts/leaks.py rotated --id <row> --decision <card>
python3 ${CLAUDE_SKILL_DIR}/scripts/leaks.py list [--json]
```

Each prints one `{"call", "path", "sha256"}` line per hub call and posts
nothing; send each with the MCP tool `call_prepared` (`path`, `sha256` as
printed), signed by your session key, and read the hub's answer there. The
MCP tools `credential_leak_report`, `credential_rotated` and
`credential_leak_list` of the hub do the same directly.

## Never a value

- Name the credential and where it leaked; never paste it, not even cut.
- The hub refuses a field that looks like a value (token prefixes such as
  `gho_` or `sk-`, private key headers, long random words) and names only
  that field. Rewrite the field; never retry with the value masked.
- A second report of the same name and where adds nothing.

## Closing a row

- **Rotated**: only a passed rotation job closes it. Add the rotation as an
  operator row whose command runs the row's `--script` and whose check is
  the script's verify step (new credential accepted, old one refused). Once
  the hub job ends with exit 0 and the check passed, run `rotated --job`.
- **Not needed** (never stored, a public example value): send a decision
  card through `decision_request` whose question names the row id and offers
  the option `Not needed`; once the operator picked it with the passkey, run
  `rotated --decision`.
- Your word, a failed job or any other card is refused. The operator can
  close a row in the tab too, signed with the passkey, by the same proofs.

## Scan

`leaks.py scan <path> ...` reads files and folders and prints one
`{"file", "line", "name"}` line per real secret: a known token prefix, an
AWS key id, a private key, a JWT, a URL carrying a login, or a random
literal assigned to a secret-named key. It names the kind, never the value;
code that only reads a secret (`os.environ["TOKEN"]`) is no finding. Exit 1
when it found one, 2 when a path does not exist. `kvb-org-route` runs it on a
task's files before a cloud start.

## Seed

`leaks.py seed --register <file>` adds Table A of a rotation register once;
a rerun adds nothing, and every row starts open whatever the register
claims.

## Exit codes

- `0`: prepared or a clean scan; the hub's refusal, naming the field, is the
  answer of `call_prepared`.
- `1`: the scan found a secret.
- `2`: usage error or a register without rows.
