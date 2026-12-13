# 165 - Match Task Header

## User Story

As the operator, I want the Match view to carry the same header as every
other task view, so that switching between task views never makes me look
for a control again.

## Decisions (operator-confirmed 2026-12-01; do not re-litigate)

1. **One header**: Match draws the Tasks bar: the view switch with Match
   pressed, the Actions menu, the count and the Filter funnel in the order
   of the other views. Rejected: Match's own title bar with a back button.
2. **Actions hold Match's tools**: Decisions and Next cards move into the
   Actions menu under "Match"; the hidden-cards button stays next to the
   count. The Home tile keeps its own head.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧭 A · Header"]
        A1["🔀 Shared view switch, Actions menu"] --> A2{"🧪 E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Header

- [x] The Match bar is `.task-bar` labelled Tasks; the view switch presses
      only Match.
- [x] `#task-actions` holds Decisions and Next cards; `#task-filter` sits in
      the bar.

### Tests

- Unit:
  - n/a: page code; the page checks parse it.
- Integration:
  - [x] `test_hub_match.py` stays green.
- E2E:
  - [x] `test_match_release_card_e2e.py`: the bar's label, pressed view,
        Actions and Filter at 390 and 1920 px.
