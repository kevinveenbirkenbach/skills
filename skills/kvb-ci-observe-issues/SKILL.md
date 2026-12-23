---
name: kvb-ci-observe-issues
metadata:
  cloud: true
description: >
  Watch a repository for new issues.
---

The `kvb-ci-observe` skill's loop for the open issues of one repository,
optionally only those carrying every label given.

```bash
${CLAUDE_SKILL_DIR}/../kvb-ci-observe/scripts/track.py add issues <owner/repo> [--label <name> ...]
${CLAUDE_SKILL_DIR}/../kvb-ci-observe/scripts/track.py wait <target> --interval 1800 --timeout 21600
```

Each new line is one issue, `#<n>` and its masked title. Triage it: a bug
goes to the `kvb-git-issue-solve` skill in its own worktree, a question or a
duplicate to the operator as a hub card. Ack it with the verdict once it is
handed on. Issues never end the watch; stop it when the operator says so.

In a cloud session (`CLAUDE_CODE_REMOTE=true`) read
`${CLAUDE_SKILL_DIR}/../kvb-ci-observe/cloud.md` first. Solve
only an issue your task names, on the branch checked out. Name every other
one in your answer; no label, no reply, no close. For a question or a
duplicate write `cloud-agent ask --way "<left open>" "<#n: what it needs>"`.
