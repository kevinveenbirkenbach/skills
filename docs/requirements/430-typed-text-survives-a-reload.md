# 430 - Typed Text Survives a Reload

## User Story

I am writing a long reason on a card when my browser crashes. I open the hub
again and the card is still there, with every word I wrote. I finish the
sentence and send it.

As the operator, I want everything I typed or picked and did not send yet to
come back after a reload, a browser crash or an expired sign-in, so that a
hanging or restarted hub never costs me my words.

## Decisions (operator order of 2026-12-22, message `715e3e97ec2e9b71`; do not re-litigate)

1. **Kept in this browser**: the comment and reject reason, saved and open
   line comments, "Other" answers, picked options and the open composer text
   are kept in the browser's storage under one key. Of several composers
   of a tab the one changed last is kept, and the first composer opened
   after the reload shows it. Each open tab keeps its own message; what a
   closed tab left unsent goes to the next new tab, and so does the message
   kept before the tabs were told apart. This replaces the point
   "drafts in browser storage (not needed now)" that decision 1 of
   [121](121-match-comment-drafts.md) rejected. Nothing of it goes to the
   hub or into a log.
2. **Text belongs to the card**: it stays when the card comes back in a new
   version. A comment on a line the new version no longer shows stands at
   the top of the card, with its file and line.
3. **A pick belongs to the exact version**: a decision, a ticked option or a
   chosen "Other" returns only on the version it was made on. On changed
   content the operator decides again.
4. **Restoring sends nothing**: a restored decision waits on the release
   card like a fresh one, and only the operator's signature sends it. Once
   another tab sent it or took it back, it goes here too, so no feedback is
   sent twice.
5. **Saved while typing**: at most twice a second, and once more when the
   page goes away.
6. **Bounded**: the newest 100 entries, at most one million characters
   together, 30 days. The text of a sent card goes at once, that of a card
   that left the deck an hour later, so a card missing for a moment loses
   nothing.
7. **Sign-out clears it**: an explicit sign-out removes all of it, an
   expired sign-in does not.
8. **Cancel discards, closing does not**: Cancel in a sheet drops its text.
   ✕, Esc and a click beside the sheet keep it for the next opening.
9. **Without storage** the page works as before and says once that text is
   not kept.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2["✅ Operator order 715e3e97"]
    end
    P2 --> A1
    subgraph A["🛠️ A · One draft store in the page"]
        A1["⌨️ Text or pick changes"] --> A2["💾 Saved at most twice a second and on leaving"]
        A2 --> A3{"📤 Card sent, cancelled or gone?"}
        A3 -- "yes" --> A4["🗑️ Entry removed"]
        A3 -- "no" --> A5["🔄 Reload, crash or expired sign-in"]
        A5 --> A6{"🔖 Same version of the card?"}
        A6 -- "yes" --> A7["↩️ Text and picks come back"]
        A6 -- "no" --> A8["↩️ Only the text comes back"]
    end
    A7 --> B1
    A8 --> B1
    B1{"🧪 Unit + E2E green?"} -- "🔴 no: fix" --> A1
    B1 -- "🟢 yes" --> D1["🏁 Review, commit card, hand-over"]
```

## Acceptance Criteria

### After a reload

- [x] A typed reject reason, a saved line comment, an open line comment, an
      "Other" answer and the composer text are there again (E2E).
- [x] A picked option and an accepted commit count as decided again, and no
      typed word was sent to the hub (E2E).

- [x] Only the first composer takes the text back, every other one keeps its
      own (node, E2E).

### New version of a card

- [x] The reject reason, both comments and the "Other" text stay; the
      decision and the choice of "Other" are gone (E2E).
- [x] A comment whose file the new version no longer shows stands at the top
      of the card with its place (E2E).

### Cleaning up

- [x] After the release nothing of the sent cards is left in the browser,
      and other unsent text stays (E2E).
- [x] An explicit sign-out leaves nothing, also of text typed right after
      it (node).
- [x] An expired sign-in keeps the text: no code but the sign-out clears it
      (`tests/test_hub_drafts.py`
      `test_an_expired_sign_in_leaves_for_the_sign_in_page_and_keeps_the_text`).
- [x] Count, total size and age are bounded, and one oversized entry does
      not push out the others (node).
- [x] The text of a card that left the deck goes an hour later; a card that
      comes back before keeps it (node).

### Failing softly

- [x] A full or blocked browser store shows one notice and typing goes on
      (node).
- [x] Two open tabs keep each other's text, each its own message, and
      sending one leaves the other (node, negative control).
- [x] The message of a closed tab comes back in a new one, and the one kept
      before the update comes back once (node, negative control).
- [x] A stored entry of another shape is dropped alone and the page starts
      (node, negative control).
- [x] A restored reject is no longer offered once another tab sent it; one
      taken in this tab stays (node, negative control).

### Tests

- Unit: `tests/test_hub_drafts.py` runs the store and the page module in
  node.
- Integration: n/a: the text never leaves the page.
- E2E: `tests/e2e/test_match_typed_text_e2e.py`, Chromium at 1366.
