---
name: kvb-check-confidence
metadata:
  cloud: true
description: >
  Report calibrated fix confidence and break risk unprompted when staging,
  declaring a fix or bundle ready, or summarizing shippable work.
---

Before the closing `kvb-check-score` block, invoke `kvb-check-break-risk`
and report its number, never your own.

1. **Fix confidence** and **break risk**, two percentages.
2. **Score**: for a commit `block.py` (step 2 of
   `kvb-git-commit-no-verify`), else
   `${CLAUDE_SKILL_DIR}/../kvb-check-score/scripts/score.py` with both and
   its flags; exit 4 forbids the commit.
3. **Evidence**: strongest proof lines, proven or derived.
4. **Residuals** per number.

Read `${CLAUDE_SKILL_DIR}/chain.md` before every report.

Objective: the `kvb-skill-tune` skill's **Objective** section.
