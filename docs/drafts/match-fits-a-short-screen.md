# Match Fits a Short Screen

## User Story

The operator decides Match cards on a laptop, and at normal size the card
there is so low that no line of the diff and not every option of a question
is on it. On a short window the head of the card, the round buttons and the
deck strip give room to the body. The operator sees what a card asks at the
first look and opens the detail view to read, not to find out.

As the operator, I want a Match card at normal size to show the first lines
of its diff and every option of a question on a short screen, so that I see
what a card asks before I open anything.

Measured on `895030c` and again on `13afc938` at 1366×768 with the test data
and an alarm banner showing: the commit card is 258 px tall; its head takes 168 px, so
88 px of the 209 px body and none of the three diff rows are in sight. A
question with three options shows 170 px of 324 px, just under two options.
The buttons take 112 px, the deck strip 103 px, the banner 45 px. The
buttons and the tokens take their size from the width alone (`--act` and
`--token` in `orchestrator/templates/style-match.css`). At 1280×800 one of the
three diff rows shows, at 390×844 none.

## Decisions (proposed by an agent; not confirmed)

1. **Height counts:** at normal size a button and a deck token take the
   smaller of today's width-based size and a size from the height of the
   window. On a window of 900 px or more nothing changes, so the big
   buttons of 297 stay where there is room for them.
   - Rejected: relying on the scrolling inside the card alone (085 keeps
     it; the first look still shows no diff); full size
     (354) as the default on short screens (the same key would mean two
     things).
2. **Lower bounds:** a button never falls under 48 px, a token never under
   24 px.
3. **A lower head on a short window:** on a commit card the head takes
   168 px of 258 px and is its largest part. The operator picks what moves
   there: the chips into one line, or the description behind the title. A
   question card has neither; it gains from decision 1 alone.
4. **What stays:** the fixed card height and the anchored buttons (085), the
   size button with Normal, Wide and Full (393), the icon-only buttons
   (295), the rule that a file is seen once it was opened in the detail view
   (321), and everything an approval means.
5. **The detail-view bar on a plate:** Flag, Back, Next and Fine stand on the
   sky today; they get the plate every other bar has.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Operator reads the draft"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📐 A · Sizes"]
        A1["🔘 Buttons and tokens: smaller of width and height size"] --> A2["🧱 Bar of the detail view on a plate"]
        A2 --> A3{"🧪 E2E green at 1366×768 and 1920×1080?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1{"💬 Operator feedback with screenshots?"}
    B1 -- "✏️ changes" --> A1
    B1 -- "👍 fits" --> C1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

- [ ] At 1366×768 and normal size, with one alarm banner showing, a commit
      card with one file of three changed lines shows the file head and all
      three diff rows: each row's box lies inside the card's box.
- [ ] At 1366×768 a question with three options shows at least two
      options whole (today: one), and the third at least in part.
- [ ] At 1920×1080 the card, the buttons and the tokens measure what they
      measure today, within 1 px.
- [ ] At 1366×768 and at 1024×600 a button is at least 48 px and a token at
      least 24 px wide and high.
- [ ] The buttons stay anchored: their top edge is the same for a commit
      card, a question card and a text card.
- [ ] At 390×844 the body of a commit card is at least as tall as today.
- [ ] Accept on a commit card stays disabled until every file was opened in
      the detail view.
- [ ] The words of the detail-view bar reach 4.5:1 on every sky of
      `Ambience.SKY`, in the light and the dark theme.

### Tests

- Unit:
  - [ ] n/a: a change of sizes in CSS.
- E2E:
  - [ ] The criteria above at 1366×768, 1024×600, 1920×1080 and 390×844,
        measured in Chromium.
  - [ ] The E2E specs that measure the Match geometry stay green.
