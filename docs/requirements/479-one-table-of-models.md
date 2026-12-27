# 479 - One Table of Models

## User Story

As the operator, I want one table that says which model does which work, reviews included,
so that a change of model is one edit and no reader keeps an old one.

Evidence: the routing matrix (330, `skills/kvb-org-route/matrix.json`) and the table of the
reviews (159, `skills/kvb-code-review/scripts/review_tiers.py`) each hold models of their
own. The hub has the defaults of the reviews and the models of the tiers a second time
(`reviewmodels.py`, `modelmap.py`), and the cloud route has its own list
(`skills/kvb-org-route/scripts/cloud.py`).

## Decisions (operator-confirmed 2026-12-24, decision 3989f5a12e206b9f; do not re-litigate)

1. **One shared table of models for the readers and skeptics**, the routing matrix of 330.

## Decisions of the agent (operator-confirmed 2026-12-26, answer `a82d638a9dda6a29`; do not re-litigate)

1. **What falls in 159**: its decisions 6 and 7, and the names of models in its decisions 2
   and 3. Its tiers, their rules and the effort by occasion stay.
2. **One row per part of a review**: the one reader of a SMALL review, standards, legal, the
   skeptic and the blocker of a critical finding. A row names the tier of the model. The
   effort comes from the occasion, as in 159, also where the matrix has no such effort.
3. **Every harness**: the matrix gets a column for each harness the reviews know, Gemini CLI
   included. A harness without a model for a tier says so, and the review stops there with
   that sentence.
4. **Kept answers stay valid**: a kept answer counts as long as its model is the same as or
   stronger than the one the table names now, as today.
5. **An own table that somebody edited by hand is not dropped in silence**: the install names
   each edited model and the row of the matrix it belongs to, and changes nothing by itself.
   Rejected: turning each into a pin, as a pin holds one model for every harness.

## Approach

```mermaid
flowchart TD
    M1["🗂️ Routing matrix, one file"] --> M2["🤖 Subagents of every line"]
    M1 --> M3["🔎 Readers of a review"]
    M1 --> M4["⚖️ Skeptics of a review"]
    M5["✏️ Operator edits the table on the hub"] --> M1
```

## Acceptance Criteria

- [ ] `review.py plan` names for each part of a review the model that `route.py` names for it, for SMALL, MEDIUM and FULL.
- [ ] After one edit of the matrix both name the new model, without a second edit.
- [ ] No code file and no settings file besides the matrix names a model for a review.
- [ ] The effort of a review is the one of its occasion, also for a release.
- [ ] For Claude Code, Codex and Gemini CLI the plan names a model, or the sentence that none is set.
- [ ] With a review table edited by hand the install names each edited model and its row.
- [ ] A kept answer of a stronger model still counts after the table names a weaker one, the other way round it does not.
- [ ] The settings page shows the parts of a review in the routing table and has no second table for them.
- [ ] Requirement 159 names this one at its decisions 2, 3, 6 and 7.

### Tests

- Unit:
  - [ ] the model of each part per tier and harness, the order of models, an old table edited by hand.
- Integration:
  - [ ] one edit of the matrix, then the plan of a review and the route of a subagent.
- E2E:
  - [ ] the settings page shows one table, and an edit there reaches the next plan.
