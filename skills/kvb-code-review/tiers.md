# Tiers, effort and models

`scripts/review_tiers.py` holds every rule below; this file says how to pass
it the facts.

## Occasion

`--occasion` names where the push goes:

- `merge`: a push to the default branch, by refspec or from a checkout of it.
- `release`: a tag push (`refs/tags/...`, `--tags`, `--follow-tags`).
- `push`: anything else.

## Tier

| Tier | When | Judging | Harness skills | Skeptics |
| --- | --- | --- | --- | --- |
| SMALL | a push of at most 400 changed lines, no risky path | one `reviewer` for standards, legal and autonomy | none | critical and high only |
| MEDIUM | a push over 400 lines or touching a risky path | `standards`, `legal`, `autonomy` | `code-review`; `security-review` on risky paths | critical and high only |
| FULL | every `merge` and `release` | `standards`, `legal`, `autonomy` | every listed one | every finding |

Risky paths: hooks, permission and sandbox settings, signing, approval,
passkey and verifier code, CI workflows, secret, keyring and credential
handling. The script lenses run in every tier. `--tier` sets another tier
for one review, only on the operator's word.

## Effort

Every judging subagent, skeptic and harness skill runs at `low` for a
`push`, `high` for a `merge` and `max` for a `release`.

## Models

The `review` section of the Orchestrator's
`~/.local/state/kvb-orchestrator/settings.json` sets the model per harness
(`--runtime`: `claude-code`, `codex`, `gemini-cli` or any other name), tier
and lens (`reviewer`, `standards`, `legal`, `autonomy`, `skeptic`, `blocker`), and the
line limit of MEDIUM (`lines`). The hub's Settings, section "Code review",
edit it; a hand edit works too, and it holds no secret. A lens without a model there runs on
the harness default. Claude Code defaults: `reviewer` and `legal` Haiku,
`autonomy` Sonnet, `standards`, `skeptic` and `blocker` Opus.

## Stamp

The stamp records tier and occasion. The push hook accepts any tier for a
`push`, only a FULL `merge` or `release` stamp for a push to the default
branch, and only a FULL `release` stamp for a tag push.
