# 129 - Push to Talk: Hold to Record, Click to Send

## User Story

As the operator, I want the PTT button to send on a click and record while
I hold it, with no second record button, so that the radio composer works
like a real radio and its buttons do not contradict each other.

## Decisions (operator-confirmed 2026-11-29; do not re-litigate)

1. **Click sends, hold records**: a press shorter than 500 ms on PTT sends
   the typed message as today; a press of 500 ms or more records until
   release. Rejected: 300 ms.
2. **Release sends**: releasing a hold sends the recording at once as a
   voice message with its transcript, in the channel and class picked;
   sliding the pointer off the button before release, or Esc, cancels and
   sends nothing. While held, the button turns red with a timer and a
   level meter. Rejected: release fills the field for a second click.
3. **One record path**: the big `Record` button goes. The small 🎙 stays
   as dictation (speech to text into the field, click to start and stop);
   📎 stays. Rejected: the small 🎙 as a second voice recorder.
4. **Keyboard**: Space held while PTT has focus behaves like a held
   pointer; Enter on PTT is a click.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📻 A · PTT"]
        A1["⏱️ Click or hold at 500 ms"] --> A2["🔴 Hold records, release sends, slide off cancels"]
        A2 --> A3["🧹 Record button removed"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### PTT

- [ ] A 200 ms press on PTT with text in the field sends the text and
      records nothing.
- [ ] A 1.5 s press records for the held time and sends one voice message
      with its transcript on release.
- [ ] Sliding off before release, or Esc, sends nothing and drops the
      recording.
- [ ] While held, the button shows red with a running timer.

### Buttons

- [ ] The composer foot has no `Record` button; 🎙 dictates into the
      field and 📎 attaches as before.

### Tests

- Unit:
  - [ ] Press timing, cancel and the send payload with a stubbed recorder
        (node).
- Integration:
  - n/a: the voice message endpoint stays as it is.
- E2E:
  - [ ] A radio spec with a fake media stream clicks, holds, cancels and
        checks the sent messages.
