# Cloud Lane Contract

You are one lane of a swarm, running in a Claude Code cloud session. Your
result is a proposal: the operator reviews your branch on their own host.

## Task

- The brief you were started with is the task. Change only what it names;
  everything else you notice goes into the hand-back's residuals.
- Read the repository's `AGENTS.md` first, its "Cloud sessions" section
  before the rest when it has one.

## Git

- Push only the `cloud/<topic>` branch the brief names. Never push another
  branch, merge, tag or delete a branch.
- For that branch you may open one pull request, as a draft. Never approve it
  or mark it ready. GitHub answers `gh api` in this VM, not `gh pr`.
- The body of your last commit ends with the hand-back block of the brief, as
  one paragraph of at most 15 lines that `handback.py` reads: the line
  `Hand-back:` and one `<label>: <value>` line per field, a line without a
  label continuing the field above:

```text
Hand-back:
Verdict: <ready, proposal or abandoned, and why>
Score: <the two lines of kvb-check-score's score.py, verbatim>
Evidence: <the strongest proof lines, each marked proven or derived>
Residuals: <what keeps each number below 100, or none>
CI runs: <the run URLs or ids, or none; the dispatches the operator should start>
Commands: <the commands that produced the evidence>
```

## Tests

- Run every non-e2e test the change touches in this VM.
- Start a stack or an e2e run only after measuring that it fits this VM:
  free RAM and disk against what it needs. When e2e fits, run the pre-tests,
  commit, then run e2e in the background while you go on.
- What does not fit runs through the repository's CI wrapper on your branch.
  Never dispatch one yourself: the CI dispatch you need goes into the CI runs
  line for the operator.

## Limits

- No secrets: never ask for, print or write a credential, token or key.
- No inventories, vault files or `.env` files, even where the repository
  holds some.
- No other repositories: clone, fetch and push only this one.
