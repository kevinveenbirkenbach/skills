# 117 - Accept Sends the Picked Choices

## User Story

As the operator, I want Accept on a multi-choice decision card to send the
options I toggled, so that one click answers the card instead of Send and
then Accept.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **No separate Send**: the green Send button below the options of a
   multi-choice decision card goes; Accept (the button, a swipe right or
   D) sends the toggled options.
2. **Nothing picked, no accept**: with no option toggled, Accept is
   disabled with the tooltip `Pick at least one option`; a swipe right and
   D do nothing.
3. **Other keeps its Send**: the Other field keeps its own Send button,
   now green (primary), so a typed answer goes out with one click.
4. **Reject and Later** stay as they are.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["☑️ A · Choice card"]
        A1["✅ Accept sends the toggled options"] --> A2["🟢 Green Send for Other"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Card

- [x] A multi-choice decision card shows no Send button below its
      options.
- [x] Accept with two options toggled sends exactly those two.
- [x] With no option toggled, Accept is disabled with its tooltip, and a
      swipe right and D do nothing.
- [x] The Send button of the Other field is green and sends the typed
      text.

### Tests

- Unit:
  - [x] Accept's payload and its disabled state (node).
- Integration:
  - n/a: the answer endpoint stays as it is.
- E2E:
  - [ ] `tests/e2e/test_question_multi_e2e.py` toggles two options,
        accepts, and checks the empty case and the green Other send.
