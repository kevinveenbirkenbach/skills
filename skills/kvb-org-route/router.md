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

A task goes to a cloud session only when every check holds; the reason line
names the first that fails, in this order: its harness adapter has a cloud
entry whose smoke test `passed` and a start for the `cloud.start` mode
(`smoke:`, `start:`), its class's agent place is `cloud` or `auto`
(`matrix.json` `agent`, `local` for lookup and mechanical-edit, overridden
per work class by the hub's Rules › Routing; `auto` checks as `cloud` does),
it names `--files`, no file matches a secret rule (`matrix.json`
`cloud.secrets`, overridden by the hub's Rules › Routing), and
`kvb-check-leaks/scripts/leaks.py`'s scan finds no secret in one; then
`--branch feature/<topic>` names the result branch (`branch`), and
`scripts/refs.py` finds, offline, every file tracked and clean
(`untracked`, `dirty`) and HEAD in a remote-tracking ref of a GitHub
repository (`unpushed`) on the hub's opted-in list `cloud.repos`
(`opt-in:<owner/name>`). The secret checks come first, so no reason line
asks to commit a secret. Code that only reads a secret stays cloud-fit. The
`cloud.start` mode is `operator-row` (348 stage 1: one row per round runs
`cloud_waiting.py approve` of `kvb-org-parallel` on the pinned list, or
`cloud_round.py` on one round: `route.py` raises that second row from the
adapter's `operator-cli` argv once the round file exists and pins that file;
where the agent can write its own skills no row is raised, and the `start:`
line says what it waits for) or `hub` (stage 2: the adapter's
routine, none yet); a sandboxed agent never starts a session, so an `agent`
start saved before reads as `operator-row`. Every decision appends one line
to `routing.jsonl` beside the hub's files, names only, which the hub's audit
view counts and explains.

## Job place

The `job:` line names where the package's heavy commands run: the class's
own job place while it offers every need, else the first of `matrix.json`
`jobs` that does (`queue`, `vm`, `ci`); `auto` always takes that first one.
A need comes from the class (`needs`) or from the spawn (`--needs`):
`secrets` and `host-state` stay in the local queue, `privileged-docker` runs
on a cloud VM only while its `smoke` entry there says `passed`, which the
smoke record of requirement 347 decides, else in CI. `job: none` means no
place offers them all: split the package. An unknown need is refused.

## Adapters

| Harness | Tier to model | Effort | Status | Cloud |
| --- | --- | --- | --- | --- |
| `claude-code` | `fast` haiku, `balanced` and `deep` opus; the hub's Controls → Models overrides them | Agent `effort` | verified | smoke passed (340); rounds start through `cloud_round.py`, no hub routine, session `claude.ai/code`, result a branch |
| `codex` | `gpt-6.3-astra` for every tier as `-c model=<id>`; the hub's Controls → Models overrides it | `-c model_reasoning_effort=<level>` (`codex exec` ignores the effort of `config.toml`) | verified | none: resolves local (340 decision 11) |
| `hermes` | the hub's LiteLLM alias `kvb-<tier>`, else inherit | inherit | unverified: Hermes' own model and effort config keys were not checked against its docs | none: resolves local |
| `openclaw` | the hub's LiteLLM alias `kvb-<tier>`, else inherit | inherit | unverified: OpenClaw's own model and effort config keys were not checked against its docs | none: resolves local |
