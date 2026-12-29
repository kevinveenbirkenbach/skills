# 172 - Expired Approvals and Failed Rows

## User Story

As the operator, I want a commit row's approval to last as long as a review
approval, to be warned before a row runs on an expired one, and to keep
seeing a row that failed, so that a row never fails silently and disappears.

## Decisions (operator-confirmed 2026-12-02; do not re-litigate)

1. **Lifetime**: an operator row whose command runs `approval.py verify`
   counts as review-like in `signing.lifetime`; a batch of reviews plus such
   rows lives REVIEW_LIFETIME (2 h). Rejected: keeping 15 min (card 82's
   first row died at 08:40 on an approval from 08:24).
2. **Bulk split**: a bulk approval that mixes review-like items with others
   (asks, decisions, rules, plain rows) is signed as two approvals, one per
   lifetime, so reviews keep 2 h and the rest 15 min. Rejected: showing the
   expiry only; a new signed payload version with an issue time.
3. **Pre-run check**: `operator.py run` and the hub card read the linked
   review's proof `expires`. An expired approval is skipped with "approval
   expired: re-approve review <id> in the hub" and the row stays open; the
   card shows an APPROVAL EXPIRED stamp, and the hub lets the operator
   approve an approved review again once its proof has expired.
4. **Failed rows stay listed**: a row whose run failed stays in
   `operator.py list` and on the hub as FAILED with why and where until it
   is re-added, done or dismissed. Rejected: only the failure call to the A
   holders, which already goes out (Stage 2.0 got it at 08:40:48, the
   operator saw nothing).
5. **Out of scope**: creating the commit row at the approval click and
   keeping the approved card until its row ran is requirement 173.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⏱️ A · Lifetime"]
        A1["🧩 commit rows review-like; bulk split by lifetime"] --> A2{"🧪 Unit green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🚫 B · Expired approvals"]
        B1["🧩 unapproved() reads expires; APPROVAL EXPIRED stamp; re-approve"] --> B2{"🧪 Unit and integration green?"}
        B2 -- "🔴 no: fix" --> B1
    end
    B2 -- "🟢 yes" --> C1
    subgraph C["📌 C · Failed rows"]
        C1["🧩 failed rows listed and carded as FAILED"] --> C2{"🧪 Unit green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback with screenshots?"}
        CF -- "✏️ changes" --> A1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Lifetime

- [x] `signing.lifetime([review, commit row])` is REVIEW_LIFETIME;
      `[review, plain row]` stays LIFETIME.
- [x] `verifier.check` accepts a 2 h approval for a commit-row item.
- [x] A bulk approval of a review and an ask yields two signed approvals:
      the review's expires about 2 h ahead, the ask's about 15 min.

### Expired approvals

- [x] `unapproved()` reports an approved review whose proof has expired;
      `operator.py run` skips the row with the re-approve reason and keeps
      it open.
- [x] `inbox.linked` gives status `expired`; the card shows the APPROVAL
      EXPIRED stamp.
- [x] Approving an approved review with an expired proof replaces the proof;
      one with a live proof is still refused.
- [x] A row whose approval ran out while it waited for a place calls its
      owner once with the reason, stays open, and its card says so:
      `tests/test_hub_row_refusals.py`.

### Failed rows

- [x] After `operator.py failed`, `operator.py list` shows the row as
      FAILED with why and where; the hub card shows the FAILED stamp.
- [x] `operator.py add` with the same slug, `done` or a dismiss clears it.

### Tests

- Unit:
  - [x] Lifetime and bulk split cases in the signing tests.
  - [x] test_operator: expired skip, failed row listed and cleared.
  - [x] test_hub_match: APPROVAL EXPIRED and FAILED stamps.
- Integration:
  - [x] Hub re-approval of an approved review with an expired proof.
- E2E:
  - n/a: the stamps reuse the card path of 170, which its E2E covers.
