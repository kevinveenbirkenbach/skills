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

- [x] `review.py plan` names for each part of a review the model that `route.py` names for it, for SMALL, MEDIUM and FULL.
      Proof: `tests/test_review_plan.py` `test_the_plan_names_for_each_part_the_model_the_router_names_before_and_after_one_edit_of_the_matrix`.
- [x] After one edit of the matrix both name the new model, without a second edit.
      Proof: the same test, and with a hub `tests/test_models_resolver.py` `test_a_tier_the_hub_leaves_empty_follows_one_edit_of_the_matrix_and_one_it_sets_does_not`. The fast tier of Claude Code stays the cheapest model of `prices.json` on a host with the hub (213, decision 2).
- [x] No code file and no settings file besides the matrix names a model for a review.
      Proof: `review_tiers.py`, `reviewmodels.py`, `cloud.py` and the defaults of `modelmap.py` hold none; `tests/test_review_tiers.py` `test_a_stored_file_with_a_table_or_a_queued_list_of_its_own_keeps_every_other_saved_setting` drops a stored one.
- [x] The effort of a review is the one of its occasion, also for a release.
      Proof: `tests/test_review_plan.py` `test_the_effort_is_the_one_of_the_occasion_also_where_the_hub_sets_one_for_the_class`.
- [x] For Claude Code, Codex and Gemini CLI the plan names a model, or the sentence that none is set.
      Proof: `tests/test_review_plan.py` `test_each_harness_gets_a_model_or_the_sentence_that_none_is_set_and_there_the_review_stops`.
- [x] With a review table edited by hand the install names each edited model and its row.
      Proof: `tests/test_review_plan.py` `test_the_install_names_each_model_edited_by_hand_with_its_row_and_nothing_else`, over the installer `tests/test_install_review_models.py` `test_the_home_install_names_each_review_model_edited_by_hand_with_its_row_and_changes_nothing`.
- [x] A kept answer of a stronger model still counts after the table names a weaker one, the other way round it does not.
      Proof: `tests/test_code_review_stamp.py` `test_a_verdict_counts_only_where_its_model_ranks_at_or_above_the_required_one`.
- [x] The settings page shows the parts of a review in the routing table and has no second table for them.
      Proof: `tests/e2e/test_review_models_e2e.py` `test_the_settings_page_holds_the_line_limit_and_no_second_table_of_models_at_1920_and_390` and the test of the last box.
- [x] Requirement 159 names this one at its decisions 2, 3, 6 and 7.
      Proof: `159-review-tiers-and-models.md`, decisions 2, 3, 6 and 7.

### Tests

- Unit:
  - [x] the model of each part per tier and harness, the order of models, an old table edited by hand.
        Proof: the tests named above.
- Integration:
  - [x] one edit of the matrix, then the plan of a review and the route of a subagent.
        Proof: `tests/test_review_plan.py` `test_the_plan_names_for_each_part_the_model_the_router_names_before_and_after_one_edit_of_the_matrix` runs both programs.
- E2E:
  - [x] the settings page shows one table, and an edit there reaches the next plan.
        Proof: `tests/e2e/test_review_models_e2e.py` `test_the_routing_table_shows_each_part_of_a_review_and_an_edit_there_reaches_the_next_plan`.
