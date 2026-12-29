# 386 - Release Title Reopens Its Card

## User Story

As the operator, I want a click on a card title in the Release overview to
take me straight back to that card in the Match deck, so that I can look at
it again and decide it anew with the keys I already use, without undoing
every later step.

## Decisions (operator-confirmed 2026-12-16; do not re-litigate)

1. **Title click jumps to the card** (operator chat 2026-12-16): every row
   title in the Release overview is a button; a click (or Enter on the
   focused title) closes the overview and shows that card as the front card
   of the deck.
2. **The deck keys work as on any card**: on the reopened card, D accepts,
   A rejects, W, S and Q do what they do on every other front card. No key
   behaves differently because the card came from the overview.
3. **Reopening withdraws the earlier verdict** (agent pick, restrictive):
   the card leaves the Release overview while it is open again, exactly as
   the row's undo button does today; it comes back with whatever new verdict
   the operator gives. Rejected: keeping the old verdict until a new one is
   given (a card could then be released with a verdict the operator went
   back to reconsider).
4. **Only that card moves**: every other decided card keeps its verdict and
   its place in the overview. Rejected: Backspace-style undo back to that
   card (it would undo every later decision too).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🖱️ A · Title reopens the card"]
        A1["🔗 Title button: withdraw verdict, card to front, overview closes"] --> A2{"🧪 Unit + E2E green, negative control red on base?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit card, install from local"]
```

## Acceptance Criteria

### Reopen

- [x] Every row title in the Release overview is a `button` with an
      accessible name that names the card and says it reopens it (E2E).
      (`tests/e2e/test_release_row_pill_e2e.py`, `TestReleaseReopen`)
- [x] A click on a row title closes the overview and the deck's front card
      is that card (E2E, card id compared).
- [x] Enter on a focused row title does the same as a click (E2E).
- [x] After the reopen, the card is no longer listed in the overview and no
      other row changed its verdict or order (E2E).

### Keys on the reopened card

- [x] D on the reopened card accepts it; it is listed again in the overview
      with Accept (E2E).
- [x] A on the reopened card rejects it; it is listed again with its reject
      verdict (E2E).
- [x] Q on the reopened card sends it to the back of the deck undecided; it
      is not listed in the overview (E2E).
- [x] W and S on the reopened card do what they do on any front card (E2E,
      same outcome as on a card that never left the deck).
      (`tests/e2e/test_release_row_pill_e2e.py`, `TestReleaseReopen`)

### Tests

- Unit: the state change of a reopen (verdict withdrawn, card first, other
  verdicts untouched) through the node probe; a negative control proving it
  fails on the base code.
- Integration: n/a: no server change; verdicts stay client state until the
  release signature.
- E2E: one Chromium spec covering the Reopen and Keys criteria, with
  screenshots of the overview and the reopened card for the operator's
  feedback checkpoint.
