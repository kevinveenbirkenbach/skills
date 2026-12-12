---
name: kvb-org-perform
description: Alias of kvb-org-route.
---

Alias of `kvb-org-route` until every caller is migrated: spawn through
`kvb-org-route`, whose `matrix.json` holds the task classes, and set what
`route.py resolve <class> --harness <harness>` prints, and enter the spawn
in the `kvb-org-rasci` register as R.

This skill keeps the spawn log (`scripts/log.py`, its PreToolUse hook logs
every Agent spawn and refuses one at MemAvailable < 25 % or memory PSI
avg10 >= 20) and the hub model lookup (`scripts/models.py`).

## Feedback

Once you have judged the result, and whenever the operator follows up on it
or corrects it, read `feedback.md` next to this file and log the rating or the
follow-up as it says.

Read `evaluation.md` next to this file before reading `log.py report` or
changing a row of the table.
