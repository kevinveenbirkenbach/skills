---
name: kvb-ci-tend-issues
metadata:
  cloud: false
description: >
  On a tend call: triage a new issue; close or solve it.
---

`kvb-ci-tend` wakes the owner with an issue's fingerprint (`track.py` names
`#<n>`). One pass per fingerprint.

```bash
tend_issues.py settle <owner/repo> <number> --fp <fp> --outcome duplicate|not-reproducible|out-of-scope|valid --evidence "<text>" [--label <name>]
```

## Check

1. **Duplicate**: search open and closed issues for the same symptom.
2. **Reproducible**: reproduce it on the default branch; the command and
   its output are the evidence.
3. **In scope**: the repository's README and requirements decide.

## Outcome

`settle` writes one comment with the outcome and its evidence, labels the
issue and acks the fingerprint:

- **duplicate**: `--evidence "#<original>"`, label `duplicate`, closed.
- **not-reproducible**: the reproduction as evidence, label `invalid`,
  closed.
- **out-of-scope**: the scope as evidence, label `wontfix`, closed.
- **valid**: `--label` of its kind, left open; then the
  `kvb-git-issue-solve` skill fixes it in a sidetree and opens a pull
  request with `Closes #<n>`, which `kvb-ci-tend-prs` tends.

Closing is the agent's, always with its evidence; a closed issue reopens
with one click.
