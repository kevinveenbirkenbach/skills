# 315 - Agent Credentials From the Operator's Infinito.Nexus Login Account

## User Story

As the operator, I want my agents to work directly from my Infinito.Nexus
login account, whether WALL-E runs in a container or an agent runs on a
Raspberry Pi in a physically isolated network, so that I never copy a
token by hand, every agent's access can be revoked in one place, and a
lost device holds nothing worth stealing.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **One account, SSO**: agents get their credentials from the operator's
   Infinito.Nexus login account through single sign-on, not from tokens the
   operator pastes. The hub's existing SSO login (228, `sso.py:232`
   `SsoLogin`, authorization code with PKCE in `oidc.py:121-135`) is the
   starting point.
2. **Two targets**: WALL-E inside a container that uses Infinito.Nexus,
   and agents on Raspberry Pis in a physically isolated environment.
3. **Identity first: 1a + 1b + 1c** (operator pick 2026-12-09): "Device
   grant on the public client agents with approval in the hub account
   popup, rotating refresh with 5 minute access tokens, hub revoke ends the
   Keycloak session, token exchange per audience, LiteLLM takes the
   Keycloak JWT with a budget per principal. The Raspberry Pi node (2a, 2b)
   waits until a device is at hand to prove the killswitch." The design
   below comes from WALL-E (radio 2026-12-09 00:36, from its L4 work on
   WALL-E requirements 142, 143 and 145).
4. **Unchanged**: the GitHub account `gh-agents` stays CLI-only; principal
   credentials of 227 (`page-principals.js:34-62` `credentialForm()`,
   `principals.js:3`) stay for services outside Infinito.Nexus.

### Proposals (WALL-E; 1a, 1b, 1c confirmed, 2a and 2b wait)

- **1a Identity** (confirmed, operator pick 2026-12-09): Keycloak OAuth Device Authorization Grant (RFC 8628) on
  one public client `agents`. The operator approves each agent's user code
  once in the hub account popup (`page-connections.js:526`
  `openAccount()`). Principal: Keycloak service user `agent-<name>` in
  group `agents` with roles `mcp-read`, `mcp-write`, `mcp-admin`
  (capability RBAC).
- **1b Refresh and revoke** (confirmed, operator pick 2026-12-09): `offline_access` refresh token with rotation,
  access token lifetime about 5 minutes; revoking in the hub logs the
  Keycloak session out; per-audience tokens through token exchange
  (RFC 8693) for the broker, the MCP adapters and LiteLLM.
- **1c LiteLLM** (confirmed, operator pick 2026-12-09): LiteLLM authenticates the Keycloak JWT instead of static
  virtual keys and budgets per principal claim; broker and MCP adapters
  already validate Keycloak JWTs fail-closed.
- **2a Raspberry Pi node** (waits until a device is at hand to prove the
  killswitch, operator pick 2026-12-09): a Debian arm64 image built with
  linux-image-manager, the agent runtime from `svc-ai-robot` or agentbox,
  no inventory secret on the device.
- **2b Pi isolation** (waits with 2a, operator pick 2026-12-09): egress only through WireGuard to the hub and
  LiteLLM, with a VPN egress killswitch; the token lives in tmpfs, so a
  reboot means a new enrolment by device code.
- **Ties**: a Pi node counts as external, green on the isolation ring of
  310; the MCP scopes of 318 map to the `mcp-*` roles.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator confirms which proposals?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 confirmed set" --> A1
    subgraph A["🪪 A · Device enrolment (1a)"]
        A1["🔐 Public client agents, device grant"] --> A2["🖱️ User code approval in the account popup"]
        A2 --> A3["👤 Service user agent-name with mcp roles"]
        A3 --> A4{"🧪 Unit + Keycloak integration green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on popup screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🔄 B · Refresh, revoke, exchange (1b, 1c)"]
        B1["♻️ Rotating refresh, 5 min access"] --> B2["⛔ Hub revoke logs the session out"]
        B2 --> B3["🔁 Token exchange per audience"]
        B3 --> B4["🧾 LiteLLM takes the JWT, budget per principal"]
        B4 --> B5{"🧪 Integration green?"}
        B5 -- "🔴 no: fix" --> B1
        B5 -- "🟢 yes" --> BF{"💬 Operator feedback on revoke demo?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🍓 C · Raspberry Pi node (2a, 2b)"]
        C1["💿 Debian arm64 image, agent runtime"] --> C2["🛡️ WireGuard only, killswitch"]
        C2 --> C3["🧠 Token in tmpfs, re-enrol after reboot"]
        C3 --> C4{"🧪 Image probes + egress tests green?"}
        C4 -- "🔴 no: fix" --> C1
        C4 -- "🟢 yes" --> CF{"💬 Operator feedback on a Pi run?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Account

- [x] No agent setup step asks the operator to paste an Infinito.Nexus
      token; the hub's account popup is the only place where an agent
      gains access (E2E walk of the enrolment).
- [x] `gh-agents` has no hub route: `grep -rn gh-agents
      orchestrator/kvb_orchestrator` finds no credential handling.

### Enrolment (with 1a confirmed)

- [x] A device-code request to client `agents` returns a user code; the
      account popup lists it with the agent's name, and one passkey-signed
      approve completes the flow (hub side against the in-process fake
      issuer: `tests/test_hub_agent_login.py`
      test_an_agent_enrols_through_the_account_popup_and_holds_the_service_identity_with_the_ticked_roles,
      test_approve_signs_the_row_it_shows_with_the_ticked_roles_and_opens_the_rows_own_issuer_page;
      E2E written, not run; open on platform item P1).
- [x] Polling handles `authorization_pending`, `slow_down` (interval + 5
      s), `expired_token` and `access_denied` (unit test per answer)
      (`agentcredential.py` polled; `tests/test_agent_login_issuer.py`
      TestDeviceGrant).
- [ ] The issued token's `sub` is the service user `agent-<name>`, in
      group `agents`, holding only the roles the operator ticked (the hub
      refuses any other token, ends its session and keeps it as failed:
      `enrolment.py` identity_problem;
      test_negative_control_a_token_off_the_approval_is_refused_kept_as_failed_and_its_session_ended;
      open on platform items P1 and P2).

### Refresh and revoke (with 1b and 1c confirmed)

- [x] An access token expires after at most 5 minutes; a refresh returns a
      new refresh token and the old one is refused afterwards (the issuer
      client refuses a token living longer than 300 s and a refresh without
      a new refresh token, the agent never sends a rotated one again and
      ends on a refused one: `tests/test_agent_login_issuer.py` TestRefresh,
      test_a_token_living_longer_than_five_minutes_is_refused; open on
      platform item P3).
- [x] A revoke in the hub ends the agent's Keycloak session: the next
      refresh fails within one access lifetime (`tests/test_hub_agent_login.py`
      TestRevoke against the fake issuer; open on platform item P5).
- [ ] The broker, the MCP adapters and LiteLLM each accept only a token
      whose `aud` names them (token exchange); a token for another
      audience is refused (the agent gets one token per audience and the
      hub takes only its own: TestExchange,
      test_the_hub_takes_only_a_token_whose_audience_names_it; open on
      platform items P4 and P6).
- [ ] LiteLLM refuses a static virtual key and charges the budget of the
      principal claim (the agent sends the litellm-audience JWT,
      `agentcredential.py` gateway_headers; open on platform item P6).

Hub side, implementation note: `issuer.py` is the one client for every
exchange with the issuer (10 s, 64 KiB, no proxy, no redirect; RS256 and
ES256 only, the key's type deciding, `iss`, `azp`, `aud`, `exp`, `iat`
and a lifetime of at most 300 s checked); `agentcredential.py` is the
agent side (device grant, tokens in memory only, rotation, exchange per
audience); `enrolment.py` holds the routes `/api/agent-login/<verb>`, the
pending enrolments in memory and `agent-enrolments.json` without a token;
`agent-login.json` beside the settings names issuer, client, the audiences
per service and the revoke client, with no default; the passkey signs
each approval's agent, user code, roles, issuer and client
(`page-agentlogin.js`). Platform items (Infinito.Nexus): P1 public client
`agents` with the device grant; P2 service users `agent-<name>` in group
`agents` with realm roles `mcp-*`; P3 offline access with refresh
rotation, reuse 0, access lifespan 300 s; P4 token exchange per audience
for client `agents`; P5 confidential client `agents-revoker` allowed to
delete sessions of group `agents`; P6 broker, MCP adapters and LiteLLM
take only their own `aud`, LiteLLM budgets per principal claim.

### Raspberry Pi node (with 2a and 2b confirmed)

- [ ] The built image holds no inventory secret (`grep` over the image
      for the inventory's secret names finds nothing).
- [ ] With the WireGuard tunnel down, no packet leaves the Pi except
      WireGuard itself (killswitch probe).
- [ ] The token file sits on a tmpfs mount; after a reboot the agent asks
      for a new device code.
- [ ] The Pi's agent shows the green (external) isolation ring of 310.

### Tests

- Unit: device-grant polling states, refresh rotation, revoke handling,
  audience check per service, tmpfs path check; each with a negative
  control (old refresh accepted fails, wrong audience accepted fails).
- Integration: against a test Keycloak realm in compose: enrol, refresh,
  exchange for three audiences, revoke, refresh refused; LiteLLM with JWT
  auth and a per-principal budget; the Pi image under arm64 emulation
  boots the runtime and enrols by device code.
- E2E: `tests/e2e/test_agent_enrolment_e2e.py` (CDP/BiDi driver,
  `make e2e`): the account
  popup shows a pending user code, a passkey approve marks the agent
  enrolled, a revoke marks it revoked; the physical Pi egress check is
  n/a here: it is no hub behaviour and is covered by the integration
  killswitch probe on the device.
