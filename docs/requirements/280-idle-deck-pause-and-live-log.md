# 280 - Idle Deck Pause and Live Log

## User Story

As the operator, I want to pause the Match deck while it rotates through
cards that need nothing from me, and to flip a running card to see its live
output, so that I can inspect and debug running rows without the deck
moving on under me.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: operator message 2026-12-07. While no card needs action,
   `idleDeck()` holds and `shuffleCycle()` moves the front card on every
   `SHUFFLE_REST_MS` (`page-match.js`). Later is then greyed or skips a card
   that needs nothing. The release stamp of req 230 (`releaseStamp()`, class
   `match-release-stamp`) sits in the card's bottom right corner.
2. **Later becomes Pause and Play**: while the deck idles, the Later slot
   shows `⏸`. A click (or `Q`) stops the rotation on the front card and the
   slot shows `▶`; `▶` resumes. A card that needs action ends idle mode:
   Later returns and the pause is cleared. Under reduced motion the deck does
   not rotate, so the slot stays Later. Rejected:
   - `⏹` cancel row in the Later slot, where one mis-click kills a gate;
   - Pause plus a cancel button in the reject slot.
3. **Countdown as a fill**: the `⏸` button's circle fills from the bottom
   with a colour only slightly off its own. It is empty when a card has just
   come to the front and full when the next card follows. Paused, the fill
   freezes; `▶` restarts it from empty. Rejected: a separate ring, a header
   chip, the corner symbol as the toggle.
4. **Corner stamp goes**: the release stamp leaves the bottom right corner.
   The released row's state shows in the action row as the state pill of
   req 273, in the accept slot. It is not clickable, and Runs keeps the
   moving hourglass.
5. **Flip to the live log**: a click on the front card's body, while it holds
   a released row, flips it to its back:
   - the row's job output, the last 40 lines of `job["output"]` from
     `/api/runner/jobs`, following live, ANSI stripped, credentials masked
     by the hub's existing mask;
   - exit status and duration;
   - a link to the full log;
   - a `⏹ Cancel row` button that needs the passkey.

   Flipped, the rotation pauses; a click or `Esc` flips it back and keeps the
   pause until `▶`. Rejected: a side sheet, jumping to the Tasks tab.
6. **Order**: hub line, right after 273, which it builds on.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the operator's brainstorm"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⏯️ A · Pause and countdown"]
        A1["⏸ Later slot turns Pause/Play in idle mode"] --> A2["🌗 subtle fill as countdown"]
        A2 --> A3["🧹 corner stamp into the 273 state pill"]
        A3 --> A4{"🧪 Unit + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🔄 B · Live log"]
        B1["🃏 card flips to its job output"] --> B2["⏹ signed cancel on the back"]
        B2 --> B3{"🧪 Unit + E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Pause and Play

- [x] In an idle deck the Later slot shows `⏸`; a click or `Q` keeps the
      same front card for `3 × SHUFFLE_REST_MS`, and the slot shows `▶`.
- [x] `▶` moves the deck on again after `SHUFFLE_REST_MS`.
- [x] A new card that needs action brings Later back and clears the pause.
- [x] Under `prefers-reduced-motion` the slot shows Later.

### Countdown

- [x] The `⏸` fill is 0 % right after a new front card and about 100 % at
      the next step; paused, two reads 1 s apart give the same fill.
- [x] The fill colour differs from the button's own by at most 10 % in
      lightness.

### Corner stamp

- [x] No `.match-release-stamp` sits in the card corner; the released row's
      state shows as the 273 state pill in the accept slot.

### Live log

- [x] A click on a running card's body flips it and shows its job output's
      last lines; new output appears within one poll.
- [x] `Esc` flips it back; the deck stays paused until `▶`.
- [x] `⏹ Cancel row` without a passkey signature changes nothing.
- [x] A token in the job output shows masked on the back.

### Tests

- Unit:
  - [x] the slot state per deck (idle, paused, action, reduced motion);
        negative control: today's slot shows Later in an idle deck.
  - [x] fill fraction by elapsed time, frozen while paused.
- Integration:
  - [x] the back's output follows a fake job's growing output and masks a
        token.
- E2E:
  - [x] Chromium at 1920 and 390 px: pause, resume, flip, flip back,
        corner without stamp; screenshots for the operator feedback.
