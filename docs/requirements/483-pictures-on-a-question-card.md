# 483 - Pictures on a Question Card

## User Story

As the operator, I want to see the pictures a question is about on its card, so that I can
choose between designs without opening another page.

Evidence: on 26 December 2026 three design questions carried links to pages with the
pictures, because a card shows text and Markdown only and turns a picture into its text.

## Decisions (asked for by the operator on 2026-12-26 in the chat with Design, passed on by Design)

1. **Rendered pictures show directly on the Match card.**

## Decisions of the agent (operator-confirmed 2026-12-26, answer `a82d638a9dda6a29`; do not re-litigate)

1. **Where**: `decision_request` takes an optional list of pictures per option and per card.
   Each has a local path and a text that says what it shows; without the text the call is
   refused. A path helps only an agent on the computer of the hub, so pictures come from
   those agents first; one elsewhere ([318](318-external-agents.md)) sends its question
   without, until a way to send the bytes is settled (issue 94).
2. **Formats**: PNG, JPEG and WebP, recognized by content and not by name. No SVG, because it
   can carry a program. Changed files in a commit card stay with
   [336](336-image-diffs.md).
3. **The hub copies the picture when the card is sent.** A file that changes later changes no
   card. What the operator signs holds the digest of each picture.
4. **Limits**: 2 MB per picture, 12 per card. A picture above a limit refuses the call with
   the limit and the size.
5. **How they look**: small beside their option, one key or click shows one large, the arrow
   keys go to the next. Two options can stand side by side.
6. **Pictures leave with their card**, at the time [477](477-card-pages-leave-after-a-while.md)
   sets.
7. **Only what the sender may read.** The path is resolved, a link out of the allowed folders
   is refused, and data about place and camera is removed from the copy.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🖼️ A · Send"]
        A1["📨 Card with pictures"] --> A2["🔎 Format, size, path"]
        A2 --> A3["🗃️ Copy and digest"]
        A3 --> A4{"🧪 Bad files refused?"}
        A4 -- "🔴 no: fix" --> A2
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["👀 B · Show"]
        B1["🃏 Small beside the option"] --> B2["🔍 Large on one key"]
        B2 --> B3{"💬 Operator feedback?"}
        B3 -- "✏️ changes" --> B1
    end
    B3 -- "👍 fits" --> D1["🏁 Commit with the operator's OK"]
```

## Acceptance Criteria

### Send

- [x] A card with one picture per option shows each beside its option.
      (`test_match_pictures_e2e.py`:
      `test_chromium_small_beside_the_option_large_by_key_and_click_and_the_answer_so_far_stays`;
      a Yes/No card has no option rows and names the option under each picture:
      `test_chromium_a_yes_or_no_card_shows_its_pictures_and_loads_nothing_from_outside`)
- [x] A file with a wrong format, above a limit, without a text or behind a link out of the
      allowed folders is refused with the reason, and no card appears.
      (`test_hub_pictures.py`:
      `test_a_bad_picture_refuses_the_whole_card_with_the_reason`,
      `test_each_limit_holds_at_its_value_and_refuses_above_it`)
- [x] A file replaced after sending leaves the card unchanged.
      (`test_hub_pictures.py`:
      `test_a_file_replaced_after_sending_changes_no_card_and_the_signed_answer_holds_every_digest`)
- [x] The signed answer holds the digest of every picture shown.
      (the same test, and in the browser `test_match_pictures_e2e.py`:
      `test_chromium_a_pick_signs_the_pictures_it_showed`; a picture the page never showed is
      never signed: `test_chromium_a_pick_while_a_picture_still_loads_is_never_signed` and
      `test_chromium_a_pick_with_a_failed_picture_is_not_signed_after_a_reload_either`)

### Show

- [x] A picture opens large and closes again with the keyboard alone, and the choice made so
      far stays.
      (`test_match_pictures_e2e.py`:
      `test_chromium_small_beside_the_option_large_by_key_and_click_and_the_answer_so_far_stays`)
- [x] The card loads nothing from outside the hub.
      (`test_match_pictures_e2e.py`:
      `test_chromium_a_yes_or_no_card_shows_its_pictures_and_loads_nothing_from_outside`)
- [x] A screen reader reads the text of each picture.
      (the text is the name of the small picture and the alternative text of
      both, read by the same two tests)
- [x] A card without pictures looks as before.
      (`test_hub_pictures.py`: `test_a_card_without_pictures_is_as_before`;
      `test_match_card_layout_e2e.py` unchanged)

### Tests

- Unit:
  - [x] Each format by content; a renamed SVG; each limit at and above its value; a link out
        of the folder; the copy without data about the place.
        (`test_picture_bytes.py` and `test_hub_pictures.py`)
- Integration:
  - [x] Send, replace the file, answer, compare the digest.
        (`test_hub_pictures.py`:
        `test_a_file_replaced_after_sending_changes_no_card_and_the_signed_answer_holds_every_digest`)
- E2E:
  - [x] Three options with pictures at three widths, light and dark, with keyboard and with
        gamepad.
        (`test_match_pictures_e2e.py`, the gamepad in
        `test_chromium_a_gamepad_opens_and_turns_the_pictures_and_decides_nothing`)
