# 141 - History and Cloud on Every Field

## User Story

As the operator, I want every text field to recall what I typed before and
roomy fields to offer a cloud of recent answers, so that I repeat less.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **History everywhere**: every textarea and text input of the hub gets
   the history (🕘 button, ↑/↓ on an empty field, Ctrl+R) of req 132.
2. **Cloud where room**: fields in sheets and other spots at least three
   lines high also show the cloud of recent answers. Rejected: cloud on
   one-line fields.
3. **One store**: history and cloud share req 132's store, keyed per field
   kind, so a reject reason never offers a search query.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🕘 A · Fields"]
        A1["🔎 Inventory of every text field"] --> A2["🧩 History on all, cloud on roomy ones"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Fields

- [x] A static check lists every textarea and text input in the templates;
      each carries a field kind for history, or an explicit opt-out with a
      reason (password, numeric, search box with its own bookmarks).
- [x] ↑ on an empty field recalls the last answer of its kind.
- [x] Fields at least three lines high show the cloud; one-line fields do
      not.

### Tests

- Unit:
  - [x] The static inventory check, kind separation, negative control with
        one field stripped of its kind.
- Integration:
  - n/a: page-only change.
- E2E:
  - [ ] History recall in a sheet field and a one-line field, the cloud in
        the reject sheet, at 1920 and 390.
