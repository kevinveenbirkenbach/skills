---
name: kvb-ci-observe-prs
description: >
  Watch a PR's CI checks for new failures.
---

The `kvb-ci-observe` skill's loop for the checks of one pull request, or one
Actions run.

```bash
${CLAUDE_SKILL_DIR}/../kvb-ci-observe/scripts/track.py add pr <owner/repo> <number> [--rules <file>]
${CLAUDE_SKILL_DIR}/../kvb-ci-observe/scripts/track.py add run <owner/repo> <run id> [--rules <file>]
${CLAUDE_SKILL_DIR}/../kvb-ci-observe/scripts/track.py wait <target> --interval 300 --timeout 21600
```

A pull request target follows its current head: every run of that commit.
Each new line is one cluster of failed jobs with its failing line; triage it
with the `kvb-ci-triage` skill, then ack it with the verdict. The watch ends
when every run of the head completed, or the pull request closed, and every
cluster is acked.
