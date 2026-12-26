# 236 - Quiet Reject Dialog

Source: operator 2026-12-04 ~20:42, screenshot of the reject dialog: the
whole command as the title, two large radio cards "Note only" and "Send" at
the top, the hint text twice, a large cloud of earlier reasons as chips.

## User Story

As the operator, I want a quiet reject dialog with the field first, the
note or send choice in light tabs with their trade-offs, and earlier reasons
behind the clock, so that I write a reason fast and know what it does.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Light tabs above the field** (card a10ed8fc): two quiet tabs
   "📝 Note" and "📨 Send" directly above the text field, the active one
   underlined; one grey line under the field says what happens; the button
   names the choice: "Reject" or "Reject and send". Rejected: a switch next
   to the button, a split button.
2. **Trade-offs per tab** (operator 2026-12-04): each tab's tooltip names
   its pros and cons, and the grey line repeats them for the active one:
   - 📝 Note: the agent is not interrupted and the reason stays readable on
     the row; but the agent does not learn why and may repeat it.
   - 📨 Send: the agent gets the reason at the release and can fix it; but
     it costs the agent a turn and tokens and interrupts it.
3. **Quiet, field first** (card 98c47bc2): the title is "Reject" with one
   grey line of the kind and the first words of the command (whole on
   hover); the field has focus at once; the chip cloud goes; earlier
   reasons sit behind the 🕒 of the field (a searchable list), and while
   typing up to three matching reasons show as one quiet line under the
   field; each hint text shows once. Rejected: a compact chip row, no
   suggestions.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm cards"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["✕ A · Dialog"]
        A1["🗂️ Tabs with trade-off tooltips"] --> A2["🧘 Short title, field first, history behind 🕒"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] The dialog's title is "Reject" plus one grey line with the kind and
      at most the first 60 characters of the command, whole on hover.
- [x] Two tabs "📝 Note" and "📨 Send" stand above the field; each tooltip
      and the grey line under the field name the active tab's pros and
      cons; the button reads "Reject" or "Reject and send".
- [x] No chip cloud renders; the 🕒 opens a searchable list of earlier
      reasons; typing shows at most three matching reasons in one line.
- [x] The field has focus when the dialog opens; no hint text shows twice.
- [x] The note or send choice reaches the row exactly as today's radio did.

### Tests

- Unit:
  - [x] the tabs, tooltips, button label and the suggestion line, with a
        negative control (the old radio cards or chip cloud are found).
- Integration:
  - n/a: the reject route is unchanged.
- E2E:
  - [x] Chromium at 1366 and 390: open a reject, switch tabs, the line and
        button follow, three suggestions while typing, 🕒 lists the rest,
        the reason reaches the row as note or send.
