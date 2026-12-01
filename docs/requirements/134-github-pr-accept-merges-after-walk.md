# 134 - GitHub PR Accept Merges After the Walk

## User Story

As the operator, I want green on a GitHub PR card to approve and merge it
once I walked every file in the micro view, so that one swipe finishes a PR I
reviewed in full.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Walked**: a PR is walked when focus mode (req 123) holds a verdict for
   every file the card lists; a PR without listed files is never walked.
2. **Green after the walk**: one passkey signs a batch of two items, approve
   (with the micro view's line comments) and then merge with the repository's
   default method. The host confirms the merge (req 126 decision 7) and
   refuses it when the head moved or a check turned red. Rejected: merge only
   (no review on record).
3. **Green before the walk**: approve only, as today; the Merge button stays
   as it is. Rejected: merge anyway; green disabled.
4. **Merge blocked**: when `GitHubActions.mergeProblem()` names a reason
   (draft, red checks, no sampled head), green after the walk sends the
   approve alone and a toast says why the merge waits.
5. **Red**: request changes, the sheet prefilled with the flagged files and
   the line comments, as today (`githubReject`). Rejected: comment only.
6. **Words**: the green button and its title read "Approve + merge" when the
   batch applies, "Approve" otherwise; the swipe stamp follows.
7. **Flags hold the merge** (agent decision 2026-11-30, open for operator
   feedback): a walked PR with a file flagged in focus mode sends the approve
   alone, and the toast names the flagged count. Rejected: merging past the
   operator's own flag.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["✅ A · Accept"]
        A1["🔎 walked(card) from the focus verdicts"] --> A2["🧩 Green: approve + merge batch, else approve"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Accept

- [ ] `GitHubActions.acceptItems(card, walked, marks)` returns
      `[approve, merge]` for a walked PR without a merge problem, `[approve]`
      for an unwalked PR, and `[approve]` plus the problem for a walked draft
      or a PR with red checks.
- [ ] Green on a walked PR asks the passkey once and POSTs one
      `/api/github/actions` batch of two items in that order.
- [ ] The runner runs approve, then merge, and the merge waits for the host
      confirmation; a refused merge leaves the approve done.
- [ ] Green's label and title read "Approve + merge" on a walked PR and
      "Approve" on an unwalked one.
- [ ] A walked PR with one flagged file gets `[approve]` and the toast
      "1 flagged file: the merge waits until no file is flagged.".

### Reject

- [ ] Red on a PR opens the request-changes sheet prefilled with the flagged
      files, unchanged from today.

### Tests

- Unit:
  - [ ] `acceptItems` cases above, run in node.
  - [ ] The runner runs an approve + merge batch in order and stops at a
        refused merge confirmation.
- Integration:
  - [ ] The hub accepts an approve + merge batch signed by one passkey and
        refuses a batch whose merge names another head.
- E2E:
  - [ ] A Match spec walks every file of a fixture PR in focus mode, presses
        green, signs once and finds jobs `approve` and `merge` for that PR;
        an unwalked PR gets `approve` alone (1366 and 390).
