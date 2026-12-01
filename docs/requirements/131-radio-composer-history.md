# 131 - Radio Composer History

## User Story

As the operator, I want to call up the radio messages I sent before in the
composer, so that I repeat or adapt a message without typing it again and
without a cluttered composer.

## Decisions (operator-confirmed 2026-11-29; do not re-litigate)

1. **Keys, popup and one icon**: `↑` and `↓` in an empty composer field
   step through my own sent messages, newest first, like a shell; `Ctrl+R`
   with the field focused opens a small search popup in the style of the
   `@` mention popup (108): typing filters, `Enter` inserts, `Esc` closes;
   a small 🕘 in the composer foot next to 📎 opens the same popup for mouse
   and mobile. Rejected: arrows only (no search); ghost text (one match,
   distracting); a history panel (clutters the composer).
2. **Insert, never send**: a picked entry fills the field and restores the
   channel and the recipient it was sent with; it goes out only through PTT
   as usual. Rejected: text only; sending again straight from the popup.
3. **Own sent messages**: the history holds only what this browser sent
   from the hub, newest first, at most 200 entries, without duplicates of
   the same text, channel and recipient. Rejected: the radio log of all
   agents (noise).
4. **Use again**: right-click on a message I sent, in Stream or the Radio
   log, offers `Use again`, which fills the composer as in decision 2.
5. **Quiet design**: no new row and no label in the composer; the popup
   lists text, channel, recipient and time on two lines per entry; `↑` in
   a field with text, or a caret not on the first line, moves the caret as
   before. `Ctrl+R` reloads the page as usual when the composer field is not
   focused.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🕘 A · History"]
        A1["💾 Store own sent messages per browser"] --> A2["⌨️ Arrows, Ctrl+R popup and 🕘"]
        A2 --> A3["🖱️ Use again in Stream and Radio log"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### History

- [x] After sending `ask Stage about gate 15` as Post to Stage 2.0, `↑` in
      the empty field shows that text with channel Post and recipient
      Stage 2.0; a second `↑` shows the message before it; `↓` past the
      newest empties the field.
- [x] `↑` in a field that holds text moves the caret and changes nothing.
- [x] The store keeps at most 200 entries and one entry per text, channel
      and recipient.

### Popup

- [x] `Ctrl+R` in the focused field and a click on 🕘 open the popup;
      typing `gate` leaves only matching entries; `Enter` fills the field
      and sends nothing; `Esc` closes it.
- [x] `Ctrl+R` outside the composer field is not intercepted.
- [x] The composer foot holds 📎, 🎙, 🕘 and PTT and no other new control.

### Use again

- [ ] Right-click on an own sent message in Stream and in the Radio log
      offers `Use again`, which fills the composer with its text, channel
      and recipient.

### Tests

- Unit:
  - [x] Store bound and dedup, arrow stepping and caret rule, popup
        filter and insert, Ctrl+R focus rule (node).
- Integration:
  - n/a: no server change; the history lives in the browser.
- E2E:
  - [ ] A radio spec sends two messages, recalls them by `↑`, `Ctrl+R`
        and 🕘, uses one again from Stream and checks that nothing extra
        was sent, at 1366 and 390 px.
