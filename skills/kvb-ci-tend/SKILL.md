---
name: kvb-ci-tend
description: >
  Register repositories for a host timer tending PRs, issues, alerts; owner
  woken only on news.
---

`${CLAUDE_SKILL_DIR}/scripts/tend.py` keeps the registry; the host timer
`kvb-orchestrator-tend.timer`, which `make install` enables, polls it every
5 minutes. No agent loop runs while nothing happens.

```bash
tend.py add <owner/repo> --owner <agent>
tend.py remove <owner/repo>
tend.py list [--json]
tend.py poll
```

## Pass

1. Per repository and area (`prs`, `issues`, `code scanning`,
   `secret scanning`, `Dependabot`) one conditional `gh api` request with the
   last ETag; a 304 costs no rate limit and starts nothing. A source that is
   switched off or fails is named in the timer's journal; the others run.
2. A changed area adds its targets to `track.py` of `kvb-ci-observe` and
   polls them.
3. Each fingerprint not called yet and not acked becomes one radio call to
   the owner, naming the tender skill (`kvb-ci-tend-prs`, `-issues`,
   `-security`) and the fingerprint, never the finding's text.

## Owner

On the call, run the named skill on the fingerprint: `kvb-ci-tend-prs`,
`kvb-ci-tend-issues` or `kvb-ci-tend-security`. Its commands ack the
fingerprint; otherwise `track.py ack <fp> --verdict "<what you did>"`. An owner who does not ack
within 30 minutes gets the call once more, and the repository's tasks row
`tend/<owner/repo>` turns `blocked` with "agent not listening" until the ack.
The call needs a live radio listener in the owner's session.

State lives in the council directory: `tend/registry.json`, `etags.json`,
`sent.json`; acks in `track/acks.json`.
