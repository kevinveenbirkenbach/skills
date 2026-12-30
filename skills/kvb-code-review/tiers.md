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
| SMALL | a push of at most 400 changed lines, no risky path | one `reviewer` for standards and legal | none | critical and high only |
| MEDIUM | a push over 400 lines or touching a risky path | `standards`, `legal` | `code-review`; `security-review` on risky paths | critical and high only |
| FULL | every `merge` and `release` | `standards`, `legal` | every listed one | every finding |

Risky paths: hooks, permission and sandbox settings, signing, approval,
passkey and verifier code, CI workflows, secret, keyring and credential
handling. The script lenses run in every tier. `--tier` sets another tier
for one review, only on the operator's word.

## Effort

Every judging subagent, skeptic and harness skill runs at `low` for a
`push`, `high` for a `merge` and `max` for a `release`.

## Models

The routing matrix of kvb-org-route (`matrix.json`, the hub's
Controls > Rules > Routing) names the model of every part of a review, one
class per part: `review-reader`, `review-standards`, `review-legal`,
`review-skeptic` and `review-blocker`. The class names the tier of the model,
the occasion the effort. `review.py plan --runtime <harness>` prints the model
of each part or, where the harness has none for that tier, the sentence that
says so; `brief`, `record` and `judge` stop with that sentence.

The line limit of MEDIUM (`lines`) is in the `review` section of the
Orchestrator's `~/.local/state/kvb-orchestrator/settings.json`, edited on the
hub's Settings, section "Code review", or by hand. A model edited there before
requirement 479 no longer counts; `make install` names each one with its row.

## Stamp

The stamp records tier and occasion. The push hook accepts any tier for a
`push`, only a FULL `merge` or `release` stamp for a push to the default
branch, and only a FULL `release` stamp for a tag push.
