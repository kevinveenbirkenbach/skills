# 425 - Stream in Six Views

## User Story

One person watches fourteen agents and opens Stream to see what just
happened, but four or five entries fill the page while a third of the window
stays empty. After this change about 35 entries fit on one page, the list
always reaches down to the bottom bar, and one button shows the same entries
in six different ways. So they find the one message that matters in seconds
instead of turning 75 pages.

As the operator, I want everything under Stream dense, as tall as the window
and in the view that fits my question, so that one look tells me what
happened.

## Decisions (operator-confirmed 2026-12-22, cards `2b668f0eda179af3` and `e3633e072e83ea84`; do not re-litigate)

1. **Six views of the same entries**, for every sub-view of Stream, Audit
   included:
   - **Lines**: one entry per line, the start view;
   - **List and content**: the lines on the left, the whole entry on the
     right, as in a mail program;
   - **Cards**: the cards of today, tighter, side by side on a wide window;
   - **Grouped**: one line per agent with the number of new entries, opened
     by a click;
   - **Columns**: one column per agent, the newest entry on top;
   - **Timeline**: one lane per agent, a mark for each moment.
2. **One line per entry**: a long text is cut to one line, a click or Enter
   opens the rest in place. Rejected: up to three lines (half as many
   entries on a page), the whole text at once (one entry takes half a page).
3. **The full height, always**: the box reaches from the top bar to the
   bottom bar in every view and at every window size. This amends decision 2
   of requirement 293: the pages stay, without scrolling, but a page ends
   where the height ends, not after a fixed number of rows. Today one tall
   entry shrinks every page, because all pages hold the same number.
4. **The view is remembered** per sub-view, so Radio may open as columns
   while Transcripts opens grouped.
5. **One source**: every view draws the rows the filters, the search and the
   time range already leave; no view asks the hub on its own. Rejected: an
   endpoint per view, which would let two views disagree.
6. **Nothing new to sign**: an entry that waits for the operator is marked in
   every view and offers the actions it has today, no more and no fewer.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["🃏 Six mock-ups and the text length on two cards"] --> P2{"✅ Operator picks?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📏 A · Height"]
        A1["📐 Page ends where the height ends"] --> A2["🧱 Box from top bar to bottom bar, pager fixed at its lower edge"]
        A2 --> A3{"🧪 Unit and browser green at three sizes?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["👁️ B · Views"]
        B1["🧩 One row model for stream entries and audit rows"] --> B2["🔀 Switch, memory and key"]
        B2 --> B3["📋 Lines, list and content, cards, grouped, columns, timeline"]
        B3 --> B4{"🧪 Same entries in all six?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on pictures of each view?"}
        BF -- "✏️ changes" --> B3
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Height and density

- [ ] Lines shows at least 30 entries on one page at 1920×1310, and at least
      14 at 1366×768.
- [ ] In every view at 1920×1080, 1366×768 and 390×844 the lower edge of the
      box lies within 16 px of the bottom bar, and neither the document nor
      the box scrolls.
- [ ] On every page but the last, the room left under the last entry is
      smaller than the next entry would take.
- [ ] Turning the page leaves ◀ and ▶ where they were.
- [ ] Paging reaches every loaded entry; no note says that older loaded
      entries are hidden.

### Views

- [ ] One group of icon buttons in the page bar switches the six views, each
      with a name for screen readers and a tooltip; V opens the next view as
      on Tasks and Artifacts, Shift+V the one before.
- [ ] A reload opens each sub-view in the view picked there last.
- [ ] Lines shows time, face, sender and recipient, kind and text on one
      line; click and Enter open the whole entry in place, Escape closes it.
- [ ] List and content: the arrow keys move through the list and the right
      side follows; under 900 px it behaves as Lines.
- [ ] Cards are at least 420 px wide, as many side by side as fit.
- [ ] Grouped counts the entries since the group was opened last and shows
      its newest text; opening a group lists its entries as lines.
- [ ] Columns orders the agents by their newest entry; agents beyond the
      width are reached with ◀ and ▶.
- [ ] Timeline covers the picked time range; marks that would overlap become
      one mark with a number; a mark opens its entries.
- [ ] Audit offers the same six views with the actor in the agent's place,
      and still warns about a broken chain.
- [ ] With the same filter, search and time range, the six views hold the
      same set of entries.
- [ ] An entry that waits for the operator is marked in all six, and each of
      its actions works from all six.

### Comfort

- [ ] Every view works with the keyboard alone; after a poll the focus is on
      the same entry and stays visible.
- [ ] With reduced motion nothing slides or fades.
- [ ] A poll without news rebuilds no row, and a page holds no more rows in
      the document than it shows, also with 5000 loaded entries.

### Tests

- Unit:
  - [ ] page ends for equal and unequal heights; groups, columns, lanes and
        merged marks from made-up entries; an unknown remembered view opens
        Lines.
- Integration:
  - n/a: the rows already reach the page.
- E2E:
  - [ ] Chromium at 1920, 1366 and 390 pixels: height, density, switch,
        memory, keyboard, waiting entry and equal sets for the six views on
        Stream and on Audit;
  - [ ] negative control: with the fixed page size of today the test on the
        room left fails.
