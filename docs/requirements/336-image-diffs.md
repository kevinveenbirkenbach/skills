# 336 - Image Diffs

## User Story

As the operator, I want every changed image in a commit card, a file view and a review page to show as a picture, before and after side by side, in every image format, so that I can judge an image change instead of approving a folded "binary" line. Decision 3
says what "every" means: the formats a browser shows.

## Decisions (operator-confirmed 2026-12-12; do not re-litigate)

1. **All image formats**: WebP and every other image format show when they
   change, not only the formats a browser renders natively.
   Narrowed by decision 3.
2. **Order**: implemented only after the hub requirements line 160-335 is
   pushed and installed; this document lands with that line, its code
   after it.
3. **What a browser shows** (operator, 2026-12-29, in the order for this work): a changed picture shows in the formats a
   browser shows by itself. Of every other file the card names the name, the size and the
   checksum. No new library comes in, so nothing is converted. The safety rules of default 4
   stand.

## Defaults (agent, 2026-12-12; the operator may change them before the build)

1. **Where**: the hub's commit card diff (Match), its file mode and the
   review page of an approval; a changed image replaces the ℹ️ binary fold
   of requirement 241 with a preview. The `pkgmgr review` page is the
   package manager's own code: the same requirement goes to PKGMGR as a
   proposal, it is not built here.
2. **Formats**: the formats a browser renders (PNG, JPEG, GIF, WebP,
   BMP, ICO, SVG) show as they are; every other file (AVIF, TIFF, HEIC, PSD, a
   font, an archive, ...) shows its name, its size and its sha256; a file
   named like a picture that holds none shows them with the reason.
3. **Layout**: added shows the new image, deleted the old one, modified
   both side by side with dimensions, byte size and a difference toggle
   (swipe and onion skin); animated formats play on hover only.
4. **Safety**: SVG renders only through `<img>` (no inline SVG, so no
   script runs); the hub serves a preview from the blob of the reviewed
   tree by its object id, with the content type of its sniffed format,
   `X-Content-Type-Options: nosniff` and a size cap per image; the
   approval digest stays over the blob ids, so a preview never changes
   what the passkey signs.

## As built

- **The way of a picture**: the host reads the old and the new content out of git beside the
  diff (`client/imagesides.py`) and sends both with the card. No digest covers them, so the
  signature is the same with and without them. The hub takes a picture only if it is the one
  the card names: the signed side by the size and the sha256 in its diff entry, the other side
  by its git object id, an SVG by the text the digest covers. A request with any other picture
  is refused.
- **Which side the passkey signs**: the picture after the change, or the one before of a
  deleted file. The page compares it once more with the signed sha256. The other side stands
  there "for comparison, not signed".
- **Limits**: one side holds at most 2 MiB (`IMAGE_LIMIT`) and at most `PIXEL_LIMIT` pixels.
  The largest size a picture names anywhere counts, also of one frame or one icon in it.
  A larger one shows its size, its checksum or git object id and the reason. Pictures use only
  the room the diff leaves in the request; what does not fit is named the same way.
- **An AVIF** shows its name, size and checksum with the reason: can hold a larger picture than it names, so a card does not draw one.
- **An SVG** shows as a picture above its text diff, never as part of the page. One with a
  masked line or a hidden character shows its text alone. So does one a browser could not
  take, with the reason (`drawings.py`): a few lines can name one part of a drawing over and
  over until it holds millions, so the hub counts first what the browser would draw at most:
  parts, letters, dashed lines and filters. The limits stand at the top of that file and were
  measured in Chromium. The count takes only what it can follow with certainty: plain names
  of parts, the usual functions of a style, quick filters. A drawing with anything else shows
  its text alone, also one that embeds another file, declares its own names, holds a page or
  fills shapes with a pattern.
- **A moving picture** stands still until it is pointed at or focused, an SVG with an
  animation too.
- **Keyboard**: `Z` goes to the views of the first changed picture in an open file, Tab and
  Shift+Tab go through the views and the slider, Enter picks a view, the arrow keys move the
  slider.
- **After the decision** the hub deletes the pictures of the card.
- **Not covered**: the preview of a merge and the files of a pull request send no pictures;
  they name the file, its size and its checksum as before.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written with the line"] --> P2{"🚀 Line pushed and installed?"}
        P2 -- "⏳ not yet" --> P2
    end
    P2 -- "✅ yes" --> A1
    subgraph A["🖼️ A · Previews"]
        A1["🔎 Sniff the image format of each changed blob"] --> A2["🧱 Browser formats as they are, others by name, size and checksum"]
        A2 --> A3["🛡️ Serve by blob id, nosniff, size cap, SVG via img"]
        A3 --> A4{"🧪 Unit green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🃏 B · Card, file mode, review page"]
        B1["🪟 Before and after side by side, swipe and onion toggle"] --> B2{"🧪 E2E per format green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over; pkgmgr proposal to PKGMGR"]
```

## Acceptance Criteria

### Previews

- [x] A changed PNG, JPEG, GIF, WebP, BMP, ICO and SVG in a commit card shows as an image, not as the ℹ️ binary fold (e2e per format).
      Proof: `tests/e2e/test_image_diffs_e2e.py` `test_every_format_shows_before_and_after_and_the_three_views_work_by_keyboard`; `tests/test_diff_images.py` `test_every_format_travels_with_the_review_and_is_served_by_its_blob_id`, `test_a_picture_is_no_binary_fold_and_a_font_stays_one`.
- [x] A changed TIFF, HEIC or any other file no browser shows names its name, byte size and
      sha256; a file named like a picture that holds none shows them with the reason.
      Proof: `tests/test_diff_images.py` `test_what_a_browser_does_not_show_gets_a_reason_and_no_type`, `test_what_a_browser_does_not_show_is_not_served`; `tests/test_hub_operator_page.py` `test_a_review_card_shows_one_unified_block_per_file_expanded_collapsed_past_400_lines_and_binary_named_only`.
- [x] Added shows the new image, deleted the old one, modified both side by side with dimensions and byte size.
      Proof: `tests/test_hub_image_diff_page.py` `test_a_picture_is_held_against_the_signed_checksum_whatever_the_hub_says`; `tests/test_diff_images.py` `test_a_deleted_picture_is_held_against_its_old_side_and_an_added_one_against_its_new`.
- [x] The swipe and onion skin toggle changes the view of a modified image and is keyboard reachable.
      Proof: `tests/e2e/test_image_diffs_e2e.py` `test_every_format_shows_before_and_after_and_the_three_views_work_by_keyboard`; `tests/test_hub_image_diff_page.py` `test_the_picture_key_opens_a_sent_picture_first_and_else_goes_to_the_views_of_a_changed_one`, `test_the_view_buttons_keep_the_keys_that_press_and_leave_them_and_give_the_deck_the_others`.

### Safety

- [x] An SVG holding a script renders through `<img>` and the script does not run (e2e reads a flag the script would set).
      Proof: `tests/e2e/test_image_diffs_e2e.py` `test_every_format_shows_before_and_after_and_the_three_views_work_by_keyboard`.
- [x] A preview response carries the sniffed content type and `X-Content-Type-Options: nosniff`; a blob over the size cap is refused with its size.
      Proof: `tests/test_diff_images.py` `test_every_format_travels_with_the_review_and_is_served_by_its_blob_id`, `test_a_picture_over_the_cap_is_refused_with_its_size`.
- [x] A preview is served only for a blob id of the reviewed tree; any other id answers 404.
      Proof: `tests/test_diff_images.py` `test_only_a_blob_of_this_card_is_served`. The other side of a changed picture is a blob of the commit the diff is taken against.
- [x] The approval digest of a card with images is the same before and after this change for the same tree.
      Proof: `tests/test_diff_images.py` `test_the_signed_digest_and_the_commit_check_know_nothing_of_the_pictures`.
- [x] An SVG that would draw more parts than a browser takes, and a picture that hides its
      size in a frame, show their text or their facts with the reason.
      Proof: `tests/test_drawings.py`; `tests/test_diff_images.py` `test_the_largest_size_a_picture_names_anywhere_counts`, `test_an_svg_that_draws_itself_over_and_over_shows_its_text_and_is_not_served`.
- [x] A picture that is not the one its diff names is refused.
      Proof: `tests/test_diff_images.py` `test_the_side_the_note_names_must_be_exactly_that_content`, `test_an_old_side_that_is_not_what_its_id_names_is_refused`, `test_an_svg_must_be_the_text_the_signature_covers`.

### Tests

- Unit: format sniffing for every listed format, the reason for TIFF and HEIC, the size cap, the blob-id check, the unchanged approval digest.
- Integration: the preview route against a hub with a staged tree holding one image per format.
- E2E: a commit card, the file mode and the review page with an added, a deleted and a modified image per format, the toggle, and the SVG script check.
