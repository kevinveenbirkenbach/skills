# 140 - Reject With Comment or Message

## User Story

As the operator, I want a reject to either comment, message the agents or
both, with the recipients and call class of my choice, so that the agents
learn at once why a card or PR was turned down.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **One reject sheet**: Match rejects and GitHub "Request changes" use the
   same sheet with a three-way toggle Comment / Message / Both. Rejected:
   always both.
2. **Message options**: with Message or Both the sheet shows the channel
   (post, call, broadcast) and the recipients, defaulting to the card's
   agent, more selectable; it follows the look of the deny sheet.
3. **Signed as today**: the message is a passkey-signed radio message,
   the GitHub comment goes through the host runner as in req 134.
4. **History and cloud**: the reject text field has history and the cloud
   of recent answers (req 141).
5. **Comment only where the artefact takes one** (operator 2026-12-01):
   the toggle Comment / Message / Both exists only on cards whose artefact
   accepts a comment (GitHub). A command or any other agent card never
   takes a comment: its sheet has no toggle and only replies to the agent
   that raised the card. Rejected: the toggle on every card.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🚫 A · Reject sheet"]
        A1["🔀 Toggle, channel and recipients"] --> A2["📨 Comment, message or both"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Sheet

- [x] Match Reject and GitHub "Request changes" open the same sheet; only a
      GitHub card shows the toggle Comment / Message / Both.
- [x] Message and Both show channel and recipients; a GitHub card
      preselects nobody but allows picking.
- [x] A command or other agent card shows no toggle and only replies to its
      agent: the reject reason goes to it at the release, nothing is signed.

### Effect

- [x] Message sends one signed radio message per send with the chosen
      class to the chosen recipients, text prefixed with the card title.
- [x] Both on a GitHub card posts the review comment and sends the message.

### Tests

- Unit:
  - [x] Toggle state to request mapping, default recipients, negative
        control without the message branch.
  - [x] Only a GitHub card offers Comment, Message and Both; negative
        control offering every mode to every card.
- Integration:
  - [x] Both on a seeded GitHub card queues the comment job and stores one
        signed message.
- E2E:
  - [x] A commit card's sheet has no toggle, replies and signs nothing at
        1920, 1366 and 390 without overflow.
