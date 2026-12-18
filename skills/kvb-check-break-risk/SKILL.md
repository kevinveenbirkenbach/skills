---
name: kvb-check-break-risk
metadata:
  cloud: true
description: >
  Derive break risk from measurement for every `kvb-check-confidence`
  report; also on "what could this break?" or a named threshold.
---

Fast path, only docs, comments or tests that ran green with it: name the
files (`git diff --cached --name-only`), report under 1%. Else the method:

1. **Consumers**: enumerate and count them in `HEAD` (`git grep <symbol>
   HEAD`), code graph first.
2. **Delta**: old vs new on today's inputs, at the surface.
3. **Live or latent** per finding.
4. **Matrix**: a verdict per deployment axis.
5. **Failure mode**: closed or open.
6. **Evidence**: executed, negative-controlled.

Read `${CLAUDE_SKILL_DIR}/reference.md` for steps and anchors,
`${CLAUDE_SKILL_DIR}/../kvb-check-confidence/chain.md` before reporting.

An operator-named threshold gates the work: get the cheapest evidence
closing the gap, re-measure; report a miss only when that evidence is out
of reach, naming it.
