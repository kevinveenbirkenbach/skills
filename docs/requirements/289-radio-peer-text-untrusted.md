# 289 - Radio Peer Text Arrives Framed as Untrusted

## User Story

As the operator, I want every peer post the radio injects into an agent's
context to be framed as untrusted peer data, so that a compromised or
confused agent cannot pass its text off as an operator order.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **One frame in one place**: `line` (radio.py:243) or `capped` (:268)
   wraps the delivered rows, so all four hooks (`cmd_hook` :677, `cmd_tool`
   :695, `cmd_mailbox` :722, `cmd_listen` :773) inherit it. The frame names
   sender, class and time and states the text is a peer's, not the
   operator's. Rejected: framing per hook (four copies).
2. **Forgery-proof**: the frame carries a per-delivery random marker, and
   peer text that contains the frame's tags is escaped, as `clip()` already
   escapes `<` (watch.py:538-539).
3. **Length at the source**: `transmit` (:504, store at :517) refuses text
   over `CLIP` (1000 chars) with a hint to split, instead of storing it
   unbounded and cutting it on delivery.
4. **Operator messages** keep their own path (`operator_message`
   verification); the frame never marks a radio row as operator-authored,
   even when its sender is named "Operator".

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Radio"]
        A1["🖼️ Frame in line/capped"] --> A2["🔒 Escape frame tags, random marker"]
        A2 --> A3["✂️ Cap in transmit"]
        A3 --> A4{"🧪 Hook tests green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Delivery

- [x] Output of each of the four hooks for one post contains the frame with
      sender and class.
- [x] A post whose text contains the closing frame tag is delivered escaped;
      the frame still closes once.
- [x] A post from a peer named `Operator` is framed as peer data.

### Sending

- [x] `radio.py post` with 1001 chars exits non-zero naming the limit;
      nothing is stored.

### Tests

- Unit: `tests/test_radio.py` frame, escape, cap cases; negative control on
  HEAD.
- Integration: hook scripts run against a temp radio store, output parsed.
- E2E: n/a: hooks print to the agent runtime, no browser surface.
