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
5. **The lock blocks nobody who may merge** (agent decision 2026-12-23,
   Skills, Security 2.0 and Walle Support): since the default branches
   accept only the operator's login (436), GitHub answers `BLOCKED` to
   every agent, also for a finished pull request. The gate reads the rules
   of the base branch and passes `BLOCKED` only when that lock alone
   blocks; a rule, a wish or an app it does not know keeps it closed, and
   so does everything the word `BLOCKED` hides: a conflict, a draft, a
   review that asks for changes, a check that is not green, a branch that
   has to be current and is not. Rejected: accepting the line
   `merge blocked` in every row script (each copy drifts).
6. **A run that never started is no green**: such a run leaves no check, so
   the gate also reads the workflow runs of the head commit. The newest run
   of every workflow that was not skipped must have ended well and one
   started by a pull request, a push or by hand must have passed. Evidence:
   walle PR 35 was `CLEAN` on 2026-12-23 while its only run was a
   `startup_failure`.
7. **Every merge row is bound to the gated commit**: the operator's login
   passes every rule, with `--admin` or without, so each row names the head in
   `--match-head-commit`. `merge_row.py` reads the row word by word as `gh`
   does, also inside `bash -c`; every merge of a row is gated, and what it
   cannot read is refused. Known limit: a script file is not read, it asks the
   gate itself.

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
- [x] `BLOCKED` passes when only the lock of 436 blocks, and stays open for
      any other rule GitHub does not already check at the push, a foreign app
      behind a required check, a branch behind its base where a rule wants it
      current, and for each hidden reason, which is named (`TestFacts`).
- [x] A run that never started, has no job yet or was cancelled is named, also
      behind a later skipped one; a head without a passed run is named where
      pull requests ran workflows in the last 30 days (`TestFacts`).

### Callers

- [x] The skills of decision 4 run the gate before their merge step.
- [x] `operator.py add` with `gh pr merge` is refused while the gate
      fails, and accepted once it passes.
- [x] A merge row is refused without the gated head commit, the second merge of
      a row is gated too, and a gate that fails to read refuses (`TestRow`).
- [x] A merge is found however it is written, and one that cannot be read is
      refused (`tests/test_merge_row.py`).
- [x] The Merge card of 207 writes its row with the gated head commit, and with
      `--admin` only where the lock blocks (`tests/test_tend_prs.py`).

### Tests

- Unit:
  - [x] `tests/test_merge_gate.py`: each open item kind over fixture API
        answers, and the all-green case.
- Integration:
  - [x] `tests/test_hooks.py`: the merge row refused and then accepted.
- E2E:
  - n/a: the gate is a CLI; the Merge card's E2E belongs to 207.
