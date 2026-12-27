# Hotfix: stopping a running job

A running gate or deploy stops only when a merged hotfix it lacks turns one
of its targets green (void); otherwise never (the `kvb-org-organize`
capacity rules).

- `gate.py run` of the `kvb-check-gate` skill asks `void` before each
  target; on exit 3 finished targets keep their results.
- A deploy: whenever you act on it, run `void --target deploy`;
  hotfixes listing `deploy` or no target void it. Only on exit 3 stop it at
  the next safe point between stages. Never on a timer.
- After exit 3: sync, then rerun through `queue.py hold` (`kvb-org-queue`).
