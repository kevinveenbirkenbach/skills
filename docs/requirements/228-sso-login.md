# 228 - SSO Login

## User Story

As the operator, I want to sign into the hub with my infinito.nexus account
and keep the passkey as the second factor for signed decisions, switchable
off only by a signed change, so that login is simple and signing stays
deliberate.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **SSO login, passkey for signing** (card 8ee0453b46d29cd1): opening the
   hub signs in through infinito.nexus SSO (OIDC, Keycloak); every signed
   decision still needs the passkey. A future operator agent signs in with
   its own SSO identity and a signing key the operator grants it.
2. **Passkey signing can be switched off**: a setting turns passkey signing
   off; switching it off is itself a signed change (passkey), audited, and
   while it is off a permanent badge in the header says so. Switching it
   back on needs no signature. Rejected: passkey only, SSO replacing the
   passkey.
3. Only internal principals (226) may sign in.
4. **Passkey off frees only today's kinds** (card d6aa9f72418463ab): while
   passkey signing is off, only the three switchable kinds of 227 go
   through with the SSO session; every other decision still needs the
   passkey. Rejected: everyday decisions too; everything except the switch.
5. **Open until the first mapping** (card 56754797ad4ca4cd): until a
   principal holds an `sso` identity the hub works as before; the operator
   maps the first identity under a passkey signature, and from then on
   browsers need a session. Lockout recovery: clear the `sso` section of
   `settings.json` on the host. Rejected: mapping through a host command.

Implementation note: the hub itself runs the OIDC code flow (`sso.py`,
`oidc.py`): authorization code with PKCE S256, state and nonce, redirect
`http://localhost:<port>/api/sso/callback`, a public client without secret.
Issuer, client id and scopes are the `sso` section of the hub settings
(`oidc.sso_setting`), changed only under a passkey signature
(`signing.sso_item`, `view.py` signed_changes) whatever the switch says; the
proof is kept in `sso-proof.json` beside the settings and verified again on
read, so settings written without it set nothing up. Unlike
the 191 connections, the token exchange does not go through the host client:
the login holds no secret worth the Secret Service (the ID token is verified
and dropped, access and refresh tokens are discarded), the host client polls
every 60 s, and the hub already dials the internet itself (`redirects.py`,
`transport.py`, now with a bounded GET). A hub without egress refuses the
login with the reason. The ID token is verified against the issuer's JWKS
(RS256 or ES256, cached an hour, fetched again once per minute at most for an
unknown `kid`), discovery endpoints must lie at the issuer's origin, and
`iss`, `aud`/`azp`, `exp`, `iat` and `nonce` are checked. The issuer and
subject map to a principal through an identity of kind `sso` in `people.db`
whose value is `issuer|subject` (`oidc.identity_of`), stored and matched
byte-exact (`people.identity_key`; OIDC subjects are case-sensitive, every
other identity kind still folds case), so the same subject at
another issuer maps to nobody and identities stored without an issuer stop
matching. Each `sso` mapping keeps the operator's passkey proof in its
`identities` row (`people.assign`), verified again on read
(`sso.sso_mapped`); a mapping without a valid proof maps nobody and does not
shut the gate. Nothing is created, an unknown identity and any principal
`acting_principal()` refuses (external, or internal without the operator or
agent role) get a refusal page. The session is server side, in memory, idle
2 h, absolute 12 h, and ends on any change of issuer or client id. Each login
issues a fresh token that the signed-in page keeps in its tab's
`sessionStorage` (per origin, port included) and `session.js` sends as
`X-Kvb-Session` on every same-origin fetch; the browser cookie
`__Host-kvb_session` (`Secure; HttpOnly; SameSite=Strict; Path=/`) is the
second half: an API route needs both, the cookie alone opens none. A page
load or subresource (the hub page, Gibberlink, stored review pages, file
frames, avatars, voice recordings, the accounts export) cannot carry a header
and needs the cookie of a live session. Chromium and Firefox keep a `Secure`
cookie on `http://localhost`; the Python test client sends what it is given.
A login keeps the browser cookie while another tab holds a live session, so
tabs never sign each other out, and issues a new one otherwise. A
`SameSite=Lax` flow cookie on the callback path binds each login to the
browser that started it: it carries state, start time and browser under an
HMAC seal of a per-process secret that also covers issuer and client id, and
nonce and PKCE verifier derive from the state under that secret
(`SsoDesk.flow`, `derived`, `finish`). The hub keeps nothing per started
login, so a flood of unauthenticated starts fills nothing and never blocks a
browser's login; a finished state is remembered for 10 min so no flow cookie
finishes twice; a refused callback ends no session. `POST /api/sso/logout`
signs the browser out in every tab. Once SSO is set up and any principal
holds a signed `sso` identity, the gate goes by route and method, never by a
request header. Passkey signing switched off takes effect only while that
gate is shut (`signing_effective`); until then every change still needs the
passkey and the badge reads "Passkey off: no effect". The page signs only the
challenge it derives itself from the payload (base64url SHA-256 of its
canonical JSON, `page-passkey.js` challengeOf), never the one the hub sends
beside it. The fake provider
(`tests/oidc_fake.py`) answers on an http loopback port, which only a hub
built with `sso_loopback=True` dials; that field is set by Python test code
alone, never by `open_hub`, `server.py`, the settings or the environment.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm + cards"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["🔑 A · Login"]
        A1["🌐 OIDC login, internal only"] --> A2["🔏 Passkey signing switch, signed off"]
        A2 --> A3{"🧪 Unit, integration and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, security review, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] Without a session the hub redirects to the infinito.nexus SSO login and
      back; an external principal is refused (`handler.py` admitted,
      own_guarded, document, sso_login, sso_callback; `sso.py` sso_start,
      sso_finish; `tests/test_hub_sso.py`
      test_without_a_session_the_hub_redirects_to_the_sso_login_and_back_and_the_session_opens_every_browser_route,
      test_negative_control_an_external_principal_is_refused_with_a_clear_page;
      green after the security review fixes; against the fake provider, not
      yet against the infinito.nexus realm).
- [x] Signed decisions still ask for the passkey while passkey signing is on
      (`passkeyswitch.py` unchanged; the SSO settings need it too:
      test_changing_the_sso_settings_needs_the_passkey;
      `tests/test_hub_principal_credentials.py` TestSigningSwitch).
- [x] Switching passkey signing off requires a passkey signature over that
      change, writes an audit row and shows a permanent header badge
      (signature and audit row: `tests/test_hub_sso.py`
      TestSigningSwitchBehindSso; the badge `#signing-badge` in the header,
      `page-screens.js`, is proven only by the E2E below, not run yet).
- [x] Switching it on again needs no signature and removes the badge (no
      signature: test_switching_off_needs_the_session_and_the_passkey_and_on_needs_neither_signature;
      the badge's removal: E2E below, not run yet).

### Route classification

By route and method (`handler.py` own_guarded, document, admitted), whatever
headers a request carries:

- Own guard only, no session: `GET /api/sso/login`, `GET /api/sso/callback`,
  the OpenProject callback of 191 (a cross-site redirect without the Strict
  cookie; its sealing POST is gated), `/vendor/*` (public libraries the
  sandboxed Gibberlink encoder loads from an opaque origin), `/mcp`, the hook
  posts and waits (`POST /api/asks`, `/api/decisions`, `/api/asks/ran`,
  `/api/match/stale`, `/api/match/snapshot`; `GET /api/asks/<id>`,
  `/api/decisions/<id>`), the host-signed routes (`/api/connect/jobs|status`,
  the principal jobs and report, `/api/host/offer`, the Matrix and the mail
  client with `/api/matrix/jobs` and `/api/mail/jobs`), the runner routes
  (`/api/runner/*`, `/api/sources/wanted|details`, `/api/github/wanted`), the
  client reads (`/api/humans/wanted`, `/api/match`, `/api/host`) and
  `GET /api/reviews/<id>`.
- Cookie of a live session: `/`, `/gibberlink`, `/reviews/<id>/page|files`,
  the file frames, avatars, voice recordings and the accounts export.
- Cookie and token header: every other route, each page read under `/api/`,
  every guarded POST (passkey, signing, settings, inbox, principal,
  connection and pairing routes, `/api/sso`, logout) and `PATCH /api/view`;
  each keeps its guard header, Origin check and passkey proof behind the
  session.

### Residual risks

- The hub page's HTML carries the state it starts with, and a document route
  needs the cookie alone. A listener on any other localhost port gets that
  cookie from one same-site request it lures the browser into (cookies do not
  isolate ports), as does a local process that reads it from the profile;
  either can then load the page and its state without the token. Any local
  process still reaches the own-guard routes as before 228. Closing the first
  needs a page that loads its state through the API: scheduled as decision 7
  of 238 (card 97ccd55de402fb1e).
- A state writer can roll the `sso` settings back to an earlier signed
  section only together with that section's proof, which the hub no longer
  keeps once a newer one is stored.
- A hub restart signs every browser out; logout ends the hub session only,
  the issuer's own session stays, so the next login may pass silently. A new
  tab has no token in its `sessionStorage` and signs in again (silently while
  the issuer's session lives).
- Lockout recovery (decision 5): clear the `sso` section of `settings.json`
  on the host.

### Tests

- Unit:
  - [x] the signing switch: off needs a proof, on does not; negative control
        (`tests/test_hub_sso.py` TestSigningSwitchBehindSso:
        test_negative_control_a_proof_without_a_session_or_a_session_without_a_proof_leaves_signing_on;
        test_negative_control_switched_off_while_sso_binds_no_browser_signing_stays_in_effect;
        TestUnits: the settings, the `issuer|subject` identity, discovery,
        ES256, session lifetimes and the sealed flow cookie;
        `tests/test_hub_passkey_page.py`: the page's own challenge, canonical
        JSON against the hub's, exact item lists; green after the second
        security review).
- Integration:
  - [x] a fake OIDC provider: login, callback, session; external refused;
        PKCE and state checked (`tests/oidc_fake.py`, `tests/test_hub_sso.py`
        TestLogin, TestGateBootstrap, TestTestModeOff, each refusal a
        negative control: wrong or replayed state, a foreign browser and an
        altered flow cookie, wrong nonce, issuer, audience or age, bad
        signature, unknown key, alg none, PKCE mismatch, external, unknown
        identity, the same subject at another issuer or without one,
        internal guest, the cookie alone or with another tab's token, a
        request without browser headers, a junk callback, a flood of
        unauthenticated starts, a change of issuer or client, settings or
        mappings written without the passkey, loopback issuer outside test
        mode; each fix of both review rounds and the byte-exact identity
        reverted in a copy fails its control).
- E2E:
  - [x] Chromium: SSO round trip against the fake provider, the badge after
        a signed switch-off (`tests/e2e/test_sso_login_e2e.py`; written, runs
        after the install).
