# 148 - Human Agents

## User Story

As the operator, I want people to appear as agents next to the artificial
ones, with their accounts and pictures, so that the Orchestrator manages
both in one place.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **One view, a toggle**: the Agents view toggles All / Human / Artificial.
   Apart from that filter, humans and artificial agents share one view and
   one data shape.
2. **Person records**: a human agent is a record linking a GitHub login,
   an OpenProject user and a Matrix id. The hub suggests records from
   GitHub authors and OpenProject users; the operator confirms (signed).
3. **Avatars**: a human's picture comes from GitHub or OpenProject; the
   generated face stays the fallback.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧑‍🤝‍🧑 A · People"]
        A1["🗂️ Person records, suggestions, confirm"] --> A2["🖼️ Avatars and the All/Human/Artificial toggle"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### People

- [x] A GitHub author of a sampled PR is suggested as a human agent; after
      confirmation it shows in the Agents view under Human with its GitHub
      avatar.
- [x] A person record holds GitHub, OpenProject and Matrix ids; each is
      optional.
- [ ] ~~The toggle shows All, only humans or only artificial agents.~~
      superseded by 226 (operator pick 2026-12-09)
- [x] Cards and board rows authored by a confirmed person show that person.

### Tests

- Unit:
  - [x] Suggestion from GitHub and OpenProject data, record validation,
        toggle filtering, negative control without the confirm step.
- Integration:
  - [x] A signed person record is stored and served with avatars.
- E2E:
  - [x] Confirm a suggestion and toggle the view at 1920 and 390.
