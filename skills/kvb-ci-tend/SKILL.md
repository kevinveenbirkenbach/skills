---
name: kvb-ci-tend
metadata:
  cloud: false
description: >
  Register repositories for a host timer tending PRs, issues, alerts; owner
  woken only on news.
---

`${CLAUDE_SKILL_DIR}/scripts/tend.py` keeps the registry; the host timer
`kvb-orchestrator-tend.timer`, which `make install` enables, polls it every
5 minutes. No agent loop runs while nothing happens.

```bash
tend.py add <owner/repo> --owner <agent> [--watch]
tend.py owner <owner/repo> <number> --to <agent>
tend.py open <owner/repo>
tend.py found <owner/repo> [--skill <skill>]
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
3. The fingerprints not called yet and not acked become one radio call per
   repository and tender skill (`kvb-ci-tend-prs`, `-issues`, `-security`) to
   the owner. It names the skill, and the fingerprint or, for several, their
   number and `found`, which lists what nobody acked, the newest first;
   never a finding's text.
4. A code scanning alert of a rule on style calls nobody: its tool filed it
   under maintainability or in a family such as `clean.`
   (`scanned.py` of `kvb-ci-observe`), and nothing marks it as security. It stays on the security page of the repository.

## Watched repositories

With `--watch`, for a repository several lines work on, `prs` and `issues`
are watched instead, once in ten minutes: red jobs, open comments,
conflicts, reports of failed runs and new issues. Each line gets one message
with what is new for it, most urgent first; a red default branch and a
hotfix are a call, the rest a post. Nothing is acked: what is settled on
GitHub leaves the list, and `open` prints the rest. Looked at are the
newest 100 pull requests and the runs of the last 30 hours.

The line is the one set with `owner`, else the worker of an open tasks row
on that branch in this repository, else the repository's owner, who also
stands in for a line without a running session. Not yours: set the right
line with `owner`, which tells it once more. A stranger's pull request is
told by its number alone until `owner` gives it to a line.

## Owner

On the call, run the named skill on each fingerprint, which `found` lists when
there are several: `kvb-ci-tend-prs`, `kvb-ci-tend-issues` or
`kvb-ci-tend-security`. Its commands ack the fingerprint; otherwise `track.py
ack <fp> --verdict "<what you did>"`. An owner who does not ack within 30
minutes gets the call once more, and the repository's tasks row
`tend/<owner/repo>` turns `blocked` with "agent not listening" until the ack.
The call needs a live radio listener in the owner's session.

State lives in the council directory: `tend/registry.json`, `etags.json`,
`sent.json`, `watch/`; acks in `track/acks.json`.
