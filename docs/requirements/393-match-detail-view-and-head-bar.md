# 393 - Match Detail View and Head Bar

## User Story

As the operator, I want a Match card that shows the whole question, its
answers as a calm list, one size button and a tidy head bar, with a deck
strip that never cuts an avatar and a running card that clearly walks, so
that I read and decide without hovering, guessing or squinting at clipped
parts.

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **Question in full** (pick 9454923d B): the card shows the question or
   title in full and wrapped, in every size mode, without a hover. The
   hub's cut title stays for deck tokens and lists; the card renders
   `title_full` and falls back to `title`.
   - Rejected: A "3 lines + more"; C "panel with own scroll".
2. **Answers as a stacked list** (pick d1a9960d B): at normal and at full
   size every decision option is one full-width row with rounded corners,
   the whole row clickable. A number badge sits on its left (the keys 1 to
   9 pick the option while the list holds the focus), the label is bold and
   wraps over several lines, the description sits small below it, the
   recommended option carries a star, and the picked row has a green border
   and a check. The full-size row of chips with cut labels and hidden
   descriptions is gone, and the options no longer stick over the question.
   Multi-select, Other and locked cards work as before.
   - Rejected: A "same as normal view" (the old full-size chips); C
     "two-column grid".
3. **One size button** (pick ee84fe51 B): one head button replaces the
   full-size and the full-width switches. A click or Shift+F cycles
   Normal, Wide, Full and back to Normal. Its icon shows the current mode
   (Normal a square, Wide the diagonal arrows, Full the full-screen frame)
   with three small dots under it, the current one filled; its tooltip
   names the current mode, the next one and Shift+F. The browser keeps
   both stored flags, so a browser that kept full size before reads Full,
   and full wins over wide. The Home Match tile cycles Normal and Wide only
   and ignores Shift+F, as before.
   - Rejected: A "icon = next mode"; C "Normal -> Full -> Wide".
4. **Head bar in three columns** (pick 6f649437 B): one line with three
   columns. Left: the agent avatar at 32 px inside the bar, no longer
   hanging over the card's top-left corner, with name and age. Centre: the
   kind pill, the state chips and the score. Right: one tool group of equal
   round buttons, vertically centred on the bar: the size button, the eye
   that hides the card, and Audit as an icon button with the tooltip Audit.
   On a narrow card the centre wraps under the bar; the right group never
   overlaps. It applies at normal and at full size; full size keeps its
   facts column.
   - Rejected: A "three columns, avatar overhang stays"; C "two lines
     left-aligned"; D "one menu".
5. **Deck strip never cuts a token** (operator bug, screenshot): the
   strip under the buttons spans the full width of the Match page's bottom
   area, not only the card's width of at most 960 px. A token that does not
   fit whole is not shown. The newest decided cards and the next coming
   ones stay nearest the centre, and the current token stays centred. The
   glide and exit motion of 297 keep working; a decided token that no longer
   fits leaves past the left edge like one that left the deck. The
   full-size rail scrolls instead of cutting, so it stays as it is.
6. **Running Accept walks** (operator bug): while a job of the shown card
   runs, Accept steps between a standing and a walking person, about 0.7 s
   per pose, with no ✓ among them. Under reduced motion it shows the
   walking person still. With no job it shows ✓ alone, as before.
7. **Files**: `orchestrator/templates/matchlayout.js` (title, size button,
   tool group), `sizecycle.js` (the cycle), `page-match.js`,
   `page-deckstrip.js`, `idledeck.js`, `shortcuts.js`, `page-github.js`,
   `page-released.js`, `style-match.css` and `headbar.css`.
   Decisions here override 035 decision 4, 295 decision 2, 297 decision 1
   and 354 decisions 3 and 4 where they disagree.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement from the 2026-12-17 picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧾 A · Card content"]
        A1["📝 Full question, wrapped"] --> A2["🔢 Stacked answer rows: badge, star, check"]
        A2 --> A3{"🧪 Unit green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🧰 B · Head bar and size"]
        B1["🔁 One size button: Normal, Wide, Full"] --> B2["📐 Three-column bar, 32 px avatar, tool group"]
        B2 --> B3{"🧪 Unit green?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> C1
    subgraph C["🎠 C · Strip and Accept"]
        C1["✂️ Full-width strip, no cut token"] --> C2["🚶 Standing and walking Accept"]
        C2 --> C3{"🧪 E2E green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback with screenshots?"}
        CF -- "✏️ changes" --> A1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Question

- [ ] A card whose hub title is cut shows its `title_full` as the title,
      and a card without one shows its `title`.
- [ ] At 1920×1080 in Normal and in Full, a decision card with a
      question of 200 characters shows it whole: the title's scroll width
      does not exceed its client width and no `text-overflow: ellipsis`
      applies.

### Answers

- [ ] In Normal and in Full, every option row of a decision card spans
      the option list's width, wraps its label (`white-space: normal`) and
      shows its description.
- [ ] Each option row shows a round number badge; the recommended option
      shows a star; after a pick the picked row has a green border and a
      check.
- [ ] Multi-select, Other and a locked card keep their behaviour (the
      existing Match specs stay green).

### Size button

- [ ] A fresh browser shows Normal; three clicks show Wide, Full and
      Normal and store both flags each time.
- [ ] Shift+F moves one step like a click; typed into a text field it
      does nothing; the Home tile cycles Normal and Wide only.
- [ ] The icon shows the current mode and one of three dots is filled;
      the tooltip names the current mode, the next one and Shift+F.
- [ ] A browser that kept full size, with or without wide, reads Full.

### Head bar

- [ ] The bar holds who, states with the score, and the tool group in
      that order; the tool group holds the size button, the eye and Audit,
      and a bind card shows no Audit.
- [ ] At 1920×1080 in Normal and in Full, the avatar lies inside the
      card, the tool buttons have one size and one vertical centre, and the
      tool group ends at the bar's right edge.
- [ ] At 390×844 the tool group does not overlap the states.

### Deck strip

- [ ] With 12 decided and 12 coming cards at 1920×1080, the strip spans
      the Match area's width, and every shown token lies whole inside the
      strip and inside its side.
- [ ] The newest decided token is the one nearest the current token, and
      the current token is centred within 2 px.
- [ ] A decided token wrapped out of view leaves past the left edge and
      never slides.

### Running Accept

- [ ] While a job runs, Accept's icons are the walking and the standing
      person and never ✓; exactly one shows at a time, and it switches
      between 8 and 12 times in 7 s.
- [ ] Under reduced motion the walking person shows still.

### Tests

- Unit:
  - [ ] The size cycle, the stored flags, the button's icon, dots and
        tooltip, Shift+F and the Home tile
        (`tests/test_hub_match_full_size.py`).
  - [ ] The head bar order, the tool group and the full title
        (`tests/test_hub_match_card_layout.py`).
  - [ ] The running glyphs without ✓ and the pose period
        (`tests/test_idle_deck_pause.py`).
  - [ ] A token wrapped out of view leaves as a copy
        (`tests/test_hub_deck_dots.py`).
- Integration:
  - [ ] n/a: page-only change, the hub already serves `title_full`.
- E2E:
  - [ ] `tests/e2e/test_match_detail_view_e2e.py`: a long question and a
        stacked answer list in Normal and Full, the head bar's tool group,
        and the strip with 12 decided and 12 coming cards, with
        screenshots.
  - [ ] `tests/e2e/test_idle_deck_pause_e2e.py`: the walking Accept and its
        reduced-motion still.
