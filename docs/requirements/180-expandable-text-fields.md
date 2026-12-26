# 180 - Expandable Text Fields

## User Story

As the operator, I want every one-line free-text field to expand into
several lines with one click, so that I can write longer answers without a
cramped line.

## Decisions (operator-confirmed 2026-12-02; do not re-litigate)

1. **In place**: an icon `bi-arrows-angle-expand` sits in the field's frame
   before 🕘 (`micFrame` in `page-mic.js`); a click turns the line into the
   frame's textarea (4 rows, growing to 12), keeping the text and the caret;
   the icon turns into `bi-arrows-angle-contract`. Rejected: an editor sheet
   (a context switch per edit) and auto-grow alone (not visible).
2. **Free text only**: answers, reasons, comments, messages and
   descriptions, marked per field with `data-expand`. Search and filter
   fields, names, URLs, paths, numbers and model lists stay one line, since
   a line break means nothing there.
3. **Keys**: in an expanded field Enter adds a line and Ctrl+Enter sends; a
   one-line field sends on Enter as today.
4. **Design**: the same frame and control heights; the icon is a ghost
   segment like 🕘; collapsing back is only possible while the text has no
   line break.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧩 A · Frame"]
        A1["⤢ expand and collapse in micFrame, keys"] --> A2{"🧪 Unit tests green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🏷️ B · Fields"]
        B1["✍️ data-expand on every free-text field"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Frame

- [x] Every field with `data-expand` shows the expand icon; no other field
      does.
- [x] A click turns the line into a textarea with the same value and caret,
      4 rows high, growing to 12.
- [x] In the expanded field Enter adds a line and Ctrl+Enter submits its
      form; the submitted value keeps the line breaks.
- [x] Collapse is disabled, with a tooltip saying why, while the text holds
      a line break.

### Design

- [x] A one-line field with the icon keeps its bar's control height at
      1920, 1366 and 390 px.

### Tests

- Unit:
  - [x] Expand and collapse keep the value; the key handling of both states.
- Integration:
  - n/a: no server change.
- E2E:
  - [x] The question card's Other field and the allow message line
        expand, send with Ctrl+Enter and keep their bar height, with
        screenshots at three widths; reject reasons and comments are
        multi-line fields from the start and carry no ⤢ (robot decision
        2026-12-11).
