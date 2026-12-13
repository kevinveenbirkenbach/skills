# 181 - Review Waivers Signed Alone

## User Story

As the operator, I want every review waiver to be signed on its own, so that a
bulk grant never waives a review by accident.

## Decisions (operator-confirmed 2026-12-02; do not re-litigate)

1. **Waiver mark**: a decision whose question starts with the waiver text of
   `review_stamp.question()` carries `waiver: true` in the inbox
   (`inbox.decision_item`).
2. **Never green**: a waiver is never green, so Grant all green skips it.
3. **Out of every selection**: `selectable()` and the batch bar leave a
   waiver out in every grant mode; it is signed alone from its own card.

## Approach

```mermaid
flowchart TD
    subgraph A["🛠️ A · Implementation (done 9ff96e0)"]
        A1["🏷️ waiver flag in the inbox"] --> A2["🚫 not green, not selectable"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> D1["🏁 Committed 9ff96e0, installed 467eae0"]
```

## Acceptance Criteria

### Inbox

- [x] A decision with the waiver question has `waiver: true` and `green: false` (`inbox.decision_item`).
- [x] `selectable()` in `page-dom.js` returns false for a waiver.

### Tests

- [x] Unit: the waiver tests of commit 9ff96e0 pass.
- [x] Integration: n/a: the flag is computed in one function; the unit test covers the inbox snapshot.
- [ ] E2E: the full E2E of the next release cut runs green with the waiver card shown alone.
