# 219 - App Frame

## User Story

As the operator, I want one calm frame around every page: my avatar top left,
the actions top right, the page's own toolbar bottom left and the status
strip bottom right, so that the page container holds only content.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Top left: the avatar only**: the operator's avatar takes the place of
   the purple logo; a click opens Account (223). "Orchestrator" and the
   "Night · facing S" line leave the header; the sun line becomes a field of
   the status strip (220). Rejected: text beside the avatar, tooltip only.
2. **Top right: every action**: Grant, radio, chat, recycle (master
   cleanup), command palette, settings, the filter funnel and the hidden
   eye (221) move from the bottom right to the top right of the header.
3. **Bottom bar**: one bar on every page. Left: the current page's sub
   toolbar (Controls tabs, Stream views, Artifacts view switch and search,
   Tasks views and search, Resources toolbar), filling the whole left side.
   Right: the status strip (220), filling the right edge. No toolbar stays
   inside the page container. Rejected: sub toolbars stay on top.
4. **Phone (390 px)**: the toolbar wins (icons only, scrolls sideways); the
   status strip collapses to the Live dot, a tap opens it as a bottom
   sheet. Rejected: two rows, swipe between.
5. Follows the [design rules](../design-rules.md): simple first, detail on
   demand in the sub item.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🖼️ A · Frame"]
        A1["🙂 Avatar top left, actions top right"] --> A2["⬇️ Bottom bar: page toolbar left, strip right"]
        A2 --> A3["📱 Phone: toolbar wins, strip as a dot"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Header

- [x] The header's first element is the operator's avatar; no "Orchestrator"
      text and no sun line in the header (`index.html.j2` header.top,
      `style-frame.css`; `tests/test_hub_surface.py`). The sun line stays a
      field of the strip through `page-sky.js` skyReading() for 220.
- [ ] ~~Grant, radio, chat, recycle, palette, settings, filter and hidden eye
      sit at the header's right end, in this order, at one control height
      (order: `index.html.j2` #frame-actions, `tests/test_hub_surface.py`;
      the hidden slot is `#page-hidden`, fed by `PageBar.hidden()`; the
      height check runs after the install in
      `tests/e2e/test_app_frame_e2e.py`).~~ superseded by 252 and 255
      (operator pick 2026-12-09)

### Bottom bar

- [x] Every page draws its sub toolbar in the bottom bar's left part and
      nothing toolbar-like inside its page container (`pagebar.js` PageBar,
      `page-screens.js` render, `PageBar.tools()` in `page-stream.js`,
      `page-firewall.js`, `page-audit.js`, `page-graph-charts.js`,
      `page-artifacts.js`, `page-tasks.js`, `page-match.js`,
      `page-resources.js`; `tests/test_hub_page_bar.py`).
- [x] The status strip fills the bar's right part up to the window edge
      (`index.html.j2` #strip, `style-frame.css`; runs after the install).
- [x] At 390 px the bar shows the toolbar and the Live dot only; a tap on the
      dot opens the strip as a bottom sheet (`page-frame.js`
      openStripSheet, `page-dom.js` onSheetLeave; runs after the install).

### Tests

- Unit:
  - [x] each page registers its toolbar with the bar (a registry like the
        funnel's), with a negative control: a page that draws its own
        toolbar inside the container is found by a static check
        (`tests/test_hub_page_bar.py`).
- Integration:
  - n/a: page only.
- E2E:
  - [x] Chromium at 1920, 1366 and 390: avatar first in the header, the
        action order top right, each page's toolbar in the bottom bar,
        nothing toolbar-like in the container, the dot sheet at 390
        (`tests/e2e/test_app_frame_e2e.py`, runs after the install).
