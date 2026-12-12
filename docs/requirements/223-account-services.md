# 223 - Account Services

## User Story

As the operator, I want the Account popup to list my services and let me set
each up right there, so that a missing connection never leaves me at
"Loading connections ...".

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Settings-style list** (operator pick): Matrix, OpenProject, GitHub and
   Gravatar, one row each with its state (Connected, Not connected); a click
   expands the row's setup in place (token, Sign in with OpenProject,
   Gravatar e-mail), the existing signed flows of 191. Rejected: one
   "Connect a service" sheet, a link to Controls.
2. **No endless loading**: the list draws at once from what the hub knows;
   a failed read shows its reason and Retry.
3. The avatar top left (219) opens this popup.
4. **A guided sheet per service** (operator pick 2026-12-04, card
   5e90428fe8d8a464): the popup shows only the four rows; "Set up ›" opens a
   short step sheet, one step visible at a time with Back: open the right
   page (new tab), paste what it shows, Test, Done. Errors say the fix in
   plain words. Rejected: inline expand, one assistant for all services.
5. **OpenProject: Sign in first, token as fallback** (card a6c4cbfd02654467):
   after the URL a large "Sign in with OpenProject" (OAuth, client
   `infinito-hub` of the core branch prefilled, client id under Advanced);
   below it "Use an API token instead", which opens `<url>/my/access_token`
   in a new tab and shows one paste field. Rejected: segmented switch,
   token only.
6. **Matrix: both ways** (card 33b5e577ed3eaaed): homeserver prefilled
   (`matrix.infinito.nexus`); either paste an access token from Element
   (Open Element in a new tab, path Settings › Help & About › Access Token
   shown) or sign in once with user name and password, after which the host
   client keeps only the token in the Secret Service and drops the
   password. The homeserver field accepts typing (it did not).
7. **GitHub: deep link and paste** (card ba6d8a5240fcb371): "Create a token"
   opens GitHub's new fine-grained token page in a new tab; the sheet lists
   the permissions to tick (Issues: read, Pull requests: read and write,
   Contents: read); paste, Test, Done. Rejected: reusing the gh login.
8. Per-agent infinito.nexus identities are a requirement of their own
   (brainstorm 2026-12-04, cards bb1fbe667a532db9 to 8ee0453b46d29cd1).

Host key pairing and sealing (security review of 2026-12-04, design given by
the coordinator; defence in depth, one new signed step only):

- **Pairing**: the host client `client/connections.py` owns two P-256 keys,
  one that signs its requests and one that secrets are sealed to
  (`client/hostkey.py`); both private keys live in the Secret Service under
  `kvb-orchestrator-host`, stored on stdin. Until it is paired the client
  only offers the public keys (`POST /api/host/offer`, signed by the offered
  key itself).
- **Pairing by typed code** (operator decision on card c6d699caab9eaae2,
  2026-12-04: "Type the host's code"; hardened by the round-4 review):
  `connections.py --code` offers the key with a fresh random pairing code
  (`secrets`, twelve base32 characters, 60 bits, shown as
  `ABCD-EFGH-IJKL`) and prints it; the offer carries only the commitment
  sha256(code, signing key, the offer's random salt)
  (`hostkey.pair_offer`, `code_commitment`), so nothing public derives the
  code. The timer's cycle no longer offers. The pairing card shows one
  field, "Enter the code the host shows", and a Pair button; it lists no
  offer. The hub recomputes the commitment of the typed code for every kept
  offer, compares in constant time and pairs only the one exact match; a
  wrong code gets a clear error that names no offer. The passkey still
  signs `pair_item()` of that offer (`/api/host/pair`), anchored with
  `after`, the audit seq of the `host.pair` row before it; each pairing
  appends a `host.pair` row, and the hub loads `host-client.json` only when
  its proof verifies and its `after` names the row before the newest one,
  so an older pairing file written back pairs nothing (the switch's
  `switch_item(after)` pattern). Offers are one per signing key, at most
  256 live ones, each for ten minutes; a full set refuses a new key and
  never displaces a live offer, a repeat, which only the key itself can
  sign, replaces its own commitment. No limit counts the caller's address:
  every process on the host reaches the hub from the same address, so it is
  no identity.
- **Page pin of the host key** (round-5 review: anything that writes hub
  state, audit.db included, can roll the pairing back, so the anchor above
  is defence in depth only): `--code` also prints the key fingerprint, and
  the passkey prompt reads "Pair the host with code X, key fingerprint Y",
  with Y computed by the page from the offered keys
  (`Connections.hostFingerprint`), never taken from the hub, so the
  operator compares it with the host's output. Once that pairing is
  confirmed, this browser pins the sealing key and fingerprint in
  localStorage (per hub origin, `Connections.pinHost`; re-pairing replaces
  the pin). Before sealing any secret the page compares the hub's host key
  with the pin (`Connections.sealingKey`): a mismatch seals nothing and
  shows "The host key changed since you paired. Pair again." with the Pair
  field, and no pin yet asks to pair in this browser first, with no trust
  on first use of hub state.
- **Setup nonces**: the page draws each setup's nonce itself (32 random
  bytes, `Connections.drawNonce`); the hub hands out no nonce, so an
  unproven caller has nothing to take. The connect route spends the nonce
  only once the passkey proof holds, until that approval expires, and
  refuses a spent one at sign and at connect time.
- **Signed requests**: `/api/connect/jobs`, `/api/connect/status`,
  `/api/principals/jobs`, `/api/principals/report` and the Matrix client's
  claim, report, status and replies posts take only a request signed by the
  paired key over method, path, time, nonce and the body's sha256
  (`X-Kvb-Host-Time`, `X-Kvb-Host-Nonce`, `X-Kvb-Host-Signature`); the time
  lies within 60 s, not before the hub started (a restart forgets the
  nonces), and each nonce is taken once. Offers keep their nonces in a cache
  of their own, so no offer crowds the paired host out; a full cache
  refuses the request instead of forgetting a nonce younger than two
  minutes, so no flood makes a captured request new again. Any other
  request gets 403 before a job is touched.
- **Sealing**: the page encrypts each secret to the paired sealing key with
  WebCrypto (ephemeral ECDH P-256, HKDF-SHA256 salted with the ephemeral
  point, AES-256-GCM; `Connections.seal`), bound by its additional data to
  its purpose (`secret:<nonce>`, `oauth-code:<state>`,
  `oauth-verifier:<state>`, the state being the flow's nonce), so the hub
  only ever holds ciphertext. The passkey signs an OAuth start's PKCE S256
  challenge with its item, and the host client exchanges a code only with a
  verifier whose challenge is the signed one, so a hub that swaps in the
  code and verifier of its own flow gets nothing exchanged. The passkey signs the sha256 of the sealed
  ciphertext (`hostkey.sealed_digest`), which differs per seal, so the hub
  holds nothing to test a guessed password against; hub and host client
  check it against the ciphertext. Without a pairing the popup sends no
  secret and says why, and the hub refuses one. The OAuth code still
  crosses the hub's callback query, since the redirect URI is the hub and
  OpenProject answers the code flow in the query; the hub keeps nothing of
  it, and without the verifier sealed to the host client PKCE lets no one
  redeem it.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["👤 A · Account"]
        A1["📋 Service rows with state"] --> A2["⚙️ Inline setup per row"]
        A2 --> A3["🔁 Error with reason and Retry"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] The popup lists the four services with their state within one second
      of opening, connected or not (`page-connections.js` openAccount draws
      the rows before the read, `connections.js` rows; timing runs after the
      install in `tests/e2e/test_account_popup_e2e.py` TestAccountServices).
- [x] A click on a row opens its setup (the sheet of decision 4); saving runs
      the signed flow of 191 and the row turns Connected
      (`page-connections.js` serviceSheet, sendToken, matrixLogin,
      openprojectSignin; `connections.py` queued_token, connect_matrix_login;
      `client/connections.py` connect_job; `tests/test_hub_account_services.py`
      TestAccountServicesHub). The passkey signs a token or password only as
      the digest of its sealing, bound to a single-use nonce the page draws
      and the proven setup spends, never a digest of the secret itself
      (`connections.py` fresh_nonce, spend_nonce, spent_item; `hostpair.py`
      sealed_secret; `client/connections.py` opened_job, sealed_matches;
      negative controls for another seal, the plain sha256, another nonce, a
      reused nonce and an expired approval:
      test_negative_control_a_digest_of_another_seal_or_the_plain_sha256_is_never_queued,
      test_negative_control_a_reused_nonce_is_refused,
      test_negative_control_a_setup_whose_approval_expired_is_refused,
      test_the_signed_digest_of_one_secret_differs_per_seal_so_the_hub_cannot_test_guesses,
      test_negative_control_the_host_client_refuses_a_secret_of_another_nonce_or_the_plain_sha256).
- [x] An OAuth code or verifier sealed for another flow does not open on
      the host client, and a code and verifier the hub swaps in are never
      exchanged, since the passkey signs the PKCE challenge
      (`tests/test_hub_connections.py`
      test_negative_control_a_code_or_verifier_sealed_for_another_flow_does_not_open_on_the_host,
      test_negative_control_a_code_and_verifier_of_the_hubs_own_flow_swapped_into_a_signed_flow_are_never_exchanged).
- [x] Offers of other keys never lock the paired host client out nor make
      a captured offer new again, a request signed before the hub started is
      refused, a full offer set refuses a new key and never displaces a live
      offer, and an older pairing file written back pairs nothing
      (`hostpair.py` HostDesk, first_time, host_refusal, paired_host;
      `tests/test_hub_principal_credentials.py` TestHostPairing
      test_negative_control_offers_of_other_keys_never_lock_the_paired_host_out,
      test_negative_control_a_captured_offer_replayed_after_a_flood_of_fresh_key_offers_is_refused,
      test_negative_control_a_request_captured_before_a_hub_restart_is_refused_after_it,
      test_negative_control_a_full_offer_set_refuses_new_keys_and_never_displaces_the_real_offer,
      test_negative_control_an_older_pairing_file_written_back_after_a_newer_pairing_pairs_nothing).
- [x] The page seals only to the host key this browser pinned when it
      paired: another key, as after a rollback of hub state, or no pin seals
      nothing and says why; the prompt names the code and the fingerprint the
      page computed, only a confirmed pairing pins, and `--code` prints the
      code and the fingerprint (`connections.js` hostFingerprint, pinHost,
      sealingKey; `page-connections.js` pairHost, hostRow;
      `tests/test_hub_principal_credentials.py`
      test_negative_control_a_host_key_other_than_the_one_this_browser_pinned_or_no_pin_seals_nothing,
      test_negative_control_the_page_pins_the_key_it_computed_and_refuses_any_other_seal,
      test_the_pairing_prompt_names_code_and_the_fingerprint_the_page_computed_and_only_a_confirmed_pairing_pins;
      `tests/test_hub_connections.py`
      test_the_code_command_prints_the_code_and_the_key_fingerprint_and_the_printed_code_pairs).
- [x] Pairing by typed code: the code is fresh per offer and never derived
      from the public keys; after 64 attacker offers the typed code of the
      real host still pairs it, a wrong code gets a clear error naming no
      offer, and no key whose code was not typed pairs; an unproven flood of
      setups spends no nonce (`hostkey.py` pair_offer, code_commitment,
      typed_code; `hostpair.py` offered; `page-connections.js` hostRow;
      `tests/test_hub_principal_credentials.py`
      test_negative_control_the_code_is_fresh_per_offer_and_never_derived_from_the_public_keys,
      test_negative_control_a_flood_of_64_offers_never_hides_the_typed_code_and_pairs_no_key_whose_code_was_not_typed,
      test_negative_control_the_credential_route_refuses_unsigned_wrong_digest_and_reused_nonces_and_unproven_setups_spend_none).
- [x] The page seals every token and password to the paired host client;
      the hub holds and hands out ciphertext only, and only to the paired
      host client's signed request (`connections.js` seal, sealingKey;
      `connections.py` queued_secret; `hostpair.py` sealed_secret;
      `client/connections.py` opened_job; `tests/test_hub_account_services.py`
      test_a_signed_github_token_waits_sealed_in_memory_for_the_host_client_once,
      test_a_matrix_sign_in_round_trip_keeps_only_the_token;
      `tests/test_hub_principal_credentials.py`
      test_a_secret_the_page_seals_opens_only_with_the_host_key_and_for_its_purpose
      seals in node with the page's own code).
- [x] Without a paired host client the popup sends no secret and says why,
      and the hub refuses one (`page-connections.js` sendToken, matrixLogin,
      openprojectSignin; `connections.js` UNPAIRED;
      `tests/test_hub_principal_credentials.py` TestHostPairing
      test_negative_control_without_a_paired_host_client_the_hub_takes_no_secret,
      TestSheetModel
      test_negative_control_without_a_paired_host_client_the_sheet_sends_no_secret_and_says_why).
- [x] The popup shows the pairing: paired with its fingerprint, and one
      field for the code the host shows with a Pair button, no offer list;
      pairing needs the offering key's own signature, its typed code and the
      operator's passkey, and a hand-edited pairing file pairs nothing
      (`page-connections.js` hostRow; `hostpair.py`; TestHostPairing).
- [x] Only the paired host client reports connection states
      (`tests/test_hub_account_services.py`
      test_the_paired_host_client_may_report_github_and_nobody_else).
- [x] When the read of `/api/connections` fails the popup shows the reason
      and Retry, never a lasting "Loading" (`page-connections.js`
      readConnections, drawAccount; `connections.js` failure, advice;
      `tests/test_hub_account_services.py` TestPopupModel, TestPopupSource).
- [x] Each service's sheet shows one step at a time; every "open the page"
      step opens the exact page in a new tab (`target="_blank"`,
      `rel="noopener"`) (`page-connections.js` drawSheet, newTab;
      `connections.js` elementUrl, tokenPage, GITHUB_TOKEN_PAGE;
      `tests/test_hub_account_services.py` TestPopupSource with a negative
      control).
- [x] OpenProject: Sign in is the primary action, the token path one link
      below it ("Connect with OAuth" and "Connect with token"); Matrix: the
      prefilled homeserver accepts typing, token and password sign-in both
      work, no password is stored; GitHub: the permission checklist shows
      before the paste field (`page-connections.js` openprojectSignin,
      serverStep, githubCreate; `client/connections.py` matrix_login;
      `tests/test_hub_account_services.py` TestPopupSource,
      TestHostClientServices).
- [x] No button without a visible label or tooltip (the blank GitHub key
      button is gone) (`page-connections.js` serviceRows;
      `tests/test_hub_account_services.py` TestPopupSource).

### Tests

- Unit:
  - [x] the rows from a connections payload (none, some, all), and the error
        state, with a negative control (`tests/test_hub_account_services.py`
        TestPopupModel).
- Integration:
  - [x] `/api/connections` answers with every service and its state when
        nothing is stored (`tests/test_hub_account_services.py`
        TestAccountServicesHub).
- E2E:
  - [x] Chromium at 1366 and 390: empty hub shows four Not connected rows, a
        row opens its sheet, the Matrix homeserver takes typed text, a
        failing read shows Retry (`tests/e2e/test_account_popup_e2e.py`;
        runs after the install).
