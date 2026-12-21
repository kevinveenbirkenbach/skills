# 372 - Walle as an External Colleague

## User Story

As the operator, I want walle, the Hermes agent on my Raspberry Pi, to
appear in the hub as an external colleague like my human colleagues,
reachable through radio, cards, Matrix and OpenProject, so that I work
with it as with a person outside my team while it holds nothing on my
system.

## Decisions (operator-confirmed 2026-12-15; do not re-litigate)

1. **Colleague, not tool** (operator 09:58): walle is an external colleague
   like the human colleagues, not a hub tool. Given and not decided again:
   walle is a Hermes agent in an Incus instance on the operator's
   Raspberry Pi with full sudo inside its own box; its OpenAI-compatible
   API (URL in the host config, never in the repository) has ONE shared key
   and no per-client keys; it answers slowly (20-60 s); its Matrix account
   is planned, not deployed; it cannot reach the hub at `localhost:8737`. The Walle Integrator is the local agent session that
   builds walle and talks to it.
2. **Presence: edge-agent card and colleague view**: walle has its own
   edge-agent card AND shows like a human colleague with the same data as
   humans (148, 190, 192): identity, avatar, online / last seen, its
   OpenProject work packages, its Matrix room; beyond that only a slow or
   offline hint. Rejected: full Pi telemetry (more data shared than
   needed); links only and nothing (walle would not show like the human
   colleagues of decision 1).
3. **Work through radio, cards and Matrix**: tasks for walle run as radio
   messages and cards with walle as R in the RASCI register; chat runs via
   Matrix. The operator talks to walle mainly through the Walle Integrator
   and Matrix.
4. **Access like an external employee**: walle may send messages to the
   operator's Matrix accounts and may communicate through OpenProject
   status changes. It can talk with us but has nothing on our system: no
   hub token, no tunnel into the hub, no workstation secrets. Only the hub
   side may call walle's API. Rejected: a per-agent hub token plus tunnel,
   the 318 route (walle has nothing on our system); the shared key both
   ways (the same reason).
5. **Pi only, no hub queue**: walle runs on the Pi only and never enters the
   shared workstation queue. Rejected: an own Pi lane in the hub queue;
   remote-first priority.
6. **Tasks for others go to the board or the chat**: the single point of
   truth for tasks of external agents and humans is an OpenProject board or
   the chat; walle proposes there and never writes our register.
7. **No quiet hours**: walle may be messaged and may message at any time.
8. **Probe from the host side** (proposal, operator confirms with this
   card): online / last seen comes from a host client that calls
   `GET /v1/models` with the shared key, at most every 5 minutes, 10 s
   timeout, and from the latest Matrix event of walle's Matrix account once
   it exists; URL and account id come from the host config, never from the
   repository. The key lives in the operator's keyring (`secret-tool`) like the
   OpenProject and Matrix tokens of 145 and 149, never in hub state; the
   hub container dials nothing (190 implementation note). The hint reads
   `slow` when the median of the last 5 replies took over 20 s, `offline`
   when the latest probe failed. Until walle's Matrix account resolves the
   view reads "Matrix: planned". Rejected: the hub container calling the
   Pi (every hub request path would hold the key).
9. **Files** (proposal, operator confirms with this card): a new
    `orchestrator/client/walle.py` (probe), `orchestrator/systemd/` timer
    and service for it, `kvb_orchestrator/people.py` (walle as a person
    with kind external agent, identities `matrix` and `openproject`),
    `kvb_orchestrator/humans.py`, `templates/humanagents.js`,
    `templates/page-humans.js`; `kvb_orchestrator/externalagents.py` gets
    no access record for walle.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🪪 A · Walle as a person"]
        A1["👤 Person record in people.py, kind external agent"]
        A2["🔑 Shared key in the keyring, probe in client/walle.py"]
        A1 --> A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🛰️ B · Card and colleague view"]
        B1["🃏 Edge-agent card, online, last seen, slow hint"]
        B2["🧑‍🤝‍🧑 Colleague view: avatar, work packages, Matrix room"]
        B1 --> B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["📻 C · Work without access"]
        C1["📨 Radio and cards with walle as R"]
        C2["🚫 No token, no tunnel, no queue lane"]
        C1 --> C2 --> C3{"🧪 Negative controls red, rest green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator check with the Walle Integrator?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Presence

- [ ] The Agents view shows walle once as an edge-agent card and once in
      the human ring with the same fields as a human colleague: name, avatar,
      online / last seen, OpenProject work packages, Matrix room.
- [ ] The served state under walle holds no Pi figure (CPU, RAM,
      temperature, disk, IP); a unit test fails on an added `cpu` key.
- [ ] With a fake API answering after 30 s for 5 replies the card shows
      `slow`; with the fake down it shows `offline` and the time of the
      last success.
- [ ] Before walle's Matrix account resolves the view reads "Matrix: planned"
      and the room link is absent.

### No access on our system

- [ ] `externalagents.access_records()` holds no entry for walle, and no
      hub token, principal key or forwarded port names walle.
- [ ] The shared key appears in no file below the hub state directory, in
      no page state and in no log: `grep -rcF` with the key read from the
      keyring counts 0 over the hub's files, and the key is never printed.
- [ ] `queue.py` refuses a hold whose owner is walle, and no queue lane or
      priority entry names the Pi.

### Work and tasks

- [ ] A card with walle as R in the RASCI register reaches walle as a
      radio message relayed by the host client and shows its reply.
- [ ] A Matrix message from walle to an operator account shows in the
      Stream on walle's person.
- [ ] An OpenProject status change by walle's user shows on its work
      package within one OpenProject timer run.
- [ ] A task walle proposes for someone else lands on an OpenProject board
      or in the chat; the RASCI register gains no row written by walle.

### Tests

- Unit:
  - [ ] `tests/test_walle_probe.py`: probe cadence, timeout, slow and
        offline hint, key read from the keyring stub; negative control: a
        probe without a timeout hangs the fake for 60 s and fails.
- Integration:
  - [ ] A loopback fake of the Hermes API and a stubbed homeserver: the
        timer probes, a radio card goes out, a seeded Matrix reply lands
        on walle's person; no hub token is minted.
- E2E:
  - [ ] `tests/e2e/test_walle_colleague_e2e.py` (`make e2e`): the edge
        card and the colleague view at 1920 and 390, the slow and offline
        hints, screenshots for the operator.
