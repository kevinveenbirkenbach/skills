---
name: kvb-ci-tend-security
metadata:
  cloud: false
description: >
  On a tend call: fix a real Dependabot or scanning alert, card every dismiss.
---

`kvb-ci-tend` wakes the owner with an alert's fingerprint. One pass per
fingerprint.

```bash
tend_security.py secret <owner/repo> <number> --fp <fp>
tend_security.py fix <owner/repo> dependabot|code-scanning <number> --fp <fp> --evidence "<call chain>" --dir <clone> --base <ref> --path <dir>
tend_security.py dismiss-card <owner/repo> dependabot|code-scanning|secret-scanning <number> --fp <fp> --reason <r> --evidence "<text>" --dir <dir> --title "<question>" --keep-label "<answer>" --dismiss-label "<answer>" [--recommend keep|dismiss]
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
- **False positive or unreachable**: `dismiss-card`, a decision card that
  links the alert. Write `--title` and both answer labels in the operator's
  language, each label naming what it does, never Yes and No. The question
  says what the evidence shows, such as a false alarm or unreachable code,
  and `--recommend` names the answer it supports; leave it out when the
  evidence supports neither. Other words, labels or evidence make a new card.
  Only the operator's signed dismiss answer dismisses the alert: check it with
  your own MCP call `operator_message`, purpose `waive`, then run the `dismiss`
  call the output of `dismiss-card` names. It dismisses only that alert, once
  the hub proves that answer to that card. Where it says that no proxy
  answers, as in a sandbox, hand the command on the card over as an operator
  row (`kvb-org-operator`). Never dismiss an alert yourself, also not with that
  command.

Each command acks the fingerprint.
