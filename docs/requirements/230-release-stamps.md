# 230 - Release Stamps

## User Story

As the operator, I want the release card to show only while it needs me and
the deck to rotate on with a stamp per released card, so that I keep deciding
while signed work runs.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Cards rotate on, stamps show status** (card d45bf165632a7444): the
   release card shows only while something needs the operator (the key, a
   pick); after the signature it leaves at once and the deck rotates again
   as before. Each released card carries a stamp that walks ✍️ Signing,
   ⏳ Running, ✅ Done or ❌ Exit N, visible in the rotation and the peek
   row until it settles; then the card fades. Rejected: a status pill, the
   status only in Stream.
2. **States from 204**: the stamp follows `releasestates.js`; the turning
   key of 222 belongs to the release card while it waits for the key.
3. A failed card (❌) stays until the operator dismisses it.
4. **One row per card** (operator 2026-12-04, screenshot): a release never
   adds a second row; the card's own row changes its state in place
   (Accept → 🔑 Waits for the key → ✍️ → ⏳ → ✅ or ❌). Today
   `releaseCard()` in `orchestrator/templates/page-match.js` draws the
   released rows (`releasedRows()`) and the still decided rows
   (`decided(cards)`) as two lists, and a released card stays in both until
   its signature.
5. **Short linger, then rotate** (operator 2026-12-04, refines decision 1):
   once nothing on the release card needs the operator any more, it stays
   1 to 2 seconds (`RELEASE_KEPT`, today 5000 ms) and the deck rotates on
   to the next card; running jobs do not hold it.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm + cards"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["🔖 A · Stamps"]
        A1["🃏 Release card leaves after the signature"] --> A2["🔖 Stamp per released card, deck rotates"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] After the passkey answers, the release card stays 1 to 2 seconds and
      the next open card is in front within 2.5 seconds (`page-match.js`
      RELEASE_KEPT, settleRelease, releasedRows; the linger is unit-proven
      in `tests/test_hub_release_stamps.py`; the 2.5 seconds run after the
      install).
- [x] Each card has exactly one row on the release card before, during and
      after its release; its state pill changes in place (`releasestates.js`
      rowsByCard, `page-match.js` releaseCard, releaseMatch;
      `tests/test_hub_release_stamps.py` with a negative control).
- [x] Each released card shows a stamp ✍️, ⏳, ✅ or ❌ with its text in the
      tooltip; done cards fade, failed ones stay until dismissed
      (`releasestates.js` stamp, `page-match.js` releaseStamp, releasedPeek,
      peekTab, drawMatch, releasedRows RELEASE_FADE, `style-match.css`
      .match-release-stamp, .match-peek-released).
- [x] The release card never shows while nothing needs the operator
      (`releasestates.js` cardShows, `page-match.js` drawMatch, deckOrder;
      `tests/test_hub_release_stamps.py` with a negative control).

### Tests

- Unit:
  - [x] the stamp per job state and the "needs the operator" rule, with a
        negative control (a fully signed batch keeps no release card)
        (`tests/test_hub_release_stamps.py`).
  - [x] one row per card id across released and decided rows, with a
        negative control (the two-list render is found)
        (`tests/test_hub_release_stamps.py`).
- Integration:
  - n/a: the job states already reach the page.
- E2E:
  - [x] Chromium: release three cards, the release card leaves after the
        key, stamps walk to ✅, a failing command keeps ❌
        (`tests/e2e/test_release_stamps_e2e.py`; runs after the install).
  - [x] Chromium: one row per card while the 204 states walk
        (`tests/e2e/test_release_card_states_e2e.py`; runs after the
        install).
