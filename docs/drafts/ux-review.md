# UX Review of the Hub

A draft for the owner. It looks at the hub of commit `895030c` with the test
data of the E2E suite: 74 pictures of 24 screens at 1920, 1366 and 390 pixels,
and six journeys walked in Chromium. Five clear, small faults are fixed on
this branch in CSS, each with a browser test that fails without its fix.
Everything bigger is written up here. A fresh reviewer tried to refute every
finding; what fell is gone, and what a confirmed decision already settles
stands in Part 3.

- Part 1: the ten changes with the most gain, best first.
- Part 2: one row per picture, with a verdict.
- Part 3: decisions that hurt, and open questions.

The folder `shots/` holds the pictures. The owner removes it before the merge.

## Part 1: The Ten Changes With the Most Gain

Size: **S** is up to an hour, **M** up to a day, **L** more than a day.
"Done here" means the fix is on this branch. "Proposal" means JavaScript,
Python or HTML would change, which this branch must not touch; the file and
function are named.

### 1. Accept shows how many files are still unseen

- **Who is stuck where:** the operator in front of a commit card whose green
  button is faded and does not answer. The reason stands only in the tooltip
  and in the name for screen readers, as 321 asks. 244 decided a visible
  counter "n/m seen" under the button; no picture shows it. 295 later let
  every Match button show only its icon, which may be why it went.
- **What changes:** the counter of 244 is back under the faded button
  (`syncAccept()` in `page-match.js`). The dock, today "5 cards wait", also
  says how many cards are accepted and wait for the release (`drawMatch()`
  in `page-match.js`). Today a key token at the end of the deck says so
  without words.
- **What it is good for:** the operator sees at once that files are left to
  open and how many, on every commit card, without a hover.
- **Size:** S. Picture: [journey-a-commit-card-1366](shots/journey-a-commit-card-1366.webp).

### 2. No text on the bare sky

- **Who is stuck where:** the operator in the Tasks views in the evening.
  Headings, hints, legends, pagers and the whole burn chart stood directly on
  the sky. The sky follows the sun, so muted text measured 1.1:1 at dusk and
  was fine at night.
- **What changes:** done here for Operator, List, Board, RASCI, Gantt, Burn,
  the dependency graph, the GitHub lists and timelines and the key sheet:
  they lie on a plate like the chart panels (`style-tasks.css`). Still open: the bar of the Match detail view and the
  Match deck, which stand on the sky too (`style-match.css`).
- **What it is good for:** the same view reads the same at every hour.
- **Size:** S, done. Picture: [fix-sky-plate-burn](shots/fix-sky-plate-burn.webp),
  [fix-sky-plate-board](shots/fix-sky-plate-board.webp),
  [fix-sky-plate-rasci-gantt](shots/fix-sky-plate-rasci-gantt.webp),
  [fix-sky-plate-keys](shots/fix-sky-plate-keys.webp),
  [fix-sky-plate-phone](shots/fix-sky-plate-phone.webp).

### 3. A Match card at normal size shows more on a laptop

- **Who is stuck where:** the operator who decides cards on a 1366×768
  laptop with an alarm banner showing. At normal size the commit card is
  258 px tall: its head takes 168 px, so 88 px of the 209 px body and no
  line of the diff are in sight. A question with three options shows just
  under two. The buttons take 104 px, the deck strip 103 px, the banner
  45 px. The full size (Shift+F, 354) shows everything; the normal size is
  what the page opens with.
- **What changes:** on a short window the head of the card, the buttons and
  the deck strip give room to the body. Today the buttons and the tokens
  take their size from the width alone (`--act` and `--token` in
  `style-match.css`).
- **What it is good for:** the operator sees the diff and the options
  sooner. The files of a commit still have to be opened in the detail view
  before Accept answers; 321 decided that, and it stays.
- **Size:** M. CSS, but 14 E2E files measure the Match geometry and 297
  asked for big buttons, so it is a draft:
  [match-fits-a-short-screen.md](match-fits-a-short-screen.md).
  Picture: [journey-a-commit-card-1366](shots/journey-a-commit-card-1366.webp),
  [journey-b-question-card-1366](shots/journey-b-question-card-1366.webp).

### 4. Home says what waits, also without a pin

- **Who is stuck where:** the operator who glances at a phone whose Home
  has no pins. Home says "Nothing pinned yet" while cards wait. The signal
  is the count on the Tasks tab, a small pill in the third row of the head.
  The dock shows the filter and the Live dot. Each of these is a confirmed
  decision (037, 357, 219); together they leave an unpinned Home without a
  worded answer to "does anything need me".
- **What changes:** while something waits, Home shows the "waits on you"
  tile that 333 gave it, pinned or not. Proposal in `homeScreen()`
  (`page-home.js`).
- **What it is good for:** one look answers the question on every width,
  without knowing where the badge sits and without setting up pins first.
- **Size:** M. Draft: [home-says-what-waits.md](home-says-what-waits.md).
  Picture: [journey-f-phone-home-390](shots/journey-f-phone-home-390.webp).

### 5. The queue sheet starts with the answer

- **Who is stuck where:** the operator who wonders why a queued job does not
  start. The card gives a one-line reason, as 299 decided; the rest is one
  click away. The sheet stands 1.2 s after the click and starts with the
  resource block; Waited, ETA, Reason and Why here stand below it, at 768 px
  partly below the fold. The sheet prints the word "null" whenever nothing
  is staged, and it names the ETA twice from two sources.
- **What changes:** the sheet starts with waited, time left, reason and why
  here; the resources follow. One ETA. The "null" goes. Proposal in
  `queueSheet()` and `queueSheetTune()` (`queue/sheet.js`):
  `queueCardFoot()` returns `null` and the list is passed on unfiltered.
- **What it is good for:** one click answers "why" and "how long" without
  scrolling.
- **Size:** S for "null" and the second ETA, M for the order.
  Draft: [queue-sheet-answers-first.md](queue-sheet-answers-first.md).
  Picture: [journey-c-queue-cards-1366](shots/journey-c-queue-cards-1366.webp),
  [journey-c-queue-sheet-1366](shots/journey-c-queue-sheet-1366.webp).
  In the picture the resource rows are empty because the test data has no
  values for them; the real queue fills them.

### 6. Words on filled controls are readable

- **Who is stuck where:** the operator who reads the alarm. In the dark theme
  white on the alarm banner measured 2.8:1, on the green primary button (PTT,
  New rule) 2.2:1, on Cancel mayday 2.5:1; in the light theme the banner
  measured 4.1:1. WCAG 2.2 AA asks for 4.5:1. Under the pointer a banner
  button took the hover tone of the page, 1.2:1 in the light theme.
- **What changes:** done here: filled controls take the ink the theme
  already has for fills; the light theme darkens the alarm fill by 12 %; a
  banner button under the pointer darkens the banner's own fill
  (`style-base.css`, `style-ui.css`). Still open, all white on a filled
  tone: the glyphs of the round Match buttons (2.2:1 to 2.5:1, 3:1 asked;
  `.match-act-face` in `style-match.css`), the live microphone (`.mic-live`)
  and the read mark (`.reader .ack`, both in `style-base.css`), and the line
  numbers of a diff (3.5:1 to 4.1:1).
- **What it is good for:** the loudest message of the hub is also a readable
  one.
- **Size:** S, done. Picture: [fix-filled-controls-radio](shots/fix-filled-controls-radio.webp).

### 7. A failed command looks like a failure

- **Who is stuck where:** the operator who looks for the command that
  failed. The row is under Tasks, Operator, the chip "Failed". The count on
  the Tasks tab says 4 while five rows wait: the failed one is not counted.
  The whole row is drawn grey and faded, so the "failed" pill and the error
  text are the quietest things on the screen.
- **What changes:** a failed row keeps its colours, and its error text
  stands in the tone for failures at the size of body text. Today
  `li[data-blocked]` greys every blocked row (`style-tasks.css`, line 167),
  and a failed row has no mark of its own to exempt it; `inboxItem()` in
  `page-inbox.js` would give it one. The chip "Failed" is tinted while it
  counts more than zero.
- **What it is good for:** a failure is seen before it is searched.
- **Size:** S. Picture: [journey-e-failed-row-1366](shots/journey-e-failed-row-1366.webp).

### 8. The focus ring shows on panels, on the banner and on the sky

- **Who is stuck where:** the operator who works with the keyboard, which the
  hub invites with its shortcuts. The ring measured 1.1:1 on the dusk sky and
  1.3:1 on the alarm banner, and boxes that clip their content cut it off:
  repository rows, diff heads, radio rows, the phone toolbar.
- **What changes:** done here: the ring lies between two bands of the page
  tone, and controls inside a clipping box draw it inside themselves
  (`style-base.css`, `style-ui.css`, `style-frame.css`). Still open: Match.
  The rings of Reject, Later and the deck tokens still stand on the sky
  (1.1:1), and the side tokens are cut by their strip (`style-match.css`).
- **What it is good for:** outside Match the keyboard user sees where they
  are on every backdrop.
- **Size:** S, done. Picture: [fix-focus-ring-operator](shots/fix-focus-ring-operator.webp).

### 9. Small controls can be hit

- **Who is stuck where:** the operator with a thumb or an unsteady pointer.
  Four controls were under 24 px without spare room: the filter funnel in
  the dock (29×21), the count on a tab (22×20), the caret beside Deny
  (22×24) and the page dots of the board (12×12, 4 px apart).
- **What changes:** done here: the first three reach 24 px; the dots keep
  their size and stand 24 px apart (`style-funnel.css`, `style-base.css`,
  `style-inbox.css`, `style-tabs.css`). WCAG 2.5.8 holds for them.
- **What it is good for:** fewer wrong hits on the controls beside them.
- **Size:** S, done. Picture: [fix-small-targets](shots/fix-small-targets.webp).

### 10. Page dots show on what they lie on

- **Who is stuck where:** the operator who pages through the board. An
  empty page dot was a ring in the tone of a line: 1.6:1 on a panel, where
  3:1 is asked for the outline of a control.
- **What changes:** done here: the ring takes the faint text tone, 4.1:1 in
  the dark and 4.7:1 in the light theme (`style-tabs.css`).
- **What it is good for:** the dots show how many pages there are, also
  without reading the count beside them.
- **Size:** S, done. Picture: [fix-small-targets](shots/fix-small-targets.webp).

### The journeys in numbers

| Journey | Actions | Waits | Moments of doubt |
| --- | --- | --- | --- |
| a. Approve or reject a commit card (1366×768) | 3: E, E, Accept. Reject: 2 and a text | 1 s into the detail view, 0.4 s to the next card | 3: why is Accept faded, where is the diff, has it run now |
| b. Answer a question with several options | 1 click on an option | 0.4 s | 1: not every option is in sight at 768 px |
| c. Why does a queued job wait, and how long | 1 click on the card | 1.2 s until the sheet stands | 2: the answer stands below the resources; two ETAs |
| d. Read a radio call and reply | 1 to read; Reply, text, send | none | 1 on the phone: the message is cut in the row and whole one tap later |
| e. Find a failed command and its error | 3: Tasks, Operator, Failed | none | 2: the tab count leaves it out; the row is grey |
| f. Phone: does anything need me, in five seconds | 0 | none | 2: Home says "Nothing pinned yet"; the count is a small pill |

### What was checked and holds

- **Names for screen readers:** no control without a name on 60 screen and
  width pairs.
- **Reduced motion:** the 3D view says "without motion" and stands still.
  The breathing presence dots were not measured under reduced motion; see
  the open questions.
- **Empty states:** Home, the accounts box and the runner list say what is
  missing and how to fill it. The swimlane of the artifacts shows empty
  lanes without a word.
- **One look across screens:** panels, chips, pills and the dock are the
  same everywhere. The exceptions were the views on the bare sky (item 2).

### Smaller things seen

- Orbit and chord of Agents and Artifacts: the labels are about 6 px at
  1366 px and unreadable at 390 px; the nodes of the artifacts orbit are 5 to
  8 px wide targets (`orbit()` and `chord()` in `page-graph-charts.js`).
- Swimlane: the first two and the last two labels of the time axis run into
  each other at 1366 px and 1920 px, and at 390 px the chart shrinks to a
  strip nobody can read (`swimlane()` in `page-graph-charts.js`).
- Organigram: at 1366 px and 390 px the lower offices are cut by the edge of
  the panel.
- Stream on the phone: one entry per page, 14 pages, while half of the
  screen is empty (`fitLeaf()` in `page-leafpager.js`).
- Board at 1366 px: a card shows "work…" and "Show the …"; nine columns
  share the width.
- Board and Gantt legends are sentences; on the phone the Board legend takes
  six lines before the first card.
- Agents tree on the phone: the graph is cut at the right edge.
- Two counts on one screen: the Tasks tab says 4 and the dock says "5 cards
  wait" (`drawTasksPill()` in `page-screens.js`, `drawMatch()` in
  `page-match.js`).
- Match on the phone: the card shows the head of the diff and no changed
  line.
- Under 4.5:1 on every sky, so no matter of the plate: the legend chips of
  the burn chart (2.3:1 to 2.7:1 in both themes) and, in the light theme,
  the pills "running" and "WSJF" of the list and the letter R of RASCI
  (4.2:1 to 4.3:1).

## Part 2: Every Picture

Verdicts: **good** needs nothing. **fixed** was a fault and is fixed on this
branch. **open** has a fault that is written up in Part 1; the number names
the item, "s" the list of smaller things. The pictures show the state before
the fixes.

| Screen | Width | Verdict | Picture |
| --- | --- | --- | --- |
| home | 1920 | open 4: calm empty state, but it does not say that two cards wait | [walk-1](shots/walk-1-home-stream-operator.webp) |
| home | 1366 | open 4: as at 1920 | [walk-1](shots/walk-1-home-stream-operator.webp) |
| home | 390 | open 4: as at 1920; the head takes three rows; the banner cuts its text as 004 asks | [walk-1](shots/walk-1-home-stream-operator.webp) |
| stream | 1920 | good: six entries, clear order | [walk-1](shots/walk-1-home-stream-operator.webp) |
| stream | 1366 | good: three entries a page | [walk-1](shots/walk-1-home-stream-operator.webp) |
| stream | 390 | open s: one entry a page of 14, half of the screen empty | [walk-1](shots/walk-1-home-stream-operator.webp) |
| tasks-operator | 1920 | fixed 2: heading, hint and filter row stood on the sky | [walk-1](shots/walk-1-home-stream-operator.webp) |
| tasks-operator | 1366 | fixed 2: as at 1920, the pager was nearly invisible | [walk-1](shots/walk-1-home-stream-operator.webp) |
| tasks-operator | 390 | fixed 2: as at 1366 | [walk-1](shots/walk-1-home-stream-operator.webp) |
| tasks-match | 1920 | good: card, diff and buttons in one look | [walk-2](shots/walk-2-match-rules-radio.webp) |
| tasks-match | 1366 | open 3 and 1: the card is cut above its diff; Accept is faded without a count | [walk-2](shots/walk-2-match-rules-radio.webp) |
| tasks-match | 390 | open 3 and 1: the head of the diff shows, no changed line; Accept is faded without a count | [walk-2](shots/walk-2-match-rules-radio.webp) |
| tasks-grant | 1366 | good: agent sheet and filter open as asked | [walk-2](shots/walk-2-match-rules-radio.webp) |
| rules | 1920 | good: eight tiles, each says what it holds | [walk-2](shots/walk-2-match-rules-radio.webp) |
| rules | 1366 | good | [walk-2](shots/walk-2-match-rules-radio.webp) |
| rules | 390 | good: one column, the last tile reached by scrolling | [walk-2](shots/walk-2-match-rules-radio.webp) |
| radio | 1920 | fixed 6: white on the green and red buttons was 2.2:1 to 2.5:1 | [walk-2](shots/walk-2-match-rules-radio.webp) |
| radio | 1366 | fixed 6: as at 1920 | [walk-2](shots/walk-2-match-rules-radio.webp) |
| radio | 390 | fixed 6; the rows cut the message as 004 asks, see Part 3 | [walk-2](shots/walk-2-match-rules-radio.webp) |
| agents-orbit | 1920 | good: five agents, small labels | [walk-3](shots/walk-3-agents-orbit-chord-swimlane.webp) |
| agents-orbit | 1366 | open s: labels about 6 px | [walk-3](shots/walk-3-agents-orbit-chord-swimlane.webp) |
| agents-orbit | 390 | open s: labels unreadable | [walk-3](shots/walk-3-agents-orbit-chord-swimlane.webp) |
| agents-chord | 1920 | good: small labels | [walk-3](shots/walk-3-agents-orbit-chord-swimlane.webp) |
| agents-chord | 1366 | open s: labels about 6 px | [walk-3](shots/walk-3-agents-orbit-chord-swimlane.webp) |
| agents-chord | 390 | open s: labels unreadable | [walk-3](shots/walk-3-agents-orbit-chord-swimlane.webp) |
| agents-swimlane | 1920 | good: lanes and times clear | [walk-3](shots/walk-3-agents-orbit-chord-swimlane.webp) |
| agents-swimlane | 1366 | open s: the outer time labels run into each other | [walk-3](shots/walk-3-agents-orbit-chord-swimlane.webp) |
| agents-swimlane | 390 | open s: the chart shrinks to an unreadable strip | [walk-3](shots/walk-3-agents-orbit-chord-swimlane.webp) |
| agents-tree | 1920 | good: tree and list agree | [walk-4](shots/walk-4-agents-tree-3d-hierarchy.webp) |
| agents-tree | 1366 | good: two rows a page under the tree | [walk-4](shots/walk-4-agents-tree-3d-hierarchy.webp) |
| agents-tree | 390 | open s: the tree is cut at the right edge | [walk-4](shots/walk-4-agents-tree-3d-hierarchy.webp) |
| agents-3d | 1920 | good | [walk-4](shots/walk-4-agents-tree-3d-hierarchy.webp) |
| agents-3d | 1366 | good | [walk-4](shots/walk-4-agents-tree-3d-hierarchy.webp) |
| agents-3d | 390 | good | [walk-4](shots/walk-4-agents-tree-3d-hierarchy.webp) |
| agents-hierarchy | 1920 | good: the whole organigram in view | [walk-4](shots/walk-4-agents-tree-3d-hierarchy.webp) |
| agents-hierarchy | 1366 | open s: the lower offices are cut | [walk-4](shots/walk-4-agents-tree-3d-hierarchy.webp) |
| agents-hierarchy | 390 | open s: cut at the right and at the bottom | [walk-4](shots/walk-4-agents-tree-3d-hierarchy.webp) |
| artifacts-orbit | 1920 | open s: nodes of 5 to 8 px, small labels | [walk-5](shots/walk-5-artifacts-orbit-chord-swimlane.webp) |
| artifacts-orbit | 1366 | open s: labels about 6 px | [walk-5](shots/walk-5-artifacts-orbit-chord-swimlane.webp) |
| artifacts-orbit | 390 | open s: labels unreadable | [walk-5](shots/walk-5-artifacts-orbit-chord-swimlane.webp) |
| artifacts-chord | 1920 | good: thin lines, small labels | [walk-5](shots/walk-5-artifacts-orbit-chord-swimlane.webp) |
| artifacts-chord | 1366 | open s: labels about 6 px | [walk-5](shots/walk-5-artifacts-orbit-chord-swimlane.webp) |
| artifacts-chord | 390 | open s: labels unreadable | [walk-5](shots/walk-5-artifacts-orbit-chord-swimlane.webp) |
| artifacts-swimlane | 1920 | open s: outer time labels collide; empty lanes without a word | [walk-5](shots/walk-5-artifacts-orbit-chord-swimlane.webp) |
| artifacts-swimlane | 1366 | open s: as at 1920 | [walk-5](shots/walk-5-artifacts-orbit-chord-swimlane.webp) |
| artifacts-swimlane | 390 | open s: the chart shrinks to an unreadable strip | [walk-5](shots/walk-5-artifacts-orbit-chord-swimlane.webp) |
| artifacts-tree | 1920 | good: two repositories, counts in one line | [walk-6](shots/walk-6-artifacts-tree-3d-resources.webp) |
| artifacts-tree | 1366 | good; fixed 8: the focus ring of a row was cut | [walk-6](shots/walk-6-artifacts-tree-3d-resources.webp) |
| artifacts-tree | 390 | good | [walk-6](shots/walk-6-artifacts-tree-3d-resources.webp) |
| artifacts-3d | 1920 | good | [walk-6](shots/walk-6-artifacts-tree-3d-resources.webp) |
| artifacts-3d | 1366 | good | [walk-6](shots/walk-6-artifacts-tree-3d-resources.webp) |
| artifacts-3d | 390 | good | [walk-6](shots/walk-6-artifacts-tree-3d-resources.webp) |
| artifacts-3d-reduced-motion | 1366 | good: stands still and says so | [walk-6](shots/walk-6-artifacts-tree-3d-resources.webp) |
| resources | 1920 | good: charts, then accounts with a clear empty state | [walk-6](shots/walk-6-artifacts-tree-3d-resources.webp) |
| resources | 1366 | good | [walk-6](shots/walk-6-artifacts-tree-3d-resources.webp) |
| resources | 390 | good | [walk-6](shots/walk-6-artifacts-tree-3d-resources.webp) |
| tasks-list | 1920 | fixed 2: the pager stood on the sky | [walk-7](shots/walk-7-tasks-list-board-rasci.webp) |
| tasks-list | 1366 | fixed 2: as at 1920 | [walk-7](shots/walk-7-tasks-list-board-rasci.webp) |
| tasks-list | 390 | fixed 2: as at 1920 | [walk-7](shots/walk-7-tasks-list-board-rasci.webp) |
| tasks-board | 1920 | fixed 2: toolbar, legend and column heads stood on the sky | [walk-7](shots/walk-7-tasks-list-board-rasci.webp) |
| tasks-board | 1366 | fixed 2, 9 and 10 (page dots); open s: card text cut | [walk-7](shots/walk-7-tasks-list-board-rasci.webp) |
| tasks-board | 390 | fixed 2; open s: six lines of legend before the first card | [walk-7](shots/walk-7-tasks-list-board-rasci.webp) |
| tasks-rasci | 1920 | fixed 2: the legend stood on the sky | [walk-7](shots/walk-7-tasks-list-board-rasci.webp) |
| tasks-rasci | 1366 | fixed 2: as at 1920 | [walk-7](shots/walk-7-tasks-list-board-rasci.webp) |
| tasks-rasci | 390 | fixed 2: as at 1920; the last column is reached by scrolling | [walk-7](shots/walk-7-tasks-list-board-rasci.webp) |
| tasks-gantt | 1920 | fixed 2: the legend stood on the sky | [walk-8](shots/walk-8-tasks-gantt-burn-3d.webp) |
| tasks-gantt | 1366 | fixed 2: as at 1920 | [walk-8](shots/walk-8-tasks-gantt-burn-3d.webp) |
| tasks-gantt | 390 | fixed 2: as at 1920 | [walk-8](shots/walk-8-tasks-gantt-burn-3d.webp) |
| tasks-burn | 1920 | fixed 2: the whole chart stood on the sky | [walk-8](shots/walk-8-tasks-gantt-burn-3d.webp) |
| tasks-burn | 1366 | fixed 2: as at 1920 | [walk-8](shots/walk-8-tasks-gantt-burn-3d.webp) |
| tasks-burn | 390 | fixed 2: as at 1920 | [walk-8](shots/walk-8-tasks-gantt-burn-3d.webp) |
| tasks-3d | 1920 | good | [walk-8](shots/walk-8-tasks-gantt-burn-3d.webp) |
| tasks-3d | 1366 | good | [walk-8](shots/walk-8-tasks-gantt-burn-3d.webp) |
| tasks-3d | 390 | good | [walk-8](shots/walk-8-tasks-gantt-burn-3d.webp) |

## Part 3: Decisions That Hurt, and Open Questions

### Decisions that hurt

Each of these is confirmed by the operator and therefore no finding. They are
named once, because the review met them.

- **Symbols over words, explanations in the tooltip (306, 292, 295):** a
  faded button cannot say why it is faded. The reason lives where a phone has
  no hover and a keyboard user sees it only on focus. Item 1 asks for the
  counter of 244, which 295 may have removed; see the open questions.
- **Seen means opened in the detail view (321):** every commit costs three
  actions (E, E, Accept), however small its diff and however much of it the
  card shows.
- **Home without pins shows one empty card (037), the strip shrinks to the
  Live dot on a phone (219), the count lives on the tab (357):** together an
  unpinned phone Home has no worded sign that something waits. Item 4.
- **The tab count opens Match (357, 038):** a failed row is neither counted
  there nor one click away. Item 7.
- **Minimal queue cards with a one-line reason (299, 248, 249):** how long a
  job still waits is one click away, never in sight; a long reason ends in
  an ellipsis. Item 5 keeps the card and repairs the sheet.
- **Fixed card height, anchored buttons, big buttons (085, 297):** on a short
  screen the card gets what the buttons and the strip leave. Item 3.
- **One line for a radio row and for a banner (004):** on a phone a history
  row has no room left for the message ("MAYD…", "rotate …"), and the alarm
  banner reads "MAYDAY · Docs: d…" while its button keeps its whole label.
  The message of a row is one tap away, the text of the banner a long
  press. This review changes neither.
- **Leaf pages without scrolling (293):** on the phone the Stream turns into
  14 pages of one entry.
- **Quiet tooltip glass (291):** a tooltip over a bright part of the page
  fell below 4.5:1 in the measurement.
- **The sky as the page (002):** every text that is not on a plate reads
  differently by the hour. The new test guards the Tasks views and the key
  sheet; other bare text can come back unseen.

### Open questions

1. Shall the normal size of a Match card show the diff on a laptop, or is
   the full size (Shift+F) the intended way there?
2. The plate under a Tasks view is new. 037 lets every screen but Home keep
   its box; 199 asked that no lane of the board draws a frame. The plate
   frames the view, not a lane. Is that the wanted look? It fills its whole
   page, as the chart panels do, also when the view holds five rows; shall
   it end below its content instead?
3. Shall a failed row count on the Tasks tab?
4. Do the breathing presence dots stop under reduced motion? Not measured
   here.
5. Shall the visible counter of 244 come back, or did 295 (every Match
   button shows only its icon) remove it on purpose?
