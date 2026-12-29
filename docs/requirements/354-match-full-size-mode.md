# 354 - Match Full-Size Mode

## User Story

As the operator, I want a Match mode that fills the whole width and height
between the top navigation and the bottom bar, with the deck and the buttons
on side rails, so that documents and diffs get the room while the view stays
clearly Match.

## Decisions (operator-confirmed 2026-12-14; do not re-litigate)

1. **Full size** (operator 2026-12-14): the card fills the full width and
   the full height between the top navigation and the bottom bar.
2. **Side rails** (card ab80230a): the deck avatars sit on a slim vertical
   rail on the left (the current card's agent largest, the rail scrolls);
   the three buttons sit on a vertical rail on the right (✓ top, ↑ middle,
   ✕ bottom), always visible. Rejected: floating controls (a pill over the
   document), split view (document two thirds, card one third).
3. **One-line head** (deck dots operator-confirmed 2026-12-15): the card
   head shrinks to one line with agent, kind and question and keeps the
   agent's gradient; the deck dots are the avatar rail of decision 2
   (297), which the mode keeps on the left, so the view stays recognisable
   as Match; choice options sit as one row of chips under it; documents
   and diffs take the rest.
4. **Switch** (key operator-confirmed 2026-12-15): a ⛶ button in the card
   head and Shift+F toggle the mode; F stays the comment key everywhere,
   and Shift+F typed into a text field toggles nothing; the browser
   remembers the mode.
5. **Keys unchanged**: every Match key keeps working in the mode.
6. **Design standard**: follows 306; files `page-match.js` and its
   stylesheet.
7. **Whole width for every bar** (operator 2026-12-17, screenshot of a
   commit card with a diff): the one-line head and every file bar of a
   diff (the file dot strip, the file path line, each file header) span
   the full width of the card between the rails. A head that ends at
   half width, or a diff that starts beside an empty column, is a bug.
8. **Superseded in part by 393** (operator 2026-12-17): the ⛶ toggle of
   decision 4 is now one size button that cycles Normal, Wide and Full,
   also on Shift+F. Choice options are no longer a row of chips under the
   head (decision 3), but the same stacked list as at normal size, and the
   question shows in full and wraps. See
   [393](393-match-detail-view-and-head-bar.md).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Implementation"]
        A1["🖥️ Full-size layout, rails, one-line head, switch"] --> A2{"🧪 Unit, E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Layout

- [x] With the mode on at 1920×1080 and at 1366×768, the card spans the
      viewport width minus the two rails and the height from the
      navigation's bottom edge to the bottom bar's top edge (bounding
      boxes, 2 px tolerance).
- [x] The left rail holds every deck avatar; the right rail holds ✓, ↑
      and ✕ top to bottom; both stay in view while the document scrolls.
- [x] The head is one line high and keeps the agent's gradient; the deck
      dots stay as the avatar rail on the left.
- [x] On a commit card with a multi-file diff and with the facts column
      shown, at 1920×1080 and at 1366×768, the head bar spans the card
      from its left to its right edge, and the diff's file dot strip, path
      line and file headers start at the body's left edge and span the
      body's width (bounding boxes, 2 px tolerance); no empty column
      sits beside the diff.
      (`tests/e2e/test_match_full_width_e2e.py`: three files, the facts column
      in the whole card, the dot strip in the file mode; the edges are the
      body's content edges)

### Switch

- [x] Shift+F and ⛶ toggle the mode, Shift+F typed into a text field does
      not; after a reload the mode is as it was left.
- [x] With the mode off, the existing Match E2E specs stay green.
      (the eight E2E jobs of the 0.4.0 merge, run 52191112496)

### Tests

- Unit:
  - [x] The stored mode toggles and reads back.
  - [x] Shift+F toggles the mode; typed into a text field it does not; F
        stays the comment key.
- Integration:
  - [x] n/a: browser-only state, no hub API.
- E2E:
  - [x] The layout checks above at both viewport sizes, Shift+F at
        1366×768 and 390×844, and the reload.
  - [x] The whole-width check of decision 7 on a commit card with a
        multi-file diff, at both viewport sizes; it fails on the layout of
        the 2026-12-17 screenshot.
        (`tests/e2e/test_match_full_width_e2e.py`; red with a column of the
        facts' width left empty beside the diff)
