# 191 - Account Popup: Connections

Source: operator request of 2026-12-03 ~11:20, relayed by Stage 2.0.

## User Story

As the operator, I want a click on my picture to open an account popup where I
connect Matrix, OpenProject and other services, so that the hub reaches them
without manual setup.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Entry point**: a click on the operator avatar of 190 opens the popup.
2. **Automate where possible** (webhooks); simplicity has priority.
3. **Check what is realistic** while the hub runs locally (no public URL
   for inbound webhooks).

4. **Secret Service** holds every credential, as the GitHub token of the
   Repos menu does; the hub shows only connected, the account and the
   expiry. Rejected: KeePass, the hub settings.
5. **Polling** (agent's call, delegated by the operator 2026-12-04): the hub
   asks each service every 60 s. A webhook needs the local hub reachable
   from outside through a tunnel; the hub signs and spools host jobs, so a
   public entry is new attack surface even behind HMAC. Rejected: a tunnel,
   and a switch between both (no safe receiver to switch to).
6. **OpenProject both ways** (operator pick): an API token pasted into the
   popup, or OAuth with PKCE whose redirect is
   `http://localhost:<port>/api/connect/openproject/callback`, which the
   browser on the same host reaches. Core gets told what its OpenProject
   role must preconfigure for the OAuth application, on a feature branch:
   <https://github.com/infinito-nexus/core/pull/3473> (client `infinito-hub`,
   public, PKCE, scope `api_v3`; API basic auth stays on for the token path).
7. **Services now**: Matrix, OpenProject, GitHub (the token state of the
   Repos menu in one place) and the operator's Gravatar e-mail.
8. **Confirm the account after login** (operator card 7cba4afb6222be2f,
   2026-12-05): PKCE binds a code to the verifier, not to the account, and
   the challenge is public in the authorize URL, so a code another account
   authorized could be swapped in. The host client therefore holds the OAuth
   tokens pending, asks `/users/me` and reports only the login, never the
   display name; the popup asks "Logged in as login. Is this your
   account?", every character outside printable ASCII shown as its code
   point. Confirm signs the url, the client id, the account login and the
   flow nonce as the page built them from what it showed: the hub refuses
   fields that differ from its state, and the page signs only a payload
   listing exactly that item's hash (security review 2026-12-05). Cancel
   signs nothing and the host client discards the tokens. The host client
   activates the tokens only when `/users/me` names the signed account
   again for the same url, client id and nonce, and discards them after ten
   minutes unconfirmed, paired or not.

Implementation note: the hub container reaches neither the Secret Service
nor an outside host, so the host client `client/connections.py`
(`kvb-orchestrator-connections.timer`, every 60 s) stores what the popup
queued and asks Matrix and OpenProject who the credentials belong to. Since
the security review of 2026-12-04 the page seals every secret (token,
password, OAuth code and PKCE verifier) to that client's own key, so the hub
holds ciphertext only, in memory only, never in a file; only the paired
host client takes it, with a request its key signs (223, host key pairing),
and it checks the passkey signature and the digest again before it stores
anything.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm + questions"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["🔌 A · Connectors"]
        A1["🔑 Signed token and OAuth PKCE start, callback, in-memory jobs, host client into the Secret Service"] --> A2{"🧪 Unit and integration green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🪪 B · Popup"]
        B1["🪪 Avatar click opens Matrix, OpenProject, GitHub, Gravatar"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Popup

- [x] A click on the operator avatar in the header opens the account popup.
- [x] The popup shows Matrix, OpenProject, GitHub and the Gravatar e-mail,
      each service with connected or not, the account, the method and the
      expiry, or why it is not connected.
- [x] While the popup is open it refreshes every 60 s and keeps the input
      of a form being filled.
- [ ] ~~GitHub shows the token state of the Repos menu (`delete_ready`) and
      offers its "Store token" operator row.~~ superseded by 223 (operator
      pick 2026-12-09)
- [ ] ~~Matrix offers the existing connect row while it is not connected.~~
      superseded by 223 (operator pick 2026-12-09)

### OpenProject

- [x] Token: the passkey signs the url, a single-use hub nonce and the
      digest of the token sealed to the host client (223), never the token
      or a digest of it; `POST /api/connect/openproject/token` queues it only
      with that signature and only for the sealed token whose digest was
      signed.
- [x] OAuth: the passkey signs the url, the client id and a single-use hub
      nonce, which becomes the state; the hub answers
      an authorize URL with that state, a PKCE S256 challenge and the
      redirect `http://localhost:<port>/api/connect/openproject/callback`.
- [x] The page makes the PKCE verifier, sends its S256 challenge and the
      verifier sealed to the host client; the callback page seals the code in
      the browser and posts it to `/api/connect/openproject/code`; the hub
      keeps nothing of the query and logs the path only (`connections.py`
      start_openproject_oauth, openproject_callback, callback_view,
      connect_openproject_code; `templates/callback.html.j2`, `callback.js`;
      `exchange.py` log_request; `tests/test_hub_connections.py`
      test_an_oauth_flow_round_trip_seals_the_code_and_the_verifier_in_the_browser_for_the_host_client,
      test_negative_control_an_oauth_start_without_a_challenge_or_a_sealed_verifier_is_refused).
- [x] The callback accepts a state of a flow this hub started less than
      ten minutes ago, once; a forged or reused state is refused.
- [x] After the exchange the host client holds the tokens pending in the
      Secret Service under their own key, which sampling never reads, and
      reports only the login `/users/me` names; the popup asks "Logged in
      as login. Is this your account?" with Cancel and Confirm 🔑
      (`client/connections.py` connect, signed_in_as, held_pending,
      pending_report; `connections.py` pending_of; `page-connections.js`
      accountConfirm; `connections.js` visible;
      `tests/test_hub_connections.py`
      test_an_oauth_flow_round_trip_seals_the_code_and_the_verifier_in_the_browser_for_the_host_client,
      test_negative_control_only_the_login_names_the_account_never_the_display_name;
      `tests/test_hub_account_services.py`
      test_the_popup_asks_whether_the_signed_in_account_is_yours_and_confirm_signs_the_item_it_showed).
- [x] Confirm sends the account item the page showed; the hub refuses it
      once its state differs, the page signs only a payload listing exactly
      that item (`page-passkey.js` asksExactly), and the host client
      activates the tokens only when `/users/me` names the signed account
      for the same url, client id and nonce, else discards them and reports
      "account mismatch" (`connections.py` shown_account;
      `client/connections.py` confirm_account;
      `tests/test_hub_connections.py`
      test_negative_control_a_hub_swapped_code_of_another_account_is_never_activated,
      test_negative_control_a_sign_in_swapped_after_the_page_showed_it_is_never_signed_or_activated,
      test_negative_control_a_confirmation_of_another_flow_activates_nothing_one_field_at_a_time;
      `tests/test_hub_account_services.py`
      test_the_passkey_signs_only_a_payload_listing_exactly_the_items_the_page_showed).
- [x] Cancel signs nothing and the host client discards the pending tokens;
      unconfirmed tokens are discarded after ten minutes
      (`client/connections.py` settled_pending;
      `tests/test_hub_connections.py`
      test_cancel_signs_nothing_and_the_host_client_discards_the_pending_tokens,
      test_an_unconfirmed_sign_in_expires_after_ten_minutes_and_its_tokens_are_discarded,
      test_negative_control_a_confirmation_after_the_expiry_activates_nothing;
      E2E `tests/e2e/test_account_popup_e2e.py` TestAccountConfirm).
- [x] A token or a code waits in the hub's memory only, sealed, and is
      handed once to the paired host client's signed request
      (`GET /api/connect/jobs`); an unsigned or foreign request gets 403 and
      removes no job (`handler.py` host_signed; `hostpair.py` host_refusal;
      `tests/test_hub_connections.py`
      test_a_pasted_token_waits_sealed_in_memory_for_the_paired_host_client_once,
      test_negative_control_an_unpaired_host_client_only_offers_its_key_and_takes_nothing).

### Host client

- [x] `client/connections.py` checks every job's passkey signature again
      and refuses a forged job before anything is stored.
- [x] It stores an API token under the key `client/openproject.py` reads
      and the OAuth tokens under their own key, in the Secret Service only,
      the secret on stdin.
- [x] It exchanges an authorization code with its PKCE verifier and
      refreshes an access token before it expires.
- [x] It asks Matrix (`whoami`) and OpenProject (`/users/me`) every 60 s and
      reports connected, account, expiry, reason and method only.
- [x] `client/openproject.py` samples with an OAuth access token when no API
      token is stored.

### Tests

- Unit:
  - [x] connection items, the authorize URL with PKCE, the report filter,
        the popup's state line (`tests/test_hub_connections.py`).
  - [x] negative control: a token other than the signed digest is refused.
  - [x] the host client stores a token on stdin and exchanges and refreshes
        OAuth tokens against a stubbed OpenProject.
- Integration:
  - [x] a connector round trip against a stubbed service: sign, start
        OAuth, callback, host client cycle, `/api/connections` shows the
        account and no secret.
  - [x] a forged job is refused by the host client; an unsigned token is
        never queued.
- E2E:
  - [x] Chromium: the popup opens from the avatar and shows each service's
        state (`tests/e2e/test_account_popup_e2e.py`).
