# 171 - Hand Errors to an Agent

## User Story

As the operator, I want every error message in the hub to carry a button
that hands it to an agent I pick, so that I do not type the problem into a
chat again to get it debugged and fixed.

## Decisions (operator-confirmed 2026-12-02; do not re-litigate)

1. **Where**: every error message: the banners (Mayday, Runner down, Hooks
   down) and every failed notice (tone "bad").
2. **Button**: "Hand to an agent" opens the list of the live agents; a pick
   opens the radio as a call to that agent with "Debug and fix: <message>"
   filled in. The operator sends it, signed like every call. Rejected:
   sending at once, which a passkey signature cannot follow.
3. **Emoji**: banners and failed notices start with ⚠️; the Mayday banner
   with 🆘.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧰 A · Hand-off"]
        A1["🧩 handMenu in banners and failed notices, handTo prefills the call"] --> A2{"🧪 Unit and E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Hand-off

- [x] `#runner-down`, `#hooks-down` and `#mayday` hold `details.hand-menu`
      and start with their emoji.
- [x] A notice with tone "bad" holds `details.hand-menu` and a ⚠️ lead; a
      good notice holds neither.
- [x] A pick sets the radio composer to call, the agent as recipient and
      "Debug and fix: <message>" as text, without sending.

### Tests

- Unit:
  - [x] The page tests that load `page-dom.js` alone stay green.
- Integration:
  - n/a: no route changes.
- E2E:
  - [x] `test_hand_to_agent_e2e.py`: the runner-down banner's menu lists the
        agents and a pick fills the composer as a call.
