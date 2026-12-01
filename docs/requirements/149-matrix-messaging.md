# 149 - Matrix Messaging

## User Story

As the operator, I want to message human agents through Matrix from the
Orchestrator and see their replies there, so that all communication runs
through one place.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Host client**: a host client talks to the Matrix homeserver with an
   access token kept in the operator's keyring, never in the hub.
2. **Through the composer**: messages to a human agent (req 148) go out
   through the composer and the reject sheet like radio messages; the hub
   hands them to the host client as signed jobs.
3. **Replies in the Stream**: replies from the person's Matrix room appear
   in the Stream and on the person.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["💬 A · Matrix"]
        A1["🔑 Host client, keyring token"] --> A2["📨 Send signed jobs, sync replies"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator check with a real room?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Messaging

- [x] A message to a human agent with a Matrix id reaches its direct room.
- [x] A reply in that room shows in the Stream within one sync.
- [x] No access token reaches the hub's state, settings, page or logs.
- [ ] Without a token the composer says Matrix is not set up instead of
      failing silently.

### Tests

- Unit:
  - [x] Job building, room lookup, reply mapping, negative control with a
        forged unsigned job.
- Integration:
  - [x] A stubbed homeserver: send and sync through the host client.
- E2E:
  - [ ] Composer to a human agent and a seeded reply in the Stream.
