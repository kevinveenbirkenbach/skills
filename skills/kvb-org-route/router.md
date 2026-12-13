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
Routing (`routing.json`), then `matrix.json`. The hub writes only the keys
the operator set; every other key follows `matrix.json`, so a downgrade
reaches the next spawn. Each key of a work class offers `inherit`, so a
value equal to the matrix's stays set when picked, while Adopt on the
Models page unsets a key it would set to the matrix's value. Purposes saved
under Controls › Models before requirement 350 are dropped at the hub's
next start, never folded into the signed routing (332): set a past pick
again under Rules › Routing. The Models page shows what `route.py resolve`
spawns per class: the tier the evidence picks, from a checked class's start
tier, the tier of a checked class's one escalation on red, and a pin's
model on the pin's own harness only; `route.py` moves a pinned spawn to
that harness. The hub writes `models.json` at its start and on every save
from the spawn log in its durable root (`councilroot.py durable`, mounted
as `--kept`), so new evidence reaches it only then; a `models.json` written
before its tier table leaves `route.py` on the shipped adapter models.

## Where

A task goes to a cloud session unless one check keeps it local, in this
order: its harness adapter has no `passed` cloud smoke test, its class's
agent place is neither `cloud` nor `auto` (`matrix.json` `agent`, `local`
for lookup and mechanical-edit, overridden per work class by the hub's
Rules › Routing; `auto` checks as `cloud` does), it names no `--files`, a file matches a
secret rule (`matrix.json` `cloud.secrets`, overridden by the hub's Rules ›
Routing), or `kvb-check-leaks/scripts/leaks.py`'s scan finds a secret in a
file. Code that only reads a secret stays cloud-fit. Who starts the session
is the `cloud.start` mode: `agent` or `operator-row`. Every decision appends
one line to `routing.jsonl` beside the hub's files, names only, which the
hub's audit view counts and explains.

## Adapters

| Harness | Tier to model | Effort | Status | Cloud smoke |
| --- | --- | --- | --- | --- |
| `claude-code` | `fast` haiku, `balanced` sonnet, `deep` inherit; the hub's Controls → Models overrides fast and balanced | Agent `effort` | verified | passed: `claude --cloud` under `script` (340) |
| `codex` | the hub's model for the tier as `-c model=<id>`, else inherit | `-c model_reasoning_effort=<level>` (`codex exec` ignores the effort of `config.toml`) | verified | untested |
| `hermes` | the hub's LiteLLM alias `kvb-<tier>`, else inherit | inherit | unverified: Hermes' own model and effort config keys were not checked against its docs | untested |
| `openclaw` | the hub's LiteLLM alias `kvb-<tier>`, else inherit | inherit | unverified: OpenClaw's own model and effort config keys were not checked against its docs | untested |
