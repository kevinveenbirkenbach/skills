# 214 - Pull Request Merge Gate

## User Story

As the operator, I want every pull request merge to pass one gate that
proves the CI green and every review comment answered or fixed, from
CodeRabbit, the code quality bots and people alike, so that nothing lands
with an ignored comment.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **One skill, one script**: `kvb-git-pr-merge` with
   `scripts/merge_gate.py <repo> <pr>`; exit 0 only when every required
   check on the head commit is green, every review thread is resolved, and
   every top-level comment and review body from CodeRabbit, code scanning
   and code quality bots and people has a reply after it from the PR's
   side. Otherwise exit 1 and one line per open item (author, link,
   first line). Rejected: a check in each caller (drifts), GitHub's branch
   protection alone (does not see unanswered top-level comments).
   Amended (operator pick 2026-12-09, card `6b04a10ccacbbef4`): a reply
   answers an item only when it links it (its URL or `#anchor`) or quotes
   one of its lines in a `>` quote line; a post starting with `🤖 Agent` answers
   nothing. Evidence: the gate printed green on package-manager PR 29 and
   30 while two CodeRabbit review-body items each were never answered,
   because any later post counted. Rejected: any later side post (an
   unrelated comment closed every review).
2. **Answer before merge**: an open item gets the `kvb-ci-observe-comments`
   verdict flow of 207 (fix and link the commit, or reply why not, or an
   issue for out-of-scope), then the gate runs again.
3. **Merge stays the operator's**: the skill ends in a Merge card (207) or
   an operator row; no agent merges. Rejected: `gh pr merge --auto`.
4. **Used everywhere a pull request merges**: the Merge card of 207,
   `kvb-org-unify` step 4, `kvb-git-update-branches`, `kvb-git-issue-close`
   and the hotfix merge rows; the pre-bash hook refuses `operator.py add`
   of a `gh pr merge` command while the gate fails, as it does for push
   rows without a review stamp.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🚦 A · Gate"]
        A1["🔎 merge_gate.py: checks, threads, answered comments"] --> A2{"🧪 Unit and integration green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🔗 B · Callers"]
        B1["🧩 skill text of every caller, 🪝 hook on merge rows"] --> B2{"🧪 Hook tests green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Gate

- [x] A pending or failed required check makes the gate exit 1 naming it.
- [x] An unresolved review thread makes it exit 1 with its link.
- [x] A top-level comment or review body without a later reply from the
      PR's side makes it exit 1, for CodeRabbit, a code quality bot and a
      person alike.
- [x] All green and answered: exit 0.
- [x] A later side post that neither links nor quotes the item leaves it
      open; one with its URL, its `#anchor` or a `>` quote of one of its
      lines answers it (`test_only_a_later_side_post_that_links_or_quotes_the_item_answers_it`).

### Callers

- [x] The skills of decision 4 run the gate before their merge step.
- [x] `operator.py add` with `gh pr merge` is refused while the gate
      fails, and accepted once it passes.

### Tests

- Unit:
  - [x] `tests/test_merge_gate.py`: each open item kind over fixture API
        answers, and the all-green case.
- Integration:
  - [x] `tests/test_hooks.py`: the merge row refused and then accepted.
- E2E:
  - n/a: the gate is a CLI; the Merge card's E2E belongs to 207.
