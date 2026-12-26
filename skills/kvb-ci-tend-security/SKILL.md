---
name: kvb-ci-tend-security
description: >
  On a tend call: fix a real Dependabot or scanning alert, card every dismiss.
---

`kvb-ci-tend` wakes the owner with an alert's fingerprint. One pass per
fingerprint.

```bash
tend_security.py secret <owner/repo> <number> --fp <fp>
tend_security.py fix <owner/repo> dependabot|code-scanning <number> --fp <fp> --evidence "<call chain>" --dir <clone> --base <ref> --path <dir>
tend_security.py dismiss-card <owner/repo> dependabot|code-scanning|secret-scanning <number> --fp <fp> --reason <r> --evidence "<text>" --dir <dir>
```

## Secret alerts first

`secret` calls the operator at once with the secret type and the alert's
link; the value never leaves GitHub. The operator rotates it; the alert is
resolved as `revoked` afterwards.

## Check

Is the vulnerable code reachable from a shipped path, or is the alert a
false positive? Evidence is a call chain (`file:line`), a test or the
dependency tree.

- **Real**: `fix` checks `fix/security/<kind>-<number>` out at `--path` (an
  absolute directory the session released) through `pkgmgr worktree up`,
  registers it as `tend/<owner/repo>/<kind>-<number>` with the open 90/5 key
  result, sets it running last and acks; a failed register step leaves the
  alert unacked and a task that was not running blocked: remove that
  worktree, then run `fix` again. A failed init hook leaves the task blocked
  with a key result to run the hook there and the alert unacked: repair the
  hook, remove that worktree and run `fix` again, which marks the result
  met, sets the task running and acks. Fix it there as a `kvb-org-parallel` sidetree; a
  version pin only with its proven cause, never a patch pin. The fix leaves
  only through `kvb-git-push`.
- **False positive or unreachable**: `dismiss-card`, a decision card with
  the evidence whose recommended first option keeps the alert open. Only
  the operator's answer dismisses it; never dismiss an alert yourself.

Each command acks the fingerprint.
