# 132 - Comment Cloud and History

## User Story

As the operator, I want my earlier review answers as a tag cloud sized by
use, and a quick pick of my latest answers in every comment field, so that
I answer a card with one or two clicks instead of typing.

## Decisions (operator-confirmed 2026-11-29; do not re-litigate)

1. **Weight**: each stored answer carries a use count and its last use; its
   weight is the count decayed by recency with a half-life of 14 days. The
   cloud shows whole answers as chips in four size steps, the heaviest
   largest. Rejected: frequency only; recency only; a word cloud of single
   words (an answer is a sentence).
2. **Click**: a chip fills an empty field and appends on a new line to a
   field that holds text; the text stays editable and nothing is sent.
   Rejected: a chip that always replaces.
3. **Space**: the cloud shows the 30 heaviest answers, centred over the full
   width of the dialog, at most about 40 % of its height and scrolling
   beyond; a chip text longer than 60 characters is cut with an ellipsis and
   shown whole in its tooltip; right-click on a chip offers `Forget`. The
   store keeps up to 200 answers per browser, the lightest dropped first.
   Rejected: every answer filling the free space; a compact top 12.
4. **History**: every comment field (the Reject dialog, line and file
   comments, Match feedback) gets the composer history of 131: 🕘 in the
   field foot next to 📎 and 🎙, `↑` and `↓` in an empty field, `Ctrl+R`
   while the field is focused, newest first, picking fills the field.
   Rejected: the Reject dialog only; a separate Recent button under the
   cloud.
5. **One store**: the Reject dialog, line and file comments and Match
   feedback read and write the same answer store, which replaces the five
   last comments (`COMMENTS_KEPT`); the five kept today carry over with a
   count of one.
6. **Calm design**: chips keep the existing chip style with no animation;
   the sizes differ in font size only, with one line height per row.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["☁️ A · Cloud and history"]
        A1["💾 Answer store with count and last use"] --> A2["☁️ Cloud with four sizes, Forget"]
        A2 --> A3["🕘 History in every comment field"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Store

- [x] Sending the same answer three times raises its count to three and
      makes it the largest chip next to answers used once.
- [x] An answer used five times 60 days ago weighs less than one used twice
      today.
- [x] The store holds at most 200 answers; the five comments kept before
      appear in the cloud after the update.

### Cloud

- [ ] ~~The Reject dialog shows up to 30 chips in four sizes across its full
      width, scrolling beyond about 40 % of its height, at 1366 and 390 px.~~
      superseded by 236 (operator pick 2026-12-09)
- [x] A click on a chip fills an empty field; a second chip appends on a
      new line; nothing is sent.
- [x] A chip text over 60 characters ends in an ellipsis and its tooltip
      holds the whole text; `Forget` removes it from the cloud and the
      history.

### History

- [x] In the Reject dialog, a line comment and Match feedback, 🕘 and
      `Ctrl+R` open the history, `↑` in an empty field recalls the newest
      answer, and a pick fills the field without sending.

### Tests

- Unit:
  - [x] Weight and decay, store bound and carry-over, size steps, chip
        click fill and append, Forget, history in each field (node).
- Integration:
  - n/a: no server change; the store lives in the browser.
- E2E:
  - [ ] ~~A Match spec rejects three cards with repeated answers, checks the
        chip sizes, appends two chips, forgets one and recalls the newest
        by `↑` and 🕘, at 1366 and 390 px.~~ superseded by 236 (operator pick
        2026-12-09)
