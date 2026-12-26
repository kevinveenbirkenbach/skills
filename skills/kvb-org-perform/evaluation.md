# Perform: evaluating the table

`log.py report` shows per task class, model and effort the runs, the rated
runs and the share with the same result: completed, not redone, no failing
test, no follow-up.

Prices per million tokens in and out (claude-api reference, cached
2026-10-06): Haiku 5.5 $0.10 / $0.50, Sonnet 5.5 $2 / $10, Opus 5.5 $4 / $20,
Fable 5.1 $10 / $50.

- A row is added, or a cheaper setting extended to a class, only when the
  report shows at least 90 % over at least 20 rated runs, and only after the
  operator confirms it (for example through the `kvb-skill-tune` skill).
- A row whose rate falls below 90 % over 20 rated runs goes back to the
  default.
- Any other model enters the table only this way, and a trial run on a setting
  the table does not hold needs the operator's order. An ordered trial stands
  in the table with `none yet: trial` as its evidence until its 20 rated runs
  decide it.
- Decided by the operator on 2026-12-22: `opus` for balanced and deep work,
  `haiku` for fast work, `gpt-6.3-astra` in Codex, no spawn on `fable`. This
  ended the trial of `review-lens` on `sonnet`.
