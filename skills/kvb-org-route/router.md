# Route: how the router decides

## Tier and mode

The tier comes from the matrix until the class's start tier holds 20 runs of
evidence (`kind: run` lines of `kvb-org-perform/scripts/log.py`, minutes and
tokens per task with rework and escalation summed, `unknown` tokens
skipped). Then every allowed tier with 20 runs and at least 80 % `ok` is
scored `q * ok - s * minutes_norm - t * tokens_norm` with the triangle point,
and the best score wins; the reason line names it. The mode is scored the
same way from `log.py package` lines (a conflict or rerun is not `ok`); a
package without declared files, or sharing one with a running package, is
always serial.

## Levels

The `effective:` line names every value with its level: a package's own
mode, lanes, tier and pin, then the agent profile's point, mode, lanes,
allowed tiers and pins, then the general setting of the hub's Rules ›
Routing (`routing.json`), then `matrix.json`.

## Where

A task goes to a cloud session unless one check keeps it local, in this
order: its harness adapter has no `passed` cloud smoke test, its class's
`where` is `local`, it names no `--files`, a file matches a secret rule
(`matrix.json` `cloud.secrets`, overridden by the hub's Rules › Routing), or
`kvb-check-leaks/scripts/leaks.py`'s scan finds a secret in a file. Code
that only reads a secret stays cloud-fit. Who starts the session is the
`cloud.start` mode: `agent` or `operator-row`. Every decision appends one
line to `routing.jsonl` beside the hub's files, names only, which the hub's
audit view counts and explains.

## Adapters

| Harness | Tier to model | Effort | Status | Cloud smoke |
| --- | --- | --- | --- | --- |
| `claude-code` | `fast` haiku, `balanced` sonnet, `deep` inherit; the hub's Controls → Models overrides fast and balanced | Agent `effort` | verified | passed: `claude --cloud` under `script` (340) |
| `codex` | the hub's model for the tier as `-c model=<id>`, else inherit | `-c model_reasoning_effort=<level>` (`codex exec` ignores the effort of `config.toml`) | verified | untested |
| `hermes` | the hub's LiteLLM alias `kvb-<tier>`, else inherit | inherit | unverified: Hermes' own model and effort config keys were not checked against its docs | untested |
| `openclaw` | the hub's LiteLLM alias `kvb-<tier>`, else inherit | inherit | unverified: OpenClaw's own model and effort config keys were not checked against its docs | untested |
