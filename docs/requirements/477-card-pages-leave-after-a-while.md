# 477 - Card Pages Leave After a While

## User Story

As the operator, I want the stored pages of answered cards to leave by themselves, so that
the hub does not fill the disk and nobody deletes in its folder by hand.

Evidence: on 2026-12-25 the folder of the pages held 15321 files with 4.2 GB, 3.0 GB of
them HTML pages. 655 MB were older than 30 days. The hub deletes sealed patches and whole
files once a card is answered, but never a page or a diff.

## Decisions (operator-confirmed 2026-12-25, decision 5a6afc1065288890, asked and checked by the coordinator)

1. **30 days**: the page of an answered card stays 30 days after the answer. Rejected: 90
   days; for ever.
2. **Signed answers stay for ever**, with everything that proves them.

## Decisions of the agent (operator-confirmed 2026-12-26, answer `a82d638a9dda6a29`; do not re-litigate)

1. **The clock starts with the answer**, not with the card. A card that was replaced or
   withdrawn counts from that moment. An open card keeps its page however old it is.
2. **Only the page and its diff wait 30 days**. What the hub deletes at the answer today,
   the sealed patches and the whole files, still goes at the answer. The question, the
   options, the pick, the signature and the checksum of what was shown stay for ever.
3. **The hub does it itself**, once a day and in small steps, so no page waits for it. The
   number of days is one value in the Controls. Rejected: a job of an agent, as no agent
   deletes in the store of the hub.
4. **A card whose page is gone says so** and shows question, answer and time. It is not an
   error.

At the pace of December the folder still settles at about 3.5 GB. Storing the pages
compressed would change that more than fewer days; it is not part of this document.

## Approach

```mermaid
flowchart TD
    P1["🕛 Once a day"] --> P2{"✅ Is the card answered?"}
    P2 -- "🔴 no" --> P5["📄 The page stays"]
    P2 -- "🟢 yes" --> P3{"📅 Answered more than 30 days ago?"}
    P3 -- "🔴 no" --> P5
    P3 -- "🟢 yes" --> P4["🧹 Page and diff go"]
    P4 --> P6["🔏 Question, answer and signature stay"]
```

## Acceptance Criteria

- [x] The page and the diff of a card answered 31 days ago are gone after the daily pass, those of one answered 29 days ago are there.
      (`test_hub_card_pages.py`,
      `test_the_page_and_the_diff_go_after_31_days_and_stay_for_29_while_an_open_card_keeps_its_page`)
- [x] The same holds for a card that was replaced or withdrawn 31 and 29 days ago.
      (`test_hub_card_pages.py`,
      `test_a_replaced_and_a_withdrawn_card_count_from_that_moment`)
- [x] The sealed patches and the whole files of a card are gone the moment it is answered.
      (`test_hub_file_mode.py`,
      `test_the_whole_files_are_deleted_with_the_sealed_patches_once_the_item_is_decided_or_expired`;
      `test_hub_review_withdraw.py`)
- [x] An open card of 60 days still opens with its page.
      (`test_hub_card_pages.py`,
      `test_the_page_and_the_diff_go_after_31_days_and_stay_for_29_while_an_open_card_keeps_its_page`;
      an approved one whose row still waits: `test_hub_deck_card_pages.py`)
- [x] The signature of an answer whose page is gone still checks out, for commit, decision, ask and rule cards.
      (`test_hub_card_pages.py`,
      `test_every_signature_still_checks_and_the_approved_review_still_counts_after_its_page_left`)
- [x] A review whose page is gone still counts for the commit it approved.
      (the same test asks the hub for the proof of the approved review)
- [x] Opening such a card shows question, answer, time and one line that the page is gone.
      (`test_card_page_gone_e2e.py`; `test_hub_card_pages.py`,
      `test_a_card_whose_page_left_opens_with_question_answer_and_time_and_an_unknown_one_is_404`)
- [x] A file nobody knows a card for goes after the same 30 days, counted from its last change.
      (`test_hub_card_pages.py`,
      `test_a_file_without_a_card_goes_after_its_last_change_and_nothing_else_is_touched`)
- [x] Another number of days in the Controls counts from the next pass on, and a smaller one needs the signature every other change of the Controls needs.
      (`test_hub_card_pages.py`,
      `test_fewer_days_need_the_signature_more_need_none_and_the_next_pass_counts_them`;
      `test_card_page_gone_e2e.py`,
      `test_chromium_fewer_days_are_signed_and_saved_on_the_hub_rules`)
- [x] While the pass runs on 15000 files, no answer of `/api/match` takes longer than one second.
      (`test_hub_card_pages.py`,
      `test_match_answers_within_a_second_while_the_pass_runs_on_15000_files`)
- [x] The first pass writes one line with the number of files and the space it freed.
      (`test_hub_card_pages.py`,
      `test_the_first_pass_writes_one_line_and_the_next_runs_a_day_later_also_over_a_restart`)

### Tests

- Unit:
  - [x] which files belong to a card, the edge at 30 days, a card without a date.
        (`test_hub_card_pages.py`)
- Integration:
  - [x] a store with open, fresh and old cards of every kind before and after the pass, then a check of every signature.
        (`test_hub_card_pages.py`)
- E2E:
  - [x] an old answered card opened from the audit page.
        (`test_card_page_gone_e2e.py`, Chromium at 1280 and 390 px)
