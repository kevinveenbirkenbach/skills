# 318 - External Agents

## User Story

As the operator, I want agents that run outside this host, such as a
Hermes node, an OpenClaw account or a sealed security-agent container, to
join the hub as principals with their own keys, channels and data scopes,
so that they can work with my agents while seeing and touching only what
I allow, and humans and agents are treated alike.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Principal kind `external-agent`**: each external agent has its own
   key pair and signs every message; the hub refuses an unsigned or
   wrongly signed message. It extends the principals of 226
   (`humans.py:75-77`, kind `principal` with scope and roles).
2. **Channel ACL per principal, both directions**: which channels a
   principal may read and post to, enforced in the radio
   (`skills/kvb-org-radio/scripts/radio.py`), not only in the UI.
3. **Data scopes per area**: memory and learnings, RASCI, queue, repos,
   secrets; each `none`, `read` or `write`.
4. **Learnings labelled**: `private`, `team` or `shared`; only `shared`
   ever leaves the host.
5. **MCP server and REST**: the hub offers `radio_post`, `task_claim`,
   `memory_read{scope}`, `decision_request` and the skills as MCP prompts,
   and the same functions as REST with per-principal tokens. The hub's
   MCP server exists (`mcp.py:39` `Mcp`, with `decision_request` at
   `mcp.py:83`). Rejected: MCP only; federation first (federation comes
   later).
6. **Equal principals**: humans and agents are equal principals; only
   "assignable" differs.

7. **Ed25519 keys** (proposal, operator may revise): the post-quantum
   direction of 290 may apply later.
8. **Closed by default** (proposal, operator may revise): a new external
   agent has every scope `none` and no channel until the operator grants
   them.
9. **Assignable as a signed flag** (proposal, operator may revise): set in
   the principal sheet, off for external agents by default.
10. **REST tokens** (proposal, operator may revise): hub-issued tokens per
    principal until 315 is confirmed; then per-audience Keycloak tokens
    whose `mcp-*` roles map to the scopes.
11. **Own listener for /principal/** (operator pick 2026-12-09): a second
    loopback port serves only POST /principal/* and answers 404 to
    everything else, every other method, every other path and every path
    that normalises into /principal/ by dot segments or encoding. The main
    hub port keeps serving what it serves today for local agents. Only the
    second port is ever forwarded to a remote agent, never the hub port.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🪪 A · Principal and keys"]
        A1["👤 Kind external-agent with key pair"] --> A2["✍️ Signed messages, refusal of unsigned"]
        A2 --> A3{"🧪 Unit + integration green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on the principal sheet screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🚧 B · ACL, scopes, labels"]
        B1["📻 Channel ACL in the radio, both ways"] --> B2["🗂️ Scopes per area none, read, write"]
        B2 --> B3["🏷️ Learnings private, team, shared"]
        B3 --> B4{"🧪 Enforcement tests green, negative controls red?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on the ACL editor screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🔌 C · MCP and REST"]
        C1["🧰 radio_post, task_claim, memory_read, decision_request"] --> C2["📜 Skills as MCP prompts"]
        C2 --> C3["🌐 Same functions as REST with per-principal tokens"]
        C3 --> C4{"🧪 Contract tests MCP = REST green?"}
        C4 -- "🔴 no: fix" --> C1
        C4 -- "🟢 yes" --> CF{"💬 Operator feedback on a demo session?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Principal and keys

- [x] A principal record of kind `external-agent` holds a public key; the
      principal sheet shows it with its fingerprint.
- [x] A message signed with that key is accepted; the same message with
      one changed byte, or unsigned, is refused with HTTP 401 and logged.

### Channel ACL

- [x] A post by an external agent to a channel outside its ACL is refused
      by `radio.py`, also when sent around the UI.
- [x] An external agent reading the radio receives only messages of the
      channels its ACL allows to it.

### Data scopes and learnings

- [x] With `rasci: read` a `task_claim` is refused; with `rasci: write` it
      succeeds.
- [x] With `secrets: none` no endpoint returns any secret field to that
      principal (contract test over every route).
- [x] `memory_read{scope}` returns only learnings whose label the scope
      permits; a `private` learning never leaves the host (export and MCP
      test).

### MCP and REST

- [x] `tools/list` of the hub MCP holds `radio_post`, `task_claim`,
      `memory_read` and `decision_request`; `prompts/list` holds the
      installed skills.
- [x] Each MCP tool has a REST twin; the same input gives the same result
      through both (contract test per function).
- [x] A REST call with another principal's token, or none, is refused.

### Equality

- [x] A human and an external agent with the same scopes get the same
      answers from every function; only the assign action differs, offered
      for assignable principals only.

### Own listener for /principal/ (operator pick 2026-12-09)

- [x] On the second port a signed POST /principal/... gets the same answer
      as on the main port; GET /, the hooks route, the MCP endpoint, the
      runner and client posts, a static file, `/principal/../` paths and
      every other method answer 404 there, while the main port still
      serves them (`tests/test_hub_principal_door.py`).
- [x] The second port is its own setting beside the hub port, published
      on 127.0.0.1 only (`tests/test_hub_principal_door.py`).
- [x] Only the second port is ever forwarded to a remote agent, never the
      hub port.

### Tests

- Unit: signature check with a negative control (tampered byte accepted
  fails), ACL both directions, scope matrix per area and level, learning
  labels, assignability.
- Integration: a test external agent with its own key pair posts, reads,
  claims a task and asks a decision through MCP and through REST against a
  running hub; the radio refuses its post to a forbidden channel.
- E2E: `tests/e2e/test_external_agents_e2e.py` (`make e2e`): the
  principal sheet registers an external agent with its key, sets an ACL and
  scopes with one passkey signature, the agent's allowed post appears in
  the radio and its forbidden post does not; it shows in the gallery of
  317 and on the isolation ring of 310 as external.
