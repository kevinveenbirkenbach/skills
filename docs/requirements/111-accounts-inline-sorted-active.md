# 111 - Accounts Inline, Sorted and Active

## User Story

As the operator, I want to edit accounts in place, see which are active,
and find them ordered so that I use them up one after another, so that no
credit runs out unused and no dialog slows me down.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **Inline per cell**: a click or Enter on a cell edits it in place with
   the fitting input (date picker, weekday and time, yes/no toggle); Enter
   or leaving the cell saves, Esc discards, an error shows at the cell. The
   pencil and the edit dialog go; `+` adds an empty row in place.
   Rejected: a row edit mode with Save and Discard.
2. **Computed Active column**: header and icon only, never stored:
   ✓ active; ⏳ exhausted at 99 % used or more until the next reset;
   ✗ inactive when the resubscribe date has passed and autorenew is no.
   The tooltip names the reason. Rejected: active by date only.
3. **Default order**: the current account first; then active accounts
   under 99 % used by next reset, soonest first, so they are used up one
   after another; then exhausted ones by next reset; then inactive ones,
   greyed at the bottom and still editable, so they can be activated
   again. A click on a column head sorts by that column, a second click
   flips it, a third returns to the default order.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗂️ A · Accounts table"]
        A1["✏️ Inline cells"] --> A2["✅ Computed Active column"]
        A2 --> A3["↕️ Default order and column sort"]
        A3 --> A4{"🧪 Unit, integration and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Inline

- [ ] Enter in a cell saves it without a dialog; Esc restores the old
      value; an invalid value shows its error at the cell.
- [ ] No pencil button and no edit dialog remain; `+` adds an empty row in
      place.

### Active

- [ ] An account whose resubscribe date has passed with autorenew no
      shows ✗, greyed, in the last group; setting the date into the future
      makes it ✓ and moves it up.
- [ ] An account at 99 % used or more shows ⏳ until its next reset.
- [ ] The column head shows only its title and the icon per row; the
      tooltip names the reason.

### Order

- [ ] The default order is: current account, active under 99 % by next
      reset, exhausted by next reset, inactive.
- [ ] Column-head clicks sort ascending, descending, then back to the
      default.

### Tests

- Unit:
  - [ ] The active state and the default order over fixture accounts
        (node).
- Integration:
  - [ ] A single-field save through `/api/accounts` keeps the other
        fields.
- E2E:
  - [ ] An accounts spec edits a cell inline, checks the icons, the grey
        row and the order after reactivating it.
