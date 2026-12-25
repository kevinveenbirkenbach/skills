---
name: kvb-ci-observe-secrets
metadata:
  cloud: true
description: >
  Watch new code and secret scanning alerts.
---

The `kvb-ci-observe` skill's loop for the open code scanning and secret
scanning alerts of one repository.

In a cloud session (`CLAUDE_CODE_REMOTE=true`) everything you write is public:
follow `${CLAUDE_SKILL_DIR}/cloud.md` instead of the text below, which only
shows the path of `track.py`.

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
