# 227 - Principal Credentials

## User Story

As the operator, I want each internal principal to act on Matrix, OpenProject
and the forges under its own account without ever seeing its credentials, so
that every action is attributable and no secret leaks through an agent.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Accounts by hand** (card 220283bf5fa89dae): the operator creates each
   principal's infinito.nexus accounts; the hub stores their credentials
   per principal in the Secret Service through the guided sheets of 223.
   Rejected: core provisioning, the hub creating users.
2. **Principals never see credentials** (card a5bb784a92b182c8): an agent
   calls a skill script; the hub checks the calling session's principal and
   its rights; the host client acts with that principal's token. Every
   action is audited (212), rate limited and revocable in the hub.
   Rejected: tokens in the environment, token files.
3. **Everything incl. forge** (card 5edda4649cd26a27): Matrix (talk in
   allowed rooms as itself), OpenProject (its own work packages: read,
   comment, status), and the forges (commits, issues and pull requests
   under its own account on Gitea or GitHub). Rejected: Matrix only,
   Matrix and OpenProject only.
4. **Scope per principal and service**: the operator grants each service and
   its limits (rooms, projects, repositories) per principal; nothing is
   allowed by default.
5. **Passkey signing stays on, switchable off by hand** (identity
   brainstorm 2026-12-04): a setting switches passkey signing off; switching
   it off is itself signed with the passkey, shown as a warning while off and
   logged in the audit stream; switching it on needs no signature.
   Credentials, grants and session bindings need the passkey whatever the
   switch says.

Implementation note: an agent reaches its principal only through the hub's
MCP connection. `initialize` issues an `Mcp-Session-Id`; `principal_bind`
asks the operator to bind that session to one internal principal, which the
operator signs in the hub (the card shows the agent name and the session's
fingerprint, never the id). `principal_act` queues an action without any
secret; the host client `client/connections.py` (timer of 191) checks the
grant's passkey signature again, looks up exactly that principal's token in
the Secret Service and calls the service. The hub answers no route, tool or
report with a credential, so an agent asking for one is refused (see the
negative controls below); outside the hub the agent sandbox is the boundary
(residual risks below). The switch's first effect is narrow: while off,
the speech threshold, the desktop popups and the Gravatar e-mail change
without the passkey (`passkeyswitch.py` SWITCHABLE_KINDS); requirement 228
widens it behind SSO.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm + cards"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["🔐 A · Credentials"]
        A1["🗝️ Per-principal secrets, grants per service"] --> A2["🛰️ Host client acts for the calling principal"]
        A2 --> A3["🧰 Skill scripts: matrix, openproject, forge"]
        A3 --> A4{"🧪 Unit, integration and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, security review, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Store and grants

- [x] Credentials are stored per principal and service in the Secret Service;
      no hub file, log, transcript or API answer contains one
      (`client/principal_items.py` credential_item, credential_attributes;
      `principals.py` confirm_credential: the passkey signs the digest of the
      sealed token (223, `hostkey.sealed_digest`), the page seals the token to the paired host
      client (223, host key pairing), the hub holds the ciphertext only until
      `client/connections.py` opens it, credential_problem (`client/jobchecks.py`)
      checks it again and stores it on stdin; `people.py` credentials keeps state only;
      `tests/test_hub_principal_credentials.py` TestPrincipalHub, a grep over
      the hub state, the queued jobs and every answer finds no token).
- [x] Replacing a credential with a new url clears the old Secret Service
      item under the same passkey signature, and drops the principal's queued
      actions on that service (`principals.py` credential_items,
      confirm_credential; test_replacing_a_credential_at_another_url_clears_the_old_item_under_the_same_signature).
- [x] A grant ends after at most 30 days (`principal_items.py` GRANT_SECONDS,
      the grant item's `expires`); renewing signs a new grant; the hub refuses
      an expired grant and a grant beyond 30 days (`principals.py`
      grant_change, principal_act; `page-principals.js` renew;
      test_negative_control_an_expired_grant_is_refused_by_the_hub_and_a_grant_beyond_30_days_is_not_signed).
- [x] A principal without a grant for a service, room, project or
      repository is refused with the reason, before any call leaves the host
      (`principals.py` principal_act; `client/principals.py` act_refusal,
      openproject_act checks the work package's project;
      `tests/test_hub_principal_credentials.py` TestHostClient, TestPrincipalHub).

### Acting

- [x] A skill script call acts under the calling session's principal; a call
      naming another principal is refused (MCP `principal_bind`,
      `principal_act`, `principal_status` in `mcp.py`; the session is the
      hub-issued `Mcp-Session-Id`, bound by a signed `bind_item()` in
      `principals.py`; `tests/test_hub_principal_credentials.py`
      test_negative_control_a_call_naming_another_principal_or_ungranted_room_never_leaves_the_host).
- [x] Every action lands in the audit log with principal, service, target
      and outcome; a rate limit per principal and service holds (audit kinds
      `principal.act`, `principal.bind`, `principal.credential`;
      `PrincipalDesk.admit`, ACT_LIMIT per ACT_WINDOW;
      `tests/test_hub_principal_credentials.py`
      test_a_bound_session_acts_as_its_principal_with_its_own_token_audited_and_no_token_reaches_the_hub,
      test_the_rate_limit_per_principal_and_service_holds).
- [x] Revoking a grant or a credential in the hub stops the next call; the
      host client clears a revoked credential only under its signature
      (`principals.py` confirm_grant, confirm_revoke; `client/principals.py`
      cleared; `tests/test_hub_principal_credentials.py`
      test_revoking_a_grant_or_the_credential_stops_the_next_call,
      test_a_signed_revocation_clears_and_an_unsigned_one_does_not).
- [x] A credential reads `revoking` until the host client reports it
      cleared, then `revoked`. Signed clears and grant revocations wait in
      `principal-pending.json` (mode 0600, hub state directory) and are
      handed out on every take until the host client reports them done or
      refused, across hub restarts; none is dropped unreported, and a file
      that is unreadable or not `{clears: {}, revocations: {}}` (valid JSON of
      the wrong shape included) is refused and never overwritten
      (`principals.py` pending_work,
      change_pending, settle_clears, principal_report;
      test_a_clear_is_handed_out_until_reported_and_survives_a_hub_restart,
      test_negative_control_an_unreadable_pending_file_is_never_overwritten).
- [x] The host client takes a signed clear however late it arrives (the
      signature, not the approval's lifetime, counts), and refuses one signed
      before the newest store of that credential, so a replayed old clear
      never removes a newer token (`client/principals.py` cleared,
      GrantLedger stored, superseded;
      test_a_signed_clear_taken_long_after_its_approval_expired_still_clears,
      test_negative_control_a_clear_signed_before_the_newest_store_of_its_credential_clears_nothing).
- [x] A revocation also drops the matching queued and taken actions, which
      end as refused in `principal_status` and the audit log; the host client
      runs signed credential clears and grant revocations before any action
      (`PrincipalDesk.drop`, `Principals.dropped`; `client/principals.py`
      act_cycle; test_negative_control_an_action_queued_before_a_grant_or_credential_revocation_never_runs,
      test_negative_control_the_host_clears_before_it_acts_and_refuses_a_grant_revoked_behind_the_hubs_back,
      TestDeskLimits test_revoking_drops_queued_and_taken_actions_of_that_target_only).
- [x] The host client keeps its own signed revocation list and the newest
      grant per target (`client/principals.py` GrantLedger, file
      `principal-grants.json` beside its replay store): it keeps one
      watermark per principal, service and target, the signing time (the
      approval's `expires`, as for clears) of the newest grant or revocation
      it saw, and before every action refuses an expired grant and any grant
      signed before that watermark, whatever end the grant names, so a hub
      replaying an old, a longer or a revoked grant proof acts for nobody
      (test_negative_control_an_expired_revoked_or_superseded_grant_is_refused_by_the_host_itself,
      test_negative_control_an_older_longer_grant_replayed_after_a_shorter_regrant_was_revoked_is_refused).
      An unreadable ledger refuses every grant and keeps revocations pending
      (test_negative_control_an_unreadable_grant_ledger_refuses_every_grant_and_keeps_revocations_pending).
- [x] The operator unbinds a bound session on the principal's sheet, and a
      session unbinds itself with the MCP tool `principal_unbind`; both need no
      signature, since they only take rights away, drop the session's queued
      actions and are audited (`principals.py` unbind_session,
      principal_unbind; `page-principals.js` unbind;
      test_the_operator_or_the_session_itself_unbinds_without_a_signature_and_its_queued_actions_drop).
- [x] Taken actions lapse as failed after INFLIGHT_SECONDS without a report,
      at most INFLIGHT_LIMIT are out at once; no limit keys on the caller's
      address, which is no identity on one host. Setup nonces are drawn by
      the page and spent only by a proven setup, so an unproven flood holds
      no slot; a flood of bind requests drops the oldest and never refuses a
      new one (`principals.py` PrincipalDesk.take, ask; `connections.py`
      ConnectQueue.spend; TestDeskLimits
      test_negative_control_a_flood_of_bind_requests_drops_the_oldest_and_never_refuses_a_new_one).

### Passkey signing switch

- [x] Switching passkey signing off needs a passkey signature over
      `switch_item()`, writes an audit row and shows a warning banner while
      off; switching it on needs no signature (`passkeyswitch.py`;
      `page-passkey.js` signingSwitch; `page-screens.js` the `signing-off`
      banner; `tests/test_hub_principal_credentials.py` TestSigningSwitch).
- [x] A switch file edited by hand, or one whose proof lists another item,
      reads as on; credentials, grants, bindings, the host key pairing and the
      switch itself need the passkey while it is off (`passkeyswitch.py`
      signing_state, passkey_required; `approving.py` challenge_for,
      operator_proven).
- [x] The off item names the audit seq of the newest switch on
      (`switch_item(after)`, audit kind `passkey.on`), so an old off proof
      written back after any switch on reads as on
      (test_negative_control_an_old_off_proof_written_back_after_a_switch_on_reads_as_on).

### Trust boundaries and their negative controls

All in `tests/test_hub_principal_credentials.py`:

- [x] Unsigned: test_negative_control_the_credential_route_refuses_unsigned_wrong_digest_and_reused_nonces_and_unproven_setups_spend_none,
      test_negative_control_bind_needs_the_operators_signature_and_a_live_request,
      test_negative_control_an_unsigned_foreign_or_other_principals_grant_is_refused.
- [x] Wrong digest, reused nonce: the credential route test above (a sent
      digest other than the signed one); an expired approval:
      test_negative_control_a_setup_whose_approval_expired_is_refused in
      `tests/test_hub_account_services.py`; a seal other than the
      signed digest is refused by the hub, one sealed for another setup by
      the host client:
      test_negative_control_a_token_other_than_the_signed_digest_or_sealed_for_another_setup_is_refused.
- [x] Other principal: test_negative_control_a_call_naming_another_principal_or_ungranted_room_never_leaves_the_host,
      test_negative_control_the_keyring_attributes_of_two_principals_never_meet.
- [x] External principal: test_negative_control_an_external_principal_holds_no_grant_credential_or_session.
- [x] Agent session or any local caller asking for a credential:
      test_negative_control_an_agent_session_or_any_unpaired_local_caller_gets_no_credential
      (no tool reads one, an unknown tool and a token action are refused, a
      forged session id is refused; the job routes refuse a page, an unsigned
      local client and a foreign host key with 403 and keep every job; the
      paired host client gets ciphertext only).
- [x] Spoofed, replayed, stale or tampered host client requests:
      test_negative_control_a_spoofed_report_replayed_stale_or_foreign_request_changes_nothing,
      TestHostPairing (offer signed by another key, pairing without the
      passkey or without the typed code, a hand-edited pairing file, no
      secret taken while unpaired, a captured request replayed after an
      offer flood or after a hub restart).
- [x] Disable signing without a signature: test_negative_control_switching_off_without_a_valid_signature_is_refused,
      test_negative_control_a_hand_edited_or_replayed_switch_file_reads_as_on,
      test_negative_control_an_old_off_proof_written_back_after_a_switch_on_reads_as_on.
- [x] The security review's probes P1 to P5 (act after grant revoke, act
      before credential clear, token theft from `/api/connect/jobs`, spoofed
      report, revived off proof) now fail as attacks: 0 calls, item cleared,
      ciphertext only, 403 with the state kept queued, signing on. The
      second review's probes R1 to R4 (offer flood locks the paired host
      out, offers block the real offer, late clear dropped, clears lost on
      restart) fail too: 200, offer taken, cleared and handed out until
      reported, clears kept in `principal-pending.json`.

### Hooks for 228

- `passkeyswitch.py` SWITCHABLE_KINDS and passkey_required() decide what the
  switch frees; SSO widens it there.
- `principals.py` acting_principal() and ACTING_ROLES are the one check of
  who may act; an SSO login names its internal principal through it.

### Residual risks

- An unsandboxed process of the operator's Unix user can ask secret-tool
  for any item itself; the agent sandbox is the boundary there.
- A hub restart drops every session binding; the agent binds again.
- Any local process that reaches `/mcp` may ask for a binding; the operator
  compares the agent name and the session fingerprint before signing.
- No limit keys on the peer address. A local flood of bind requests can
  push the agent's pending request out (the agent asks again), and a flood
  of more than 256 offers within ten minutes, or more than 4096 offer
  requests within two minutes, makes `--code` wait until the flood's offers
  expire; it never displaces a live offer, and neither flood forges a
  binding or a pairing.
- A pairing file written before the `host.pair` anchor (no `after`) reads
  as unpaired; the operator pairs once more after the update, and each
  browser pairs once to pin the host key.
- Anything that writes hub state, audit.db included, can roll the hub's
  pairing back; the page pin keeps secrets off a retired key, but a rolled
  back host key still takes jobs (ciphertext sealed to the pinned key only).
  The OAuth callback page seals the code only when the key and fingerprint
  the hub names match this browser's pin, else it seals nothing and says
  why, as the popup does.
- Closed (operator card 7cba4afb6222be2f, 2026-12-05): OAuth account
  substitution. A code another account authorized against the public PKCE
  challenge exchanges, but its tokens stay pending until the passkey
  confirms the account, and the host client activates them only when
  `/users/me` names the signed account again (191 decision 8).
- LOW: the passkey-off switch (`passkeyswitch.py` signing_state) has no
  page-side pin; a writer of hub state can revive an old off proof. A pin
  is not trivial there (the page cannot tell a fresh off from a revived
  one), so it stays a residual.
- The host client orders grants and revocations by the second its approval
  was signed; a grant signed in the same second as a newer revocation of
  its target is refused, and the operator signs it again.
- A request the host client signed with a clock running ahead of the hub's
  could outlive a hub restart within its 60 s window; host client and hub
  run on one host and share its clock.
- A hub that withholds a grant revocation from the host client is bounded by
  the grant's expiry of at most 30 days.
- The Matrix client's claim, report, status and replies posts need the
  paired host key (test_hub_matrix.py
  test_negative_control_claims_reports_status_and_replies_need_the_paired_host_key);
  the runner and avatar host clients and the Matrix jobs read still call
  with the `X-Kvb-Orchestrator` header only; none of their routes carries a
  credential.
- Commits and pull requests under a principal's account (decision 3) are
  open: this requirement covers forge comments and issues.

### Tests

- Unit:
  - [x] the grant check per service and target, with a negative control (a
        grant for room A never allows room B)
        (`tests/test_hub_principal_credentials.py` TestPrincipalItems,
        TestHostClient test_negative_control_a_grant_for_room_a_never_allows_room_b,
        TestSheetModel).
- Integration:
  - [x] a fake Matrix, OpenProject and forge server: calls carry the right
        principal's token, refused calls never reach the server, the audit
        rows appear; a grep over hub state and logs finds no token
        (`tests/test_hub_principal_credentials.py` TestPrincipalHub,
        TestHostClient with the Python fakes SecretService and Services).
- E2E:
  - [x] Chromium: grant a principal one Matrix room, revoke it, the next
        send is refused with its reason; the warning while passkey signing
        is off (`tests/e2e/test_principal_credentials_e2e.py`; runs after the
        install).
