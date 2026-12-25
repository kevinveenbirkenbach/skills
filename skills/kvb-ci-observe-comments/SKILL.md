---
name: kvb-ci-observe-comments
metadata:
  cloud: true
description: >
  Watch unanswered PR review comments and threads.
---

The `kvb-ci-observe` skill's loop for the comments of one pull request:
CodeRabbit, Quality, other bots and people.

```bash
${CLAUDE_SKILL_DIR}/../kvb-ci-observe/scripts/track.py add comments <owner/repo> <number>
${CLAUDE_SKILL_DIR}/../kvb-ci-observe/scripts/track.py wait <target> --interval 1800 --timeout 21600
```

Each new line is one open review thread whose last comment is not the pull
request author's, or a conversation comment after the author's last reply.

1. Read the thread on GitHub and judge it: a real finding, a question, or
   noise.
2. A real finding is fixed in its own worktree from the pull request's
   head (the `kvb-org-parallel` sidetree rules), never in the line under a
   running gate.
3. Replies and resolved threads go to the operator as one hub card per pull
   request (`kvb-match`): the fix commit and the answer text per thread.
   The operator's signed GitHub action posts and resolves; never post with
   your own token.
4. `track.py ack <fingerprint> --verdict '<fixed in <sha> | answered | noise: why>'`
   once the card is decided.

The watch ends when the pull request is closed or merged and every thread is
acked.

## In a cloud session

In a cloud session (`CLAUDE_CODE_REMOTE=true`) follow
`${CLAUDE_SKILL_DIR}/cloud.md` instead of the steps above.
