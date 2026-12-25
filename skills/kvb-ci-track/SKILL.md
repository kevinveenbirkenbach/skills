---
name: kvb-ci-track
metadata:
  cloud: true
description: >
  Alias of kvb-ci-observe.
---

This skill moved into the `kvb-ci-observe` skill: read its `SKILL.md` and
the observer sub-skill it routes to. `${CLAUDE_SKILL_DIR}/scripts/track.py`
stays as an alias that runs
`${CLAUDE_SKILL_DIR}/../kvb-ci-observe/scripts/track.py` with the same
arguments, so running watches and scripts keep working.
