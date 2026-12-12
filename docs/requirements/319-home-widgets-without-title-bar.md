# 319 - Home Widgets Without a Title Bar

## User Story

As the operator, I want Home widgets without a title bar, their few
controls appearing only when I point at a widget, so that Home shows
content instead of chrome, and I can still bring the bar back for a widget
where I want it.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **No bar by default**: a widget shows no title bar. Today every tile
   carries a header with grip, title, open link and unpin
   (`page-home.js:565-572` `homeTile()`, `style-home.css:9` `.home-head`).
2. **Floating icon group**: a small group of drag, maximize and close
   appears at the top right on hover or focus.
3. **Title as tooltip**: the title shows only as the group's quiet
   tooltip. Rejected: a 6-px strip with a hover overlay, a thin 18-px
   bar.
4. **Bar on request, per widget**: a button restores the full bar; the
   choice is saved per widget.

5. **Stored beside the zoom** (proposal, operator may revise): the
   per-widget choice lives in `ViewStore` as `home.bar`, beside the zoom
   (`page-home.js` `home.zoom`).
6. **Restore in the context menu** (proposal, operator may revise): the
   restore button sits in the tile's right-click menu, since the group
   holds only drag, maximize and close.
7. **Touch** (proposal, operator may revise): without hover the group
   shows after a first tap on the widget.
8. **Head slot** (proposal, operator may revise): controls that panels
   hand the tile (`page-home.js` `homeHeadSlot()`) join the floating group
   without a bar and the bar with one.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🪟 A · Bar-less tile"]
        A1["🗑️ Header hidden by default"] --> A2["🎛️ Floating drag, maximize, close"]
        A2 --> A3["💬 Title as quiet tooltip"]
        A3 --> A4{"🧪 Node probes + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots, hover and rest?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["📌 B · Bar on request"]
        B1["🔘 Restore-bar button"] --> B2["💾 Saved per widget"]
        B2 --> B3{"🧪 Persistence E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Bar-less tile

- [x] A new tile renders no visible `.home-head`; its body starts at the
      tile's top edge.
- [x] At rest the icon group is not visible (`opacity: 0` and no pointer
      events); hovering the tile or focusing anything in it shows it at
      the top right.
- [x] The group holds exactly drag, maximize and close, each an icon with
      a quiet tooltip and an `aria-label`.
- [x] The title appears only as the quiet tooltip of the group and as the
      tile's accessible name; no other text of the title shows.
- [x] Drag, resize, keyboard move and the zoom keys still work
      (`page-home.js:461` `homeGrab()`, `:510` `homeKeys()`).

### Bar on request

- [x] The restore button brings back the full bar with grip, title, open
      and unpin; a second press hides it again.
- [x] After a reload each tile keeps its own choice; two tiles can differ.

### Tests

- Unit: node probes for the tile at rest, on hover and on focus, the icon
  group's content, the title tooltip and accessible name, the bar toggle
  state; each with a negative control (a visible header at rest fails).
- Integration: the saved bar choice round-trips through the view store
  for two tiles with different choices.
- E2E: `tests/e2e/test_home_frame_e2e.py` (`make e2e`) extended: Home
  with three tiles shows no bar at rest, the group appears on hover and on
  keyboard focus, the restore button shows the bar on one tile only and
  survives a reload; 306 design check green at 900 and 1440 px.
