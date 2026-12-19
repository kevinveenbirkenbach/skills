---
name: kvb-infinito-login
description: Use safe login strategies for Infinito.Nexus apps.
version: 0.1.0
author: Kevin Veen-Birkenbach, Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [Infinito.Nexus, login, Keycloak, LDAP, OAuth2]
    related_skills: []
---

# Infinito.Nexus Login Strategies

Use this skill to authenticate to an Infinito.Nexus application without crossing
credential origins or mistaking identity-provider authentication for application
authentication. It covers the four observed patterns: Keycloak with vault-backed
OTP, oauth2-proxy in front of an application, a native LDAP form, and exact
origin binding for every credential entry.

## When to Use

- An Infinito.Nexus app redirects to `auth.veen.world` or another Keycloak realm.
- An oauth2-proxy callback returns to an application that may still require login.
- An app exposes its own username/password form backed by LDAP.
- A browser-vault or KeePass entry must be selected for a specific app origin.

Do not use this skill to bypass CAPTCHA, passkeys, device approval, closed
registration, access controls, or another person's account.

## Prerequisites

- The exact HTTPS origin, application, account, and requested read/write scope.
- A vault-backed login handle bound to the exact origin; never copy a secret
  between entries or type a secret through ordinary browser automation.
- A vault-backed OTP source when Keycloak requests a one-time code.
- Operator approval for any account or application setting change.

## Procedure

1. Open the exact application URL and record the first redirect. Completion
   criterion: the current origin and visible login form are known.
2. Classify the flow:
   - Keycloak: the page is on the configured identity-provider origin and has
     username/password fields.
   - oauth2-proxy: the app login redirects to Keycloak and includes an
     `/oauth2/callback` target.
   - Native LDAP: the callback returns to the app's own login page with its own
     username/password form.
   Completion criterion: one flow is selected from the observed URL and fields,
   not from the application's name.
3. For Keycloak, fill only with the handle bound to the identity-provider
   origin. Submit, then use the same handle's protected OTP operation if a
   one-time-code challenge appears. Completion criterion: no secret or OTP is
   visible in page text, logs, screenshots, or model output.
4. For oauth2-proxy, treat the identity-provider result as intermediate. Follow
   the callback and inspect the target application. Completion criterion: the
   target app shows its authenticated landing page or an authenticated account
   control; a return to the app's login form is failure.
5. For a native LDAP form, use only a separate handle bound to the app origin.
   Do not reuse the Keycloak-bound handle manually, even if both services use
   the same directory account. Completion criterion: the app's own account or
   authenticated landing state is visible.
6. If a form needs a credential that is not available at its exact origin, stop
   at the origin boundary. Use a documented server-side vault mirror or import
   path; never create a fresh generated password as a substitute for copying an
   existing one. Completion criterion: the credential binding is proven by
   metadata and the target origin matches exactly.
7. Read back the canonical post-login state and log out after a login-only
   verification. Completion criterion: the intended account and target app are
   both verified, then the session is unauthenticated again.

## Quick Reference

- Keycloak + OTP: exact identity-provider handle -> protected fill -> protected
  OTP -> inspect callback.
- oauth2-proxy: verify the callback and then verify the app session.
- Native LDAP: exact application-origin handle -> native form -> app session.
- Origin mismatch: stop; do not broaden, copy, guess, or fall back.

## Pitfalls

- A successful Keycloak sign-in is not proof that the application session exists.
- An app showing `Log in` after an oauth2-proxy callback is an application-login
  failure, not a reason to submit the local form with an identity-provider
  credential unless a separate exact-origin handle exists.
- `generate: false`, an omitted password field, or a successful metadata edit is
  not proof that a vault entry reused another entry's secret.
- Never log passwords, OTP seeds, OTP values, recovery codes, or secret-bearing
  notes. Report only origins, handles, field counts, and non-secret states.

## Verification

A login is successful only when the exact origin binding, intended account,
identity-provider result (if used), and target application session are all read
back. For login-only checks, verify normal logout. If any stage returns to an
anonymous form, classify the complete login as failed and preserve the evidence
without attempting unsafe credential fallbacks.
