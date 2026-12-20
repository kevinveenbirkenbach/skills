# 271 - Voice Input Appends, Never Overwrites

## User Story

As the operator, I want every voice recording to land at the end of what a
field already holds, so that I can dictate several takes in a row without
losing any.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: operator report 2026-12-07. A click on a microphone button
   sometimes replaces the field's text. `micInsert()` in `page-mic.js`
   splices the transcript at the selection, so a selection that covers the
   text, such as after a focus that selects all, overwrites it.
2. **Always append**: every field with a microphone puts the transcript at
   the end of its value, after one space, or after one line break in a
   multi-line field whose text ends a line; an empty field gets the text
   alone. Cursor and selection are ignored. Rejected: inserting at the
   cursor.
3. **Hint**: the microphone's tooltip and live text say the text is appended.
4. **Bug first**: right after 269 in the hub line.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Bug note from operator report"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎙️ A · Append"]
        A1["➕ Voice.appended(value, text, multiline)"] --> A2["🎙️ micInsert uses it, hint says appends"]
        A2 --> A3{"🧪 Unit + E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Append

- [x] A field holding `first` with all text selected gets `first second`
      after a recording of `second`.
- [x] Two recordings in a row in an empty field give `one two`.
- [x] A multi-line field ending in a line break gets the new text on the
      next line without an extra space.
- [x] The microphone tooltip says the text is appended.

### Tests

- Unit:
  - [x] `Voice.appended` for an empty field, a field without and with a
        trailing space or line break, and a selection; negative control: the
        old splice at a full selection returns only the new text.
- Integration:
  n/a: the join is pure browser code.
- E2E:
  - [ ] Chromium at 1366 px with a stubbed `/api/stt`: two recordings into the
        decision card's Other field and the radio composer keep both texts.
