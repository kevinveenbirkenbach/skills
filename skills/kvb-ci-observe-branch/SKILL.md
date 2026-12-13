---
name: kvb-ci-observe-branch
description: >
  Watch a branch's CI for new failures.
---

The `kvb-ci-observe` skill's loop for the runs of one branch's head, such as
the default branch or a line: every run of the commit the branch points to
at each poll.

```bash
${CLAUDE_SKILL_DIR}/../kvb-ci-observe/scripts/track.py add branch <owner/repo> <branch> [--rules <file>]
${CLAUDE_SKILL_DIR}/../kvb-ci-observe/scripts/track.py wait <target> --interval 600 --timeout 21600
```

Each new line is one cluster of failed jobs; triage it with the
`kvb-ci-triage` skill and ack it with the verdict. A branch moves, so the
target never ends: the watch stops at its timeout or the operator's word.
