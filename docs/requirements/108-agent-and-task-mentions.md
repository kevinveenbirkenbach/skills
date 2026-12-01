# 108 - @ Agents and # Tasks in Text Fields

## User Story

As the operator, I want to pick an agent with @ and a task with # in any
hub text field, so that a message names exactly the agent session or task
I mean without typing ids.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **@ opens the agent list**: typing @ in a hub text field opens a list
   of agents, live ones first; typing filters it, ↑ and ↓ move, Enter or
   Tab picks, Esc closes.
2. **Name shown, session id stored**: the field shows the agent's name;
   the stored and sent text holds `@<session id>`, so two agents with one
   name stay apart; the recipient's side resolves it back to the name.
3. **# for tasks**: # does the same for the tasks of the register (id and
   title), stored as `#<task id>`.
4. **Hover**: hovering a picked agent opens its agent menu (053); hovering
   a picked task shows its task card.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🏷️ A · Mentions"]
        A1["📋 @ and # pickers"] --> A2["🆔 Name shown, id stored"]
        A2 --> A3["🖱️ Hover menus"]
        A3 --> A4{"🧪 Unit, integration and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Pickers

- [ ] Typing `@Ma` lists Main 2.0; ↑, ↓, Enter, Tab and Esc work as
      decided.
- [ ] Typing `#iam` lists the register tasks whose id or title holds
      `iam`.

### Storage

- [ ] A picked agent shows as its name; the sent message holds
      `@<session id>`, and the stream shows the name again.
- [ ] A picked task is sent as `#<task id>`.

### Hover

- [ ] Hovering a picked agent opens its agent menu; hovering a picked
      task shows its card.

### Tests

- Unit:
  - [x] Filtering, ordering live first and the name-to-id round trip
        (node).
- Integration:
  - [x] A message posted with `@<session id>` reaches that session and
        reads back with the name.
- E2E:
  - [ ] A spec types @ and # in the radio composer, picks, sends and
        hovers.
