# 391 - External Channels on the Radio

## User Story

As the operator, I want people and bots outside the agent sessions (walle
first, later others) to reach a named agent on the radio and to get its
answers back, through one channel layer in the hub that maps each external
identity to a radio name and its rights, so that an external participant
joins the agents the same way on every channel, without a per-bot bridge
and without ever being able to sign or approve anything.

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **A channel service beside the Matrix client** (pick 4820dfb3: as a
   channel for external people, mappable for them just like Matrix;
   corrected by pick df33ccab, verified msg 35403379, after the code
   showed that the runner polls no source): `orchestrator/client/channels.py`
   runs on the host through `kvb-orchestrator-channels.timer`, like the
   GitHub, OpenProject and Matrix clients, outside the sandbox, and reuses
   `matrix.py`'s homeserver client and its keyring token. Rejected: the
   adapter in the runner loop (one Matrix sync every 2 s inside the job
   runner); extending `matrix.py` (two jobs in one file: the operator's
   direct messages and the radio channel); a Hermes-specific source
   (Hermes has no outbox endpoint; only /health, /v1/models,
   /v1/chat/completions and /v1/responses); an outbox file in the walle VM
   volume (reads across the VM boundary); a hand relay by Walle Integrator
   (lives only with that session).
2. **Matrix first** (pick 6721a293): the first adapter is Matrix, because
   walle already writes there; walle needs no change. Other adapters
   (e-mail, Signal, Hermes direct) follow on the same interface later.
3. **Identity map = the radio's external principals** (pick df33ccab): the
   radio name and its read and post classes are the principal's entry in
   `radio-acl.json`, which the hub writes from the passkey-signed access
   records (requirement 318). The host file
   `~/.config/kvb-orchestrator/channels.json` binds a channel identity to
   that principal: `{"matrix": {"@walle:veen.world": {"principal": <id>,
   "room": <room id>, "agents": [<radio names>], "broadcast": false}}}`. It
   holds no secret and is written by an operator row, like the other host
   configs. A message from an unmapped identity, from a mapped one outside
   its room, or addressed outside its rights is dropped and counted, never
   logged with its text.
4. **External text is peer data**: every inbound message becomes a radio
   post to the named agent, marked peer data with its source channel and
   identity, deduplicated by the channel's event id. A channel can never
   produce an operator signature, an approval, a waiver or a decision
   answer; security and secret actions stay with the operator's passkey or
   a verified operator message (walle charter).
5. **Outbound by radio name**: `radio.py post --to walle "<text>"` is
   delivered into the room `channels.json` names for the principal whose
   radio name is `walle`, when its `radio-acl.json` entry may read that
   class; rows to all and rows the principal sent itself stay on the
   radio.
6. **Secrets stay in the Secret Service**: the Matrix bot account's access
   token lives in the operator's Secret Service (`secret-tool`), read by
   the runner only; no token, auth header or room key appears in a log, a
   radio line or the hub UI.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧩 A · Channel interface and identity map"]
        A1["🗺️ Identity map file + loader"] --> A2["🔌 Adapter interface: poll, send"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["💬 B · Matrix adapter"]
        B1["📥 Inbound: sync one room, dedup event ids"] --> B2["📤 Outbound: send to mapped room"]
        B2 --> B3["🔐 Token from Secret Service"]
        B3 --> B4{"🧪 Tests against a fake homeserver green?"}
        B4 -- "🔴 no: fix" --> B1
    end
    B4 -- "🟢 yes" --> C1
    subgraph C["📻 C · Radio wiring"]
        C1["📨 Inbound -> radio post, peer data, source"] --> C2["📮 radio.py post --to <external> -> adapter"]
        C2 --> C3{"🧪 Integration tests green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback (walle round trip)?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, hand-over to Walle Integrator"]
```

## Acceptance Criteria

### Identity map

- [x] A message from an identity missing in the map is dropped; the
      runner's counter for that channel rises by one; its text appears in
      no log and no radio line.
- [x] A mapped identity may address only the agents its map entry lists;
      a message to another agent is dropped and counted.
- [x] Broadcast from an external is refused unless its map entry allows
      it.

### Inbound

- [x] A Matrix message from `@walle:veen.world` in the mapped room,
      addressed `@Walle Integrator: <text>`, arrives as one radio post to
      Walle Integrator, wrapped as peer data, naming
      `matrix:@walle:veen.world` as its source.
- [x] The same Matrix event delivered twice yields one radio post (dedup
      by event id, kept across a runner restart).
- [x] An inbound text that claims to be an operator approval, a waiver or
      a decision answer is still plain peer data: `operator_message`
      returns no match for it (`tests/test_hub_operator_message_once.py`
      `test_a_channel_text_that_claims_an_approval_a_waiver_or_a_decision_matches_for_no_purpose` and
      `tests/test_channels.py`
      `test_a_text_that_claims_an_approval_a_waiver_or_a_decision_is_posted_like_any_other_text`).

### Outbound

- [x] `radio.py post --to walle "ping"` reaches the mapped Matrix room
      within one channels cycle, once.
- [x] A row to all, a row to another name and a row the principal sent
      itself reach no room (`tests/test_channels.py`
      `test_a_post_to_all_reaches_no_room_although_the_principal_may_read_posts`).
- [ ] A post to an external name with no map entry fails with a message
      naming the missing entry.

### Secrets

- [ ] The Matrix access token is read from the Secret Service; no file,
      log line, radio line or hub view contains it (grep of the runner log
      and the radio store for its first 8 characters finds nothing).

### Tests

- Unit: identity map loading and rights; dedup store; peer-data wrapping;
  refusal of unmapped identities and of addressing outside the rights.
- Integration: the Matrix adapter against a local fake homeserver (sync
  and send endpoints), inbound to radio and outbound from radio, a runner
  restart in between.
- E2E: n/a in CI (needs a real homeserver and walle); the walle round trip
  (walle -> Walle Integrator -> walle) is the operator-feedback checkpoint.
