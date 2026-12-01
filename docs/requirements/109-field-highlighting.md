# 109 - Live Highlighting in Text Fields

## User Story

As the operator, I want skills, agents and tasks in a text field marked
by their state while I type, so that I see a wrong or stale name before
I send it.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **Mirror layer**: a layer behind the native textarea draws the marks;
   the textarea stays, so the microphone (031), attachments (082) and undo
   keep working. Rejected: a contenteditable field.
2. **Colour and line style, never colour alone**:

   | Token | State | Mark |
   | --- | --- | --- |
   | `/skill` | valid | blue tint |
   | `/skill` | renamed or legacy | orange dashed underline, tooltip names the successor |
   | `/skill` | unknown | red wavy underline |
   | `@agent` | live | green tint |
   | `@agent` | suspended or drained | orange dotted underline |
   | `@agent` | offline | grey dashed underline |
   | `@agent` | unknown | red wavy underline |
   | `#task` | running | blue tint |
   | `#task` | queued | neutral |
   | `#task` | blocked | orange dotted underline |
   | `#task` | done | grey line-through |
   | `#task` | stopped | grey dashed underline |
   | `#task` | unknown | red wavy underline |

3. **Legend**: the cheat sheet of 107 holds the legend of these marks.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🖍️ A · Highlighting"]
        A1["🪞 Mirror layer behind the textarea"] --> A2["🎨 State marks per token"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Marks

- [ ] Each row of the table in decision 2 renders its mark class on a
      fixture token, colour and line style both.
- [ ] A renamed skill's tooltip names its successor.
- [ ] The marks follow the text while typing, scrolling and resizing the
      field.

### Field

- [ ] Microphone input, attachments and undo work in a highlighted field
      as before.

### Tests

- Unit:
  - [x] Tokenizer and state lookup for every row of decision 2 (node).
- Integration:
  - n/a: the states come from existing endpoints.
- E2E:
  - [ ] A spec types one token per state and checks the mark classes.
