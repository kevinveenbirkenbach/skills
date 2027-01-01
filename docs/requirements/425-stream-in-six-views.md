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

- [x] Lines shows at least 30 entries on one page at 1920×1310, and at least
      14 at 1366×768 (`tests/e2e/test_rows_fill_height_e2e.py`
      `test_chromium_the_start_view_holds_at_least_30_entries_at_1920x1310_and_14_at_1366x768`).
- [x] In every view at 1920×1080, 1366×768 and 390×844 the lower edge of the
      box lies within 16 px of the bottom bar, and neither the document nor
      the box scrolls (`tests/e2e/test_rows_six_views_e2e.py`
      `test_chromium_every_view_reaches_the_bottom_bar_and_nothing_scrolls`).
- [x] On every page but the last, the room left under the last entry is
      smaller than the next entry would take
      (`tests/e2e/test_rows_fill_height_e2e.py`
      `test_chromium_a_page_ends_where_the_height_ends_and_the_box_reaches_the_bottom_bar_on_every_page`).
- [x] Turning the page leaves ◀ and ▶ where they were
      (`tests/e2e/test_rows_views_hold_e2e.py`
      `test_chromium_each_view_of_the_stream_shows_what_its_name_promises_and_turning_a_page_moves_no_arrow`).
- [x] Paging reaches every loaded entry; no note says that older loaded
      entries are hidden (`tests/e2e/test_rows_six_views_e2e.py`
      `test_chromium_the_six_views_hold_the_same_entries_and_mark_the_waiting_ones`).

### Views

- [x] One group of icon buttons in the page bar switches the six views, each
      with a name for screen readers and a tooltip; V opens the next view as
      on Tasks and Artifacts, Shift+V the one before
      (`tests/e2e/test_rows_views_hold_e2e.py`
      `test_chromium_each_view_of_the_stream_shows_what_its_name_promises_and_turning_a_page_moves_no_arrow`
      and `tests/e2e/test_rows_keyboard_e2e.py`).
- [x] A reload opens each sub-view in the view picked there last
      (`tests/e2e/test_rows_views_hold_e2e.py`
      `test_chromium_a_reload_opens_each_sub_view_in_the_view_picked_there_last`).
- [x] Lines shows time, face, sender and recipient, kind and text on one
      line; click and Enter open the whole entry in place, Escape closes it
      (`tests/e2e/test_rows_views_hold_e2e.py`
      `test_chromium_each_view_of_the_stream_shows_what_its_name_promises_and_turning_a_page_moves_no_arrow`
      and `tests/e2e/test_rows_keyboard_e2e.py`).
- [x] List and content: the arrow keys move through the list and the right
      side follows; under 900 px it behaves as Lines
      (`tests/e2e/test_rows_keyboard_e2e.py`
      `test_chromium_the_keyboard_opens_an_entry_and_walks_the_views_on_a_large_screen_and_a_phone`).
- [x] Cards are at least 420 px wide, as many side by side as fit
      (`tests/e2e/test_rows_views_hold_e2e.py`
      `test_chromium_each_view_of_the_stream_shows_what_its_name_promises_and_turning_a_page_moves_no_arrow`).
- [x] Grouped counts the entries since the group was opened last and shows
      its newest text; opening a group lists its entries as lines
      (`tests/e2e/test_rows_agents_e2e.py`
      `test_chromium_grouped_counts_what_came_since_a_group_was_opened_last_and_a_reload_keeps_it`
      and `tests/e2e/test_rows_views_hold_e2e.py`
      `test_chromium_each_view_of_the_audit_shows_what_its_name_promises_and_a_group_shows_its_newest_text`).
- [x] Columns orders the agents by their newest entry; agents beyond the
      width are reached with ◀ and ▶ (`tests/e2e/test_rows_views_hold_e2e.py`
      `test_chromium_each_view_of_the_stream_shows_what_its_name_promises_and_turning_a_page_moves_no_arrow`
      and `tests/test_hub_rowviews.py`
      `test_groups_keep_the_order_of_the_newest_entry_and_the_order_inside`).
- [x] Timeline covers the picked time range; marks that would overlap become
      one mark with a number; a mark opens its entries
      (`tests/e2e/test_rows_views_hold_e2e.py`
      `test_chromium_the_timeline_covers_the_picked_time_and_another_pick_moves_its_marks`
      and `tests/test_hub_rowviews.py`
      `test_marks_that_would_overlap_become_one_and_every_entry_stays_in_exactly_one_mark`).
- [x] Audit offers the same six views with the actor in the agent's place,
      and still warns about a broken chain
      (`tests/e2e/test_rows_six_views_e2e.py` and
      `tests/e2e/test_audit_tab_e2e.py`
      `test_chromium_the_audit_tab_filters_opens_a_payload_and_flags_the_tampered_row_and_data_lists_the_databases`).
- [x] With the same filter, search and time range, the six views hold the
      same set of entries (`tests/e2e/test_rows_six_views_e2e.py`
      `test_chromium_the_six_views_hold_the_same_entries_and_mark_the_waiting_ones` and
      `tests/e2e/test_rows_views_hold_e2e.py`
      `test_chromium_the_six_views_hold_the_same_entries_under_one_search_one_kind_and_one_time_range`).
- [x] An entry that waits for the operator is marked in all six, and each of
      its actions works from all six (`tests/e2e/test_rows_views_hold_e2e.py`
      `test_chromium_an_entry_that_waits_offers_the_same_actions_in_reach_in_all_six_views` and
      `test_chromium_in_each_view_one_entry_of_each_kind_is_granted_and_another_denied_by_a_click`).

### Comfort

- [x] Every view works with the keyboard alone; after a poll the focus is on
      the same entry and stays visible (`tests/e2e/test_rows_keyboard_e2e.py`
      and `tests/e2e/test_rows_steady_e2e.py`
      `test_chromium_a_poll_without_news_rebuilds_no_row_and_news_leaves_the_focus_on_its_entry`).
- [x] With reduced motion nothing slides or fades
      (`tests/e2e/test_rows_steady_e2e.py`
      `test_chromium_reduced_motion_moves_nothing`).
- [x] A poll without news rebuilds no row, and a page holds no more rows in
      the document than it shows, also with 5000 loaded entries
      (`tests/e2e/test_rows_steady_e2e.py`
      `test_chromium_a_poll_without_news_rebuilds_no_row_and_news_leaves_the_focus_on_its_entry`
      and
      `test_chromium_with_5000_loaded_entries_the_document_holds_only_the_rows_shown`).

### Tests

- Unit:
  - [x] page ends for equal and unequal heights; groups, columns, lanes and
        merged marks from made-up entries; an unknown remembered view opens
        Lines (`tests/test_hub_rowviews.py`).
- Integration:
  - n/a: the rows already reach the page.
- E2E:
  - [x] Chromium at 1920, 1366 and 390 pixels: height, density, switch,
        memory, keyboard, waiting entry and equal sets for the six views on
        Stream and on Audit; (`tests/e2e/test_rows_fill_height_e2e.py`,
        `test_rows_six_views_e2e.py`, `test_rows_views_hold_e2e.py`,
        `test_rows_keyboard_e2e.py` and `test_rows_steady_e2e.py`)
  - [x] negative control: with the fixed page size of today the test on the
        room left fails (`tests/e2e/test_rows_fill_height_e2e.py`
        `test_chromium_negative_control_a_fixed_page_size_leaves_room_for_the_next_entry`).
