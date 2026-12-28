# UX Review of the Hub

A draft, a proposal of an agent. It looks at the hub with the test data of the
E2E suite and walks six journeys in Chromium. The review was written on commit
`895030c`; on `13afc938` every screen was pictured again at 1280 and 390
pixels, in the dark and the light theme, and Match and the queue sheet were
measured again. A number without a commit holds on both. Five small faults are
repaired in CSS together with this review, each with a browser test that fails without its
repair. Everything bigger is a proposal. What a requirement already settles is
no finding and stands in Part 3 with its number.

- Part 1: nine changes, numbered 2 to 10. Number 1 asked for a count that 321
  has settled, so it is gone; the number is a name, not a rank.
- Part 2: one row per screen, with a verdict.
- Part 3: requirements that hurt, and open questions.

The dark theme was looked at before the sky of dusk and the light theme before
the sky of night, the hardest sky for each. The pictures are kept out of the
repository. The board was measured before requirement 480 gave it other columns:
what stands here about its columns and cards holds for the board of that day.

## The five repairs

- [x] No text of a Tasks view or of the key sheet reads at one hour and fades
      at another: what reaches 4.5:1 on one sky of `Ambience.SKY` reaches it on
      all, in both themes, at 1366 and 390 pixels. What stays below on every
      sky is listed under "Smaller things seen".
      `test_text_keeps_its_contrast_on_every_sky`,
      `test_github_items_alone_lie_on_the_plate_too`
- [x] Words on the filled controls of Home, Radio, Rules and Operator and on
      the alarm banner reach 4.5:1, also under the pointer of a banner button
      and while PTT is held.
      `test_filled_controls_keep_their_words_readable`,
      `test_banner_button_stays_readable_under_the_pointer`,
      `test_held_push_to_talk_keeps_its_words_readable`
- [x] On Home, Operator, Board, Burn, Controls with its rules and keys, Radio
      and the tree of the artifacts the focus ring reaches 3:1 on panel, banner
      and sky, no clipping box cuts it, and the band around it covers no words
      beside a link.
      `test_focus_ring_shows_on_panel_banner_and_sky`,
      `test_pinned_tile_of_home_shows_its_ring_on_the_sky`,
      `test_filled_button_of_the_phone_toolbar_shows_its_ring`,
      `test_focused_link_leaves_the_words_around_it`,
      `test_controls_on_demand_mark_their_focus`
- [x] On Home, Operator and Board every target has 24 px or the room of 24 px
      (WCAG 2.5.8).
      `test_small_controls_keep_room_to_hit`
- [x] An empty page dot reaches 3:1 against what it lies on.
      `test_page_dots_show_on_what_they_lie_on`

All tests stand in `tests/e2e/test_ux_review_e2e.py`.

## Part 1: Nine Changes

Size: **S** is up to an hour, **M** up to a day, **L** more than a day.
"Done here" means the fix came with this review. "Proposal" means JavaScript,
Python or HTML would change, which this review must not touch; the file and
function are named.

### 2. No text on the bare sky

- **Who is stuck where:** the operator in the Tasks views in the evening.
  Headings, hints, legends, pagers and the whole burn chart stood directly on
  the sky. The sky follows the sun, so muted text measured 1.1:1 at dusk and
  was fine at night.
- **What changes:** done here for Operator, List, Board, RASCI, Gantt, Burn,
  the dependency graph, the GitHub lists and timelines and the key sheet:
  they lie on a translucent ground without border and shadow
  (`style-tasks.css`), because 199 took the outer frame off every screen; see
  the open questions. In the light
  theme over the night sky this brings back headings, links and the whole
  legend of the board, which stood dark on dark. Still open: the bar of the
  Match detail view and the Match deck, which stand on the sky too
  (`style-match.css`).
- **What it is good for:** the same view reads the same at every hour.
- **Size:** S, done.

### 3. A Match card at normal size shows more on a laptop

- **Who is stuck where:** the operator who decides cards on a 1366×768
  laptop with an alarm banner showing. At normal size the commit card is
  258 px tall: its head takes 168 px, so 88 px of the 209 px body and no
  line of the diff are in sight. A question with three options shows just
  under two. The buttons take 112 px, the deck strip 103 px, the banner
  45 px. At 1280×800 the card is 290 px tall and shows one of three diff
  rows; at 390×844 the head takes 251 px of 361 px and no row shows. The full size (Shift+F, 354) shows everything; the normal size is
  what the page opens with.
- **What changes:** on a short window the head of the card, the buttons and
  the deck strip give room to the body. Today the buttons and the tokens
  take their size from the width alone (`--act` and `--token` in
  `style-match.css`).
- **What it is good for:** the operator sees the diff and the options
  sooner. The files of a commit still have to be opened in the detail view
  before Accept answers; 321 asks for that, and it stays.
- **Size:** M. CSS, but many E2E tests measure the Match geometry and 297
  asked for big buttons, so it is a draft:
  [match-fits-a-short-screen.md](match-fits-a-short-screen.md).

### 4. Home says what waits, also without a pin

- **Who is stuck where:** the operator who glances at a phone whose Home
  has no pins. Home says "Nothing pinned yet" while cards wait. The signal
  is the count on the Tasks tab, a small pill in the third row of the head.
  The dock shows the filter and the Live dot. Requirements 037, 357 and 219
  ask for each of these; together they leave an unpinned Home without a
  worded answer to "does anything need me". 389 decides that the bottom bar
  shows the to-do total of 388; neither is built on `13afc938`. Once they
  are, the bar gives the number on every screen, and this item is only about
  Home itself.
- **What changes:** while something waits, Home shows the "waits on you"
  tile that 333 gave it, pinned or not. Proposal in `homeScreen()`
  (`page-home.js`).
- **What it is good for:** one look answers the question on every width,
  without knowing where the badge sits and without setting up pins first.
- **Size:** M. Draft: [home-says-what-waits.md](home-says-what-waits.md).

### 5. The queue sheet starts with the answer

- **Who is stuck where:** the operator who wonders why a queued job does not
  start. The card gives a one-line reason, as 299 asks; the rest is one
  click away. The sheet stands 0.3 s after the click and starts with the
  resource block; Waited, ETA, Reason and Why here stand below it, partly
  below the fold. It names the ETA twice from two sources. The word "null",
  which the sheet printed on `895030c`, is gone on `13afc938`.
- **What changes:** the sheet starts with waited, time left, reason and why
  here; the resources follow. One ETA. Proposal in `queueSheet()` and
  `queueSheetTune()` (`queue/sheet.js`).
- **What it is good for:** one click answers "why" and "how long" without
  scrolling.
- **Size:** S for the second ETA, M for the order.
  Draft: [queue-sheet-answers-first.md](queue-sheet-answers-first.md).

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
- **Size:** S, done.

### 7. A failed command looks like a failure

- **Who is stuck where:** the operator who looks for the command that
  failed. The row is under Tasks, Operator, the chip "Failed". The count on
  the Tasks tab says 3 while four rows wait: the failed one is not counted.
  The whole row is drawn grey and faded, so the "failed" pill and the error
  text are the quietest things on the screen.
- **What changes:** a failed row keeps its colours, and its error text
  stands in the tone for failures at the size of body text. Today
  `li[data-blocked]` greys every blocked row (`style-tasks.css`), and a failed row has no mark of its own to exempt it; `inboxItem()` in
  `page-inbox.js` would give it one. The chip "Failed" is tinted while it
  counts more than zero.
- **What it is good for:** a failure is seen before it is searched.
- **Size:** S.

### 8. The focus ring shows on panels, on the banner and on the sky

- **Who is stuck where:** the operator who works with the keyboard, which the
  hub invites with its shortcuts. The ring measured 1.1:1 on the dusk sky and
  1.3:1 on the alarm banner, and boxes that clip their content cut it off:
  repository rows, diff heads, radio rows, the phone toolbar.
- **What changes:** done here: the ring lies between two bands of the page
  tone, also around a pinned tile of Home and a tile of Controls; controls
  inside a clipping box draw it inside themselves, and a link in a text gets
  the ring without the band (`style-base.css`, `style-ui.css`,
  `style-frame.css`). The tests hold it on nine screens; the other screens
  were measured once. The nodes of the charts mark their focus in the drawing
  and were not measured.
  Still open: Match.
  The rings of Reject, Later, Accept and the deck tokens still stand on the
  sky (1.1:1), and the side tokens are cut by their strip
  (`style-match.css`).
- **What it is good for:** outside Match the keyboard user sees which control
  they are on, on every backdrop.
- **Size:** S, done.

### 9. Small controls can be hit

- **Who is stuck where:** the operator with a thumb or an unsteady pointer.
  Four controls were under 24 px without spare room: the filter funnel in
  the dock (29×21), the count on a tab (22×20), the caret beside Deny
  (22×24) and the page dots of the board (12×12, 4 px apart).
- **What changes:** done here: the first three reach 24 px; the dots keep
  their size and stand 24 px apart (`style-funnel.css`, `style-base.css`,
  `style-inbox.css`, `style-tabs.css`). WCAG 2.5.8 holds for them.
- **What it is good for:** fewer wrong hits on the controls beside them.
- **Size:** S, done.

### 10. Page dots show on what they lie on

- **Who is stuck where:** the operator who pages through the board. An
  empty page dot was a ring in the tone of a line: 1.6:1 on a panel, where
  3:1 is asked for the outline of a control.
- **What changes:** done here: the ring takes the faint text tone, 4.1:1 in
  the dark and 4.7:1 in the light theme (`style-tabs.css`).
- **What it is good for:** the dots show how many pages there are, also
  without reading the count beside them.
- **Size:** S, done.

### The journeys in numbers

| Journey | Actions | Waits | Moments of doubt |
| --- | --- | --- | --- |
| a. Approve or reject a commit card (1366×768) | 3: E, E, Accept. Reject: 2 and a text | 0.3 s into the detail view, 0.4 s to the next card | 3: why is Accept faded, where is the diff, has it run now |
| b. Answer a question with several options | 1 click on an option | 0.4 s | 1: not every option is in sight at 768 px |
| c. Why does a queued job wait, and how long | 1 click on the card | 0.3 s until the sheet stands | 2: the answer stands below the resources; two ETAs |
| d. Read a radio call and reply | 1 to read; Reply, text, send | none | 1 on the phone: the message is cut in the row and whole one tap later |
| e. Find a failed command and its error | 3: Tasks, Operator, Failed | none | 2: the tab count leaves it out; the row is grey |
| f. Phone: does anything need me, in five seconds | 0 | none | 2: Home says "Nothing pinned yet"; the count is a small pill |

### What was checked and holds

The first two points were checked on `895030c` only.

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
  1280 px and unreadable at 390 px; the nodes of the artifacts orbit are 5 to
  8 px wide targets (`orbit()` and `chord()` in `page-graph-charts.js`).
- Swimlane and burn chart: at 390 px the chart shrinks to a strip whose axis
  nobody can read (`swimlane()` in `page-graph-charts.js`).
- Organigram: at 1280 px and 390 px the lower offices are cut by the edge of
  the panel.
- Board at 1280 px: a card shows "wor…" and "Show th…", and the column head
  "Changes requested" breaks inside a word; nine columns share the width.
- Board and Gantt legends are sentences; on the phone the Board legend takes
  seven lines before the first card.
- Agents tree on the phone: the graph is cut at both edges.
- Key sheet on the phone: two actions a page, 106 pages, and the button that
  adds a binding is a bar across the row.
- Audit: the search field stands below the two filters, so the dock takes two
  rows; on the phone both are cut at the right edge.
- Two counts on one screen: the Tasks tab says 3 and the dock says "4 cards
  wait" (`drawTasksPill()` in `page-screens.js`, `drawMatch()` in
  `page-match.js`). 388 decides one model for every count; it is not built.
- Audit as a timeline: the ring of a mark at the very end is cut by the edge
  of the lanes (`.rows-lanes` in `style-rows.css`).
- At 1280 px the ground of a Tasks view ends in the middle of the compass
  letters of the sky.
- Under 4.5:1 on every sky, so no matter of the plate: the switched-off
  legend chips of the burn chart (2.7:1 in the dark, 2.3:1 in the light theme)
  and, in the light theme, the green pills "running" and "WSJF" of the list,
  "Crons" of the Stream and "Newsletter" of the radio (4.2:1) and the letter R of RASCI
  (4.3:1).

## Part 2: Every Screen

Verdicts: **good** needs nothing. **fixed** was a fault and is fixed on this
branch. **open** has a fault that is written up in Part 1; the number names
the item, "s" the list of smaller things. The columns 1280 and 390 are the
widths of the window in pixels.

| Screen | 1280 | 390 |
| --- | --- | --- |
| home | open 4: calm empty state, but it does not say that two cards wait | open 4; the head takes three rows, the banner cuts its text as 004 asks |
| stream | good: fourteen entries in one list, clear order | good: the same list, names cut to the arrow |
| stream-audit | open s: the dock takes two rows | open s: the filters are cut at the right edge |
| tasks-operator | fixed 2 and 9: heading, link, filter row and pager stood on the sky | fixed 2 and 9 |
| tasks-match | open 3: the buttons and the strip take more room than the card | open 3 |
| tasks-queue | good: clear empty state | good |
| tasks-list | fixed 2: the pager stood on the sky | fixed 2 |
| tasks-board | fixed 2, 9 and 10; open s: card text cut | fixed 2, 9 and 10; open s: seven lines of legend before the first card |
| tasks-rasci | fixed 2: the legend stood on the sky | fixed 2; the last column is reached by scrolling |
| tasks-gantt | fixed 2: the legend stood on the sky | fixed 2 |
| tasks-burn | fixed 2: the whole chart stood on the sky | fixed 2; open s: the axis is unreadable |
| tasks-graph | fixed 2: the count stood on the sky | fixed 2 |
| tasks-3d | good | good |
| rules | fixed 8: the focus ring of a tile stood on the sky | fixed 8; one column, the last tile reached by scrolling |
| rules-rules | fixed 6: white on the green button was 2.2:1 | fixed 6 |
| rules-keys | fixed 2: the whole sheet stood on the sky | fixed 2; open s: 106 pages |
| radio | fixed 6: white on the green and red buttons was 2.2:1 to 2.5:1 | fixed 6; the rows cut the message as 004 asks, see Part 3 |
| agents-orbit | open s: labels about 6 px | open s: labels unreadable |
| agents-chord | open s: labels about 6 px | open s: labels unreadable |
| agents-swimlane | good: lanes and times clear | open s: the chart shrinks to an unreadable strip |
| agents-tree | good: tree and list agree | open s: the tree is cut at both edges |
| agents-3d | good | good |
| agents-hierarchy | open s: the lower offices are cut | open s: cut at the bottom |
| artifacts-orbit | open s: nodes of 5 to 8 px, labels about 6 px | open s: labels unreadable |
| artifacts-chord | open s: labels about 6 px | open s: labels unreadable |
| artifacts-swimlane | open s: empty lanes without a word | open s: the chart shrinks to an unreadable strip |
| artifacts-tree | good; fixed 8: the focus ring of a row was cut | good |
| artifacts-3d | good | good |
| resources | good: charts, then accounts with a clear empty state | good |

## Part 3: Requirements That Hurt, and Open Questions

### Requirements that hurt

Each of these stands in the requirement whose number it carries and is
therefore no finding. They are named once, because the review met them.

- **Symbols over words, explanations in the tooltip (306, 292, 295):** a
  faded button cannot say why it is faded. The reason lives where a phone has
  no hover and a keyboard user sees it only on focus.
- **The number of unseen files stands in the tooltip of Accept (321):** 321
  took the place of the visible counter "n/m seen" that 244 had asked for.
  Journey a met the faded button without a word, and a phone has no hover for
  the tooltip.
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
- **Leaf pages without scrolling (293):** on the phone the key sheet turns
  into 106 pages of two actions.
- **Quiet tooltip glass (291):** a tooltip over a bright part of the page
  fell below 4.5:1 in the measurement.
- **The sky as the page (002):** every text that is not on a plate reads
  differently by the hour. The new test guards the Tasks views and the key
  sheet; other bare text can come back unseen.

### Open questions

1. Shall the normal size of a Match card show the diff on a laptop, or is
   the full size (Shift+F) the intended way there?
2. The ground under a Tasks view is new and touches decision 3 of 199: "a
   lane loses its outer frame", with the criterion "No lane draws an outer
   border or background frame". A lane there is a screen of the hub, and 199
   took the box away that 037 had left to the other screens. The ground has
   no border and no shadow, but it is a background, because the words need
   one: without it muted text falls to 1.1:1 at dusk. Is that ground wanted,
   or shall the words get their contrast in another way? If it is wanted,
   199 needs the exception. It fills its whole page, also when the view holds
   five rows; shall it end below its content instead?
3. Shall a failed row count on the Tasks tab? 388 lists the sources of the
   to-do count and does not name failed rows.
4. Do the breathing presence dots stop under reduced motion? Not measured
   here.
