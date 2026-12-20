# 414 - Multi-select decision cards

## User Story

As the operator, I want an agent's decision card with independent yes/no
items to show checkboxes, so that I tick several items in one signature
instead of typing "2,3,4" as free text.

## Decisions (operator-confirmed 2026-12-19; do not re-litigate)

1. **Reuse the hook's multi form.** Hooked decisions (`asking.question`)
   already carry `multi` and `choosing.picks()` already accepts labels
   joined by `PICKED`; the agent path gets the same field, no second
   answer format. Rejected: a new card kind (two code paths for one form).
2. **Opt-in per card.** `decision_request` takes an optional `multi`
   (default false); an existing call keeps its single-choice card.
   Rejected: guessing multi from the options (an agent's intent is not
   visible in labels).
3. **One signature runs every picked row.** In a multi card each picked
   option's bound row (383) is handed over under the one pick signature,
   in option order; an unpicked option's row never runs. Rejected: one
   signature per row (the operator asked for one step).
4. **Recommended may name several.** For a multi card `recommended` is a
   `PICKED`-joined label list in option order, or empty.
5. **Other stays.** The free-text Other answer stays available on a multi
   card and binds no row.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Hub"]
        A1["🧩 decision_request multi + recommended list"] --> A2["🔗 bound_rows for every picked label"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🖥️ B · Card"]
        B1["☑️ Checkbox card for agent decisions"] --> B2{"🧪 e2e green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit card, install card"]
```

## Acceptance Criteria

### Hub

- [x] `decision_request` accepts an optional boolean `multi`; a non-boolean
      is refused with "multi must be true or false".
- [x] Without `multi` a card behaves exactly as before (existing
      decision_request tests pass unchanged).
- [x] A multi card's `recommended` accepts a `PICKED`-joined list of option
      labels in option order and refuses any other list.
- [x] A signed pick of labels A and C on a multi card with bound rows on A,
      B and C hands over exactly the rows of A and C, in that order, under
      the one pick signature; B's row is never added.
- [x] `decision_wait` returns `choice` as the `PICKED`-joined list and
      `answer` naming every picked label.
- [x] `operator_message` verifies the multi answer text byte for byte.
- [x] The MCP tool schema of `decision_request` lists `multi` with its
      description.

### Card

- [x] An agent's multi card renders one checkbox per option plus Other;
      the sign button stays disabled until at least one box is ticked or
      Other holds text.
- [x] Each bound row's command and directory show beside its checkbox, as
      on a single-choice card.

### Skills

- [x] `kvb-think-choice` step 3 (Orchestrator) tells agents to send
      independent yes/no items of one kind as one `multi: true` card.

### Tests

- Unit: decision_request multi validation, recommended list, bound rows
  of picked labels only, order, Other binds none, single-choice
  regression.
- Integration: hub pick of a multi card with two bound rows adds and runs
  both rows from one signature (test hub, fake runner).
- E2E: Playwright on a multi card: tick two boxes, sign, both rows appear
  in the operator queue; screenshot for the feedback checkpoint.
