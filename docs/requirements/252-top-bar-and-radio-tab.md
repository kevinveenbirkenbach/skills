# 252 - Top Bar: Operator on the Right, Radio as a Tab

## User Story

As the operator, I want my avatar at the right end of the top bar, the
tabs without a divider, and Radio as its own tab in the left area with
only Speak and History on the page, so that the bar reads in one line and
Radio has room instead of pushing the page down.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator screenshots and message 2026-12-06 ~19:20. The
   avatar (`#operator-avatar`) stands left of the tabs; a border
   (`.subtabs`) divides Stream from its Controls sub-tab; the Radio button
   (`#radio-open`) in the right tools opens a panel above the page
   (`#radio-spot`) headed `Radio`, with Device, Speak and History boxes in
   an outer card.
2. **Avatar right** (operator message): the operator's avatar is the last
   element at the right end of the top bar.
3. **No divider, Controls a top tab** (operator message, card
   2317da9f855365dc): Controls becomes a top tab of its own beside Stream;
   the divider goes.
4. **Radio as a tab on the left** (operator message): the Radio button
   leaves the right tools and becomes a top tab in the left area with the
   route `#radio`; the panel above the page, its `Radio` heading and its
   outer frames go. `#stream/radio` leads to `#radio`.
5. **Speak on top, History below, Device as a menu** (card
   f9caa1c8fe11e0ab): the Radio page shows the Speak box at full width and
   the History box below it; the Device faceplate (modes, knobs, notify,
   internet radio) opens as a menu from a device button in the page's
   tools, placed inside the window. Rejected: Device and Speak left with
   History right, three columns.
6. **Out of scope**: the Stream view filter named Radio (kind `radio`)
   keeps its name; the hover sub-menus (requirement 253).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Analysis + decision card"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧭 A · Top bar"]
        A1["🙂 Avatar to the right end"] --> A2["📑 Controls a top tab, no divider"]
        A2 --> A3{"🧪 Unit green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["📻 B · Radio tab"]
        B1["📑 Radio tab, #radio route, panel removed"] --> B2["🗣️ Speak on top, History below"]
        B2 --> B3["🎛️ Device as a menu"]
        B3 --> B4{"🧪 E2E green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Top bar

- [x] `#operator-avatar` is the last child of `header.top` and its right
      edge is within the bar's right padding.
- [x] Controls is a top tab; no `.subtabs` border remains in the bar.
- [x] `#radio-open` is gone from the right tools; a Radio tab stands in
      `nav#tabs`.

### Radio page

- [x] `#radio` shows the Speak box at full width and History below it; no
      `#radio-spot` panel, no `Radio` heading, no outer card frame.
- [x] `#stream/radio` lands on `#radio`.
- [x] The device button opens the faceplate as a menu inside the window;
      every device control works as before.

### Tests

- Unit:
  - [x] the nav renders Controls and Radio as top tabs and the avatar
        last; negative control: with the old markup the avatar is first.
- Integration:
  - n/a: no API change.
- E2E:
  - [x] Chromium at 1366 and 390 px: top bar order, Radio tab with Speak
        and History, device menu inside the window, `#stream/radio`
        redirect; screenshots.
