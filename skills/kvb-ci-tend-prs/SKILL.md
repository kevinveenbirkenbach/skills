---
name: kvb-ci-tend-prs
metadata:
  cloud: false
description: >
  On a tend call: answer every PR review thread, then add the Merge card.
---

`kvb-ci-tend` wakes the owner with a fingerprint. One pass per fingerprint;
the ack makes sure no thread is judged twice.

```bash
tend_prs.py threads <owner/repo> <number>
tend_prs.py answer <owner/repo> --thread <id> --fp <fp> --verdict valid|invalid|out-of-scope|disputed --link <url or evidence>
tend_prs.py card <owner/repo> <number> --dir <sidetree> --evidence "<check>=<log line>" ... [--side <login>]
```

## Threads

`threads` lists each unresolved thread, from CodeRabbit, bots and people
alike. Per thread one verdict:

- **valid**: fix it in the pull request's sidetree (`kvb-org-parallel`),
  commit, push through the operator, then `answer --verdict valid --link
  <commit URL>`.
- **invalid**: `answer --verdict invalid --link "<file:line, test or log
  line>"`.
- **out of scope**: open an issue, then `answer --verdict out-of-scope
  --link <issue URL>`.
- **disputed**: the `kvb-think-dialectic` skill decides first; then answer
  with its verdict.

`answer` replies, resolves the thread and acks the fingerprint.

## Merge card

Once `merge_gate.py gate` of `kvb-git-pr-merge` exits 0, `card` adds the
Merge card, an operator row `gh pr merge`, only when every required check
has its evidence line (the log line where the change ran; a skipped spec is
no evidence) and the `kvb-code-review` stamp covers the sidetree's head.
The operator merges by passkey; never `gh pr merge` yourself, never
`--auto`.
