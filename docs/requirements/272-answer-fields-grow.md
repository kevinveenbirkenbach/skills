# 272 - Answer Fields Grow With Their Text

## User Story

As the operator, I want the free-text answer of a decision card to grow
with what I write, so that a long answer is never cut off while the card
keeps its calm size when the answer is short.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: operator screenshot 2026-12-07 of a Stage 2.0 decision card.
   The "Other: type your own answer" field is one line high, so a long
   answer scrolls sideways out of sight and reads as cut off.
2. **Grows, then scrolls**: the field starts one line high as today and
   grows with its text up to about 8 lines, then scrolls inside. Wrapped
   lines show in full. The same holds for every single-line free-text
   answer field of the same kind (decision Other, choice cards).
3. **Keys**: Enter adds a line, Ctrl+Enter sends, as in the expanded mic
   field; the Send button stays.
4. **Bug first**: right after 271 in the hub line; 276 (leaked credentials)
   moved in between on the operator's pick of 2026-12-07.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Bug note from operator screenshot"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📝 A · Field"]
        A1["📝 Textarea that grows to 8 lines"] --> A2["⌨️ Enter newline, Ctrl+Enter sends"]
        A2 --> A3{"🧪 Unit + E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Field

- [x] An empty Other field is as high as today's one-line field.
- [x] A 300-character answer shows wrapped in full, without sideways
      scrolling.
- [x] Past 8 lines the field stops growing and scrolls inside.
- [x] Enter adds a line, and Ctrl+Enter sends the answer like the Send
      button.

### Tests

- Unit:
  - [x] the height rule for 0, 1, 8 and 20 lines; negative control: the
        old single-line input keeps one line for 20 lines of text.
- Integration:
  n/a: browser layout only.
- E2E:
  - [x] Chromium at 1366 and 390 px: type a long answer into a decision
        card's Other field, see it wrap and grow, send it with Ctrl+Enter;
        screenshots.
