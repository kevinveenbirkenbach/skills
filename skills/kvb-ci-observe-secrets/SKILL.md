---
name: kvb-ci-observe-secrets
metadata:
  cloud: true
description: >
  Watch new code and secret scanning alerts.
---

The `kvb-ci-observe` skill's loop for the open code scanning and secret
scanning alerts of one repository. With `CLAUDE_CODE_REMOTE=true` read the
last section first: there everything you write is public.

```bash
${CLAUDE_SKILL_DIR}/../kvb-ci-observe/scripts/track.py add alerts <owner/repo> --codeql --secrets
${CLAUDE_SKILL_DIR}/../kvb-ci-observe/scripts/track.py wait <target> --interval 1800 --timeout 21600
```

Each new line carries the rule id or secret type and path:line, never a
secret value. A code scanning alert is fixed in its own worktree (the
`kvb-org-parallel` sidetree rules). A leaked secret goes to the operator at
once by radio and as a row for its rotation (`kvb-org-operator`); never
print or copy the value. Ack each with its verdict; alerts never end the
watch.

## In a cloud session

In a cloud session (`CLAUDE_CODE_REMOTE=true`) this replaces the loop above.
Read `${CLAUDE_SKILL_DIR}/../kvb-ci-observe/cloud.md` first.

- `add` prints one target per kind. `poll` both once now and once before you
  finish; no `wait`. A kind that answers `not readable` (exit 3) stays refused
  for this session: the question is open, it never means that there is no
  alert.
- Everything you write is public: commits, branch names, comments, the radio
  and `cloud-agent ask`. None of them says that an alert exists, its kind,
  rule, path or count. What was printed stays in your answer to the owner.
- Fix a code scanning alert only when `git diff <base>...HEAD -- <path>` shows
  its line as one your own branch wrote, with a neutral commit message. Any
  other hole and every leaked secret stays untouched: a public fix would show
  it. An ack stays in this session, so ack what you put into your answer.
- For what stays untouched and for a refused kind, write this neutral line,
  once for all of them:
  `cloud-agent ask --way "changed nothing" --operator risk "Please look at the Security tab of this repository."`
