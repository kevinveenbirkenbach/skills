# 208 - Tend Issues

## User Story

As the operator, I want an agent to check every new issue for validity and
either answer, close or solve it, so that issues neither pile up nor wait
for me to triage them.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Skill**: `kvb-ci-tend-issues`, routed by `kvb-ci-tend`, woken by the
   tend trigger (206).
2. **Validity check** per new issue: duplicate, reproducible, in the
   repository's scope.
3. **Outcome**, each with its reason in a comment:
   - **duplicate**: link the original, close;
   - **not reproducible or out of scope**: comment with the evidence,
     label, close;
   - **valid**: label, then the `kvb-git-issue-solve` skill fixes it in a
     sidetree and opens a pull request, which `kvb-ci-tend-prs` (207)
     tends.
4. **Closing is the agent's**, with evidence in the comment. Rejected:
   a card per close (slows the operator for reversible steps).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗂️ A · Triage"]
        A1["🔍 Duplicate, reproducible, in scope; comment, label, close or solve"] --> A2{"🧪 Unit and integration green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Triage

- [x] Every new issue gets one comment holding its outcome and evidence.
- [x] A duplicate is closed with the original's link.
- [x] A valid issue gets a pull request through `kvb-git-issue-solve` that
      names it with `Closes #<n>`.

### Tests

- Unit:
  - [x] `tests/test_tend_issues.py`: outcome routing per class, ack per
        fingerprint; negative controls.
- Integration:
  - [x] `tests/test_tend_issues_flow.py`: a fake GitHub issue reaches its
        comment, label and close or pull request.
- E2E: n/a: no hub view changes; the trigger's card is covered by 206.
