# 336 - Image Diffs

## User Story

As the operator, I want every changed image in a commit card, a file view and a review page to show as a picture, before and after side by side, in every image format, so that I can judge an image change instead of approving a folded "binary" line.

## Decisions (operator-confirmed 2026-12-12; do not re-litigate)

1. **All image formats**: WebP and every other image format show when they
   change, not only the formats a browser renders natively.
2. **Order**: implemented only after the hub requirements line 160-335 is
   pushed and installed; this document lands with that line, its code
   after it.

## Defaults (agent, 2026-12-12; the operator may change them before the build)

1. **Where**: the hub's commit card diff (Match), its file mode and the
   review page of an approval; a changed image replaces the ℹ️ binary fold
   of requirement 241 with a preview. The `pkgmgr review` page is the
   package manager's own code: the same requirement goes to PKGMGR as a
   proposal, it is not built here.
2. **Formats**: the formats a browser renders (PNG, JPEG, GIF, WebP, AVIF,
   BMP, ICO, SVG) show as they are; every other image format (TIFF, HEIC,
   PSD, RAW, ...) shows as a PNG thumbnail the hub renders server-side;
   a file it cannot decode shows its format, size and sha256 with the
   reason.
3. **Layout**: added shows the new image, deleted the old one, modified
   both side by side with dimensions, byte size and a difference toggle
   (swipe and onion skin); animated formats play on hover only.
4. **Safety**: SVG renders only through `<img>` (no inline SVG, so no
   script runs); the hub serves a preview from the blob of the reviewed
   tree by its object id, with the content type of its sniffed format,
   `X-Content-Type-Options: nosniff` and a size cap per image; the
   approval digest stays over the blob ids, so a preview never changes
   what the passkey signs.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written with the line"] --> P2{"🚀 Line pushed and installed?"}
        P2 -- "⏳ not yet" --> P2
    end
    P2 -- "✅ yes" --> A1
    subgraph A["🖼️ A · Previews"]
        A1["🔎 Sniff the image format of each changed blob"] --> A2["🧱 Native formats as they are, others as server PNG thumbnails"]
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

- [ ] A changed PNG, JPEG, GIF, WebP, AVIF, BMP, ICO and SVG in a commit card shows as an image, not as the ℹ️ binary fold (e2e per format).
- [ ] A changed TIFF and HEIC show as PNG thumbnails rendered by the hub; a file the hub cannot decode shows format, byte size, sha256 and the reason.
- [ ] Added shows the new image, deleted the old one, modified both side by side with dimensions and byte size.
- [ ] The swipe and onion skin toggle changes the view of a modified image and is keyboard reachable.

### Safety

- [ ] An SVG holding a script renders through `<img>` and the script does not run (e2e reads a flag the script would set).
- [ ] A preview response carries the sniffed content type and `X-Content-Type-Options: nosniff`; a blob over the size cap is refused with its size.
- [ ] A preview is served only for a blob id of the reviewed tree; any other id answers 404.
- [ ] The approval digest of a card with images is the same before and after this change for the same tree.

### Tests

- Unit: format sniffing for every listed format, thumbnail rendering for TIFF and HEIC, the size cap, the blob-id check, the unchanged approval digest.
- Integration: the preview route against a hub with a staged tree holding one image per format.
- E2E: a commit card, the file mode and the review page with an added, a deleted and a modified image per format, the toggle, and the SVG script check.
