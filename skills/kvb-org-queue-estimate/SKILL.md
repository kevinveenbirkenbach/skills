---
name: kvb-org-queue-estimate
metadata:
  cloud: false
description: >
  Ask agents to estimate tasks; forecast duration, cost, budget.
---

## Request estimates

One newsletter asks every agent holding a RASCI role (R, A, S, C or I) in an
open task of the `kvb-org-rasci` register that carries no complexity yet to
record its business value and complexity (Fibonacci) with `rasci.py
estimate`. The Orchestrator's "Request estimates" button, shown in
story points mode, runs the same script. It sends only when invoked, never
by itself, to save tokens.

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/estimate.py show
python3 ${CLAUDE_SKILL_DIR}/scripts/estimate.py request [--session <id>]
```

- `show` prints the newsletter and sends nothing; `request` sends exactly one
  newsletter, or none while every open task carries a complexity.
- Each agent answers with its own `rasci.py estimate <task> "<you>" --value
  <fib> --complexity <fib>`, never for another party.

## Forecast

From finished tasks and readings of a budget, without a model: what one task
takes, when a list ends and how full the budget is then, how many tasks fit
until a goal. A list also dates its releases, names the next clicks of the
owner and ends with one note per cause to warn of. Each estimate is a middle
value and a range made to hold 90 of 100 cases; the level now holds fewer. Read
`forecast.md` beside this file before you write an input; `forecast.json` holds
the fixed values. Measured shares of a person stay in the input on their own
computer, never in a repository.

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/forecast.py task <file> --kind <kind> --repository <owner/name>
python3 ${CLAUDE_SKILL_DIR}/scripts/forecast.py list <file>
python3 ${CLAUDE_SKILL_DIR}/scripts/forecast.py goal <file>
python3 ${CLAUDE_SKILL_DIR}/scripts/forecast.py learn <file>
```

- Give a number on only with its range, its age and the word measured or
  estimated; `not enough data` stays that sentence, never a guess of yours.
- Run `learn` after each finished task and each reading.
- How long a job waits in the queue of this machine says `queue.py list`
  (`kvb-org-queue`), not this program.
