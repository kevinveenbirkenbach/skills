# 325 - Caller Identity for the Hub's MCP

## User Story

As the operator, I want every agent session to prove who it is on each call
to the hub's MCP endpoint, so that no agent can confirm my message, ask a
decision, trip another agent's decision rule or read under another agent's
name, and the audit shows who really did each call.

## Decisions (proposal of 2026-12-09; pending operator confirmation)

1. **Caller identity** (operator pick 2026-12-09, card b6126fd2a12227bb
   "Build caller identity for the hub's MCP"): each session gets its own
   secret from the hub at start and signs its MCP calls; the hub then knows
   who confirms (`operator_message`), who asks for a decision
   (`decision_request`) and who reads. It closes the
   replay-under-another-name hole of 289 and the same one behind
   `decision_request` and the 318 own-listener card (304f9e9634f5f865).
   Rejected by the pick: keeping one confirmation per recipient as built
   (a peer can use up another agent's confirmation); dropping single use
   (a fresh order can be replayed).
2. **Today** (context, no decision):
   - The endpoint checks only headers: `Handler.mcp_receiver()`
     (`orchestrator/kvb_orchestrator/handler.py`) refuses a foreign
     `Origin` and a content type other than `application/json`, nothing
     else; `/mcp` is in `SESSION_FREE`.
     The install registers it with `claude mcp add --transport http
     --scope user` and no header (`scripts/orchestrator.sh`).
   - `Mcp.rpc_session()` (`orchestrator/kvb_orchestrator/mcp.py`) issues a
     fresh `Mcp-Session-Id` at `initialize` through
     `PrincipalDesk.open_session()` (`principals.py`,
     `secrets.token_urlsafe(32)`, in memory, dropped at a hub restart).
     `Mcp.call()` hands that id only to the `principal_*` tools; 227 binds
     it to a principal by a passkey card that compares the agent name and
     `fingerprint()`.
   - Every other tool takes the caller's name from its own arguments:
     `to` of `operator_message` (`Messaging.operator_message()` in
     `messaging.py` spends the confirmation once per `"<purpose> <to>"`),
     `agent` of `decision_request` (`Asking.decision_request()` in
     `asking.py`, called with principal `""`), `review_request`,
     `review_withdraw`, `rule_request` and `principal_bind`.
     `rule_matches()` (`rules.py`) matches a decision rule by a glob over
     that declared name, so a caller naming itself as another agent can
     trip that agent's auto-accept rule; `requesting.py` states the gap in
     its trip-wire on `AGENT_CAP`.
   - Reads (`review_list`, `review_status`, `decision_wait`,
     `credential_leak_list`) answer any caller.
   - External principals of 318 already prove themselves on every call:
     `PrincipalCalls.principal_caller()` (`principalcalls.py`) checks a
     bearer token, an Ed25519 signature over method, target, principal and
     body, and a fresh nonce (`agentkeys.signature_problem()`,
     `access_desk.fresh()`).
3. **One name per live secret** (proposal): the hub binds each agent name
   to at most one live secret. A second session asking for a name held by
   a live secret is refused, and the hub posts one security message to the
   operator naming both fingerprints.
4. **The bound name replaces the declared one** (proposal): `to`, `agent`
   and every other self-naming argument must equal the bound name or be
   left out; a mismatch is refused with the reason and changes nothing.
   Confirmations, decision cards, rule requests, reviews and withdrawals
   are recorded under the bound name; `rule_matches()` and `AGENT_CAP` key
   on it.
5. **One verification scheme** (proposal): local sessions are verified
   with the same signature check as 318's principals
   (`agentkeys.signature_problem()` over method, target, caller and body,
   nonce, window), with a per-session key instead of an operator-signed
   principal key. Rejected: a second, separate scheme.
6. **Every call audited** (proposal): each MCP call, reads included, writes
   one audit row (212) with the bound name and the fingerprint, never the
   secret.
7. **Remote callers** (proposal): a call that reaches `/mcp` through a port
   forward carries no secret the hub issued and gets only the handshake of
   decision 11; the separate listener of card 304f9e9634f5f865 stays its
   own decision.
8. **stdio signing proxy** (operator pick 2026-12-09, card
   ec2024a908909192 "stdio signing proxy"): the runtime starts a small
   proxy per session as the MCP server, in place of today's HTTP
   registration; at start it gets a key from the hub over loopback, keeps
   it only in its own memory and signs every call. Nothing goes to disk or
   the environment, and any runtime that starts stdio servers can use it.
   Rejected: the existing `Mcp-Session-Id` as the secret (no per-call
   signature, so a captured request can be replayed while the session
   lives); a SessionStart hook handing the secret to the runtime's header
   settings (depends on each runtime, and the hook routes accept any local
   caller with the hub's header today, `Handler.receiver()`).
9. **The operator signs each binding** (operator pick 2026-12-09, card
   c4e495267b6de2e1 "You sign each binding"): no name is bound to a secret
   before the operator's passkey signs it, comparing name and fingerprint
   as 227's `principal_bind` does; after a hub restart one card lists every
   pending binding and one passkey assertion signs them all. Rejected:
   first claim wins (a process that claims a name before its agent starts
   holds it); the name from the session's radio claim (agents write those
   claims themselves).
10. **One secret per session, at most 24 h** (operator pick 2026-12-09,
    card 6c1ce779fbc79623 "Per session, max 24 h"): one secret per
    session, in memory on both sides, ending with the session or the hub,
    at most 24 h; then the session binds again. The 24 h count from the
    operator's binding signature; a secret never bound ends 24 h after it
    was issued (operator 2026-12-14: a session binding always lasts 24
    hours). Rejected: a new secret
    every hour with an overlap (a binding card every hour); no end while
    the session lives (a stolen secret stays good as long as the session).
11. **Handshake only without a signature** (operator pick 2026-12-09, card
    39891ff9daeae9af "Handshake only"): an unsigned call may only
    `initialize`, `ping`, `tools/list` and request a binding. Rejected:
    also the reads that name no agent, `review_list` and
    `credential_leak_list` (left readable under any name); everything
    unsigned for one release (the hole stays open for that release).
12. **Subagents act as their parent** (operator pick 2026-12-09, card
    750b922687026cfc "Act as parent"): a subagent acts under its parent's
    identity; in Claude Code it runs in the parent's process and reaches
    the hub over the parent's proxy, so the parent is accountable and the
    audit names the parent. This is not the most restrictive option.
    Rejected: an identity of its own per subagent, bound by a subagent
    start hook (one more binding per subagent, and the hook route is not a
    boundary today); subagents read only, the strictest option (subagent
    lanes could no longer send their own cards).
13. **Where the key comes from** (robot pick 2026-12-11, speed run): the
    proxy (`orchestrator/client/mcp_proxy.py`) makes its Ed25519 key itself;
    its signed `initialize` makes the hub issue that key, so the private
    half never crosses the wire and the hub holds the public half only
    (`kvb_orchestrator/callers.py`). The binding item the passkey signs is
    the name and the key's 128-bit fingerprint. Rejected: the hub making
    the key and sending it in the handshake (the secret would sit in a hub
    answer and in hub memory).
14. **Scripts that call `/mcp` themselves** (robot pick 2026-12-11):
    `approval.py request` (review_request), `kvb-check-leaks/scripts/leaks.py`
    and `kvb-code-review/scripts/review_stamp.py` (operator_message) post
    unsigned and are refused like any unsigned call (decision 11). They
    must move onto the session's MCP tools before the rollout (C1).
    Rejected: an unsigned path for scripts (the hole of decision 11 again).
15. **One name, folded** (robot pick 2026-12-11): a self-naming argument
    must equal the bound name exactly; for one name per live secret, names
    that differ only in case or a session note count as one, and
    `caller_bind` refuses a name with a session note or `*`. Every
    `Mcp-Session-Id` the principal tools read belongs to the key whose
    `initialize` opened it. A notification runs nothing and writes no
    audit row. The binding card is the Agent sessions sheet of the account
    popup.
16. **Scripts sign through the session's proxy** (robot pick 2026-12-11,
    rollout lane): no script posts to `/mcp` any more.
    - `approval.py request` and `leaks.py` write their exact `tools/call`
      to a file of their own (mode 0600, the temporary folder) and print
      `{"call", "path", "sha256"}`; the agent hands path and sha256 to
      `call_prepared`, a tool the stdio proxy answers itself (listed in
      `tools/list`), which relays exactly those bytes signed by the session
      key, only for `review_request`, `operator_message`,
      `credential_leak_report`, `credential_rotated` and
      `credential_leak_list`. It reads the file without following a link or
      blocking on a pipe, only a regular file of the account, and says the
      same for a missing, changed or foreign file, so the unsandboxed proxy
      tells the sandboxed agent nothing about files it may not read; the
      digest keeps another agent from swapping the file between the two
      steps. A terminal row (CLI ONLY) may run the script: it only prepares,
      and the agent sends the printed line; outside every session nothing
      reaches the hub.
    - `review.py waive` takes `--hub <file>`, the answer of the agent's own
      `operator_message` call with purpose `waive`; the record proves
      nothing until the push row's hook re-reads it.
    - The hook re-reads the waiver (purpose `waived`) through the proxy's
      door: a Unix socket `$XDG_RUNTIME_DIR/kvb-mcp-proxy/<runtime pid>.sock`
      in a folder private to the account, answered only for a peer the
      kernel names (`SO_PEERCRED`) of this account that descends from the
      runtime that started the proxy, and only for that one read, which
      spends nothing. A sandboxed command has no Unix sockets, so only the
      session's hooks reach it; a hook of another session, a terminal or a
      timer is refused, and the hub refuses a `to` other than the bound
      name.
    Rejected: a per-run script key bound by the passkey (one name per live
    secret refuses it while the agent's session lives, and every commit card
    would need a second passkey); a delegation token the session asks the
    hub for (a bearer secret in an MCP answer and in the transcript, which
    other agents of the account can read); the door for every script tool
    (a third-party MCP server or any other unsandboxed child of the runtime
    could then send cards and spend waivers under the session's name).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔑 A · Session secret"]
        A1["🗝️ stdio proxy gets a key at start, keeps it in memory"] --> A2["✍️ Calls verified like 318 principals"]
        A2 --> A3["🪪 Binding signed by your passkey, one card for all pending"]
        A3 --> A4["⏳ Secret ends with the session, the hub or 24 h"]
        A4 --> A5{"🧪 Unit + replay negative controls green?"}
        A5 -- "🔴 no: fix" --> A1
        A5 -- "🟢 yes" --> AF{"💬 Operator feedback on the binding card?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🛡️ B · Tools use the bound name"]
        B1["📨 operator_message, decision_request, rules, reviews"] --> B2["📖 Reads audited, unsigned calls handshake only"]
        B2 --> B3["👥 Subagents under their parent's name"]
        B3 --> B4{"🧪 Integration: two sessions, one impostor refused?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on the audit view?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🚚 C · Rollout"]
        C1["📦 Install registers the stdio proxy"] --> C2["🔁 Every agent reconnects, one card binds all"]
        C2 --> C3{"🧪 Live check: each agent's calls carry its name?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback after one working day?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Security review, commit with operator OK, newsletter"]
```

## Acceptance Criteria

### Proxy and secret

- [x] The install registers the hub's MCP server as the stdio proxy; `claude
      mcp list` shows no HTTP registration of the hub left (the live
      `claude mcp list` after `make orchestrator-install` is checked in the
      final round).
- [x] A session's secret appears in no file, environment variable, log line
      or hub answer other than the proxy's own handshake (test greps the
      hub state, the logs, the proxy's environment and the hook payloads
      for it).

### Scripts

- [x] `approval.py request`, `leaks.py` and `review_stamp.py` post nothing
      to `/mcp`; their calls reach the hub only signed by the session key
      (decision 16): a prepared call is accepted from the session bound to
      its agent, refused unsigned, from another bound name or an unbound
      key, and refused for a tool outside the five; the door relays only
      the waiver re-read, only to the session's descendants.
- [x] A call whose signature misses one byte, carries an old nonce or a
      secret the hub did not issue is refused and writes one audit row.

### Binding

- [x] No name is bound before the operator's passkey signs it; a call that
      names itself before that gets the handshake answers only.
- [x] After a hub restart, one card lists every pending binding with name
      and fingerprint, and one passkey assertion binds them all.
- [x] A second session asking for a name held by a live secret is refused,
      and the operator gets exactly one security message naming both
      fingerprints.

### Lifetime

- [x] A secret older than 24 h is refused, and the session's next call
      leads to a new binding request.
- [x] After a hub restart every old secret is refused.

### Tools

- [x] Session A bound to "Main 2.0" and session B bound to "Stage 2.0":
      B calling `operator_message` with `to` "Main 2.0" is refused, and A's
      later check of the same message matches (the 289 hole closed).
- [x] `decision_request` from B with `agent` "Main 2.0" is refused; without
      `agent` the card names "Stage 2.0".
- [x] A decision rule whose glob matches "Main 2.0" does not accept a
      decision that B asked.
- [x] `rule_request`, `review_request`, `review_withdraw` and
      `decision_withdraw` record the bound name; `AGENT_CAP` counts per bound name.

### Unsigned calls

- [x] Unsigned, `initialize`, `ping`, `tools/list` and the binding request
      are answered; a `tools/call` of every other tool, `review_list` and
      `credential_leak_list` included, is refused and writes one audit row.

### Subagents

- [x] A subagent's call reaches the hub through its parent's proxy and is
      recorded under the parent's bound name; the audit row names the
      parent.

### Audit

- [x] Every MCP call, reads included, adds one audit row with the bound
      name and the fingerprint; no row holds the secret.

### Tests

- Unit: signature check with tampered byte, stale nonce and foreign secret
  as negative controls; one live secret per name; no binding without the
  passkey; the 24 h end; the bound name against each self-naming argument;
  `rule_matches()` on the bound name; the handshake-only answer per tool.
  `tests/test_hub_mcp.py` and `tests/test_hub_operator_message_once.py`
  extended, each new case with a negative control that passes the impostor
  on HEAD. `call_prepared` and the door (`tests/test_mcp_proxy.py`): exact
  bytes signed, a tool outside the scope, a changed file, a link, a pipe, a
  peer outside the session or of another account, a spend through the door.
- Integration: `approval.py request` and `leaks.py` through `call_prepared`
  against a running hub, accepted from the bound session and refused
  unsigned, unbound and under another name
  (`tests/test_hub_operator_tasks.py`, `tests/test_leaks_hub.py`); the push
  hook's waiver re-read through a real door for the waiving session, another
  bound name, an unbound key and no session (`tests/test_hub_review_waiver.py`,
  `tests/test_hooks.py`); the install's registration
  (`tests/test_orchestrator_migration.py`).
- Integration: two real MCP clients through the stdio proxy against a
  running hub: binding by one signed card, an impostor confirmation
  refused, the real recipient's confirmation matched, a subagent call
  recorded under its parent, a hub restart forcing a new binding.
- E2E: the binding card in Chromium: pending bindings listed with name and
  fingerprint, one passkey signs them, the audit view shows the calls by
  name; screenshots at 1366 and 390; 306 design check green.
