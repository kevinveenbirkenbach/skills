# 290 - Post-Quantum Host Keys

## User Story

As the operator, I want the host client's sealing and signing keys to resist
a future quantum attacker, so that secrets sealed to the host today cannot
be opened later from recorded ciphertext.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Sealing first, hybrid**: secrets sealed by the hub page to the host
   (orchestrator/client/hostkey.py `opened` :316-331, today P-256 ECDH,
   HKDF-SHA256, AES-256-GCM) move to X25519 + ML-KEM-768 hybrid (both
   shared secrets into HKDF, info `kvb-orchestrator-seal-v2`). Recorded
   ciphertext is the harvest-now-decrypt-later risk; signatures are only
   checked live within 60 s (:44-48, :173). Rejected: ML-KEM alone (no
   classical fallback while implementations are young).
2. **Signing later**: the request signature (ECDSA P-256, `signed_headers`
   :287-289) moves to ML-DSA-65 hybrid in a follow-up, once the browser side
   has a vetted implementation.
3. **Library**: Python `cryptography` with ML-KEM support where available;
   the browser seals with Vendored JavaScript ML-KEM: one pinned,
   hash-checked file under vendor/; every browser gets the hybrid; its audit
   status is checked and reported before the release (operator pick
   2026-12-09). `cryptography` gets declared as a client dependency
   (today undeclared: orchestrator/requirements.txt lists only jinja2).
4. **Migration**: pairing (`pair_item` :130) offers v2; a host paired on v1
   keeps working until it re-pairs; the hub page refuses v1 sealing once
   the host announces v2.
5. **Pinned client requirements + CI pin**: the host client needs Python
   cryptography >= 48 for ML-KEM; a pinned client requirements file for the
   host client that the install uses, and the CI test dependency group
   pinned so CI runs the ML-KEM path (operator pick 2026-12-09).
6. **Refuse v1 after v2**: once a host holds a v2 (X25519 + ML-KEM-768)
   key, it refuses v1 seals and new v1 pairings; the refusal names why
   (operator pick 2026-12-09).
7. **Upgrade to 0.6.x before the card**: replace the vendored
   @noble/post-quantum 0.5.1 with the latest 0.6.x, sha256-pinned like
   today (operator pick 2026-12-09).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Sealing v2"]
        A1["🔐 Hybrid KEM key in hostkey.py"] --> A2["🌐 Hub page seals v2"]
        A2 --> A3["🔁 Pairing announces v2"]
        A3 --> A4{"🧪 Unit + E2E seal/open green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> AF{"💬 Operator feedback, pairing screenshots?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Host

- [x] `hostkey.py` generates and stores an X25519 + ML-KEM-768 sealing key in
      the Secret Service entry next to the existing keys.
- [x] A v2 envelope opens only with both shared secrets; flipping one byte of
      either KEM ciphertext fails the AES-GCM tag.
- [x] `cryptography` is declared in the client's dependency file.

### Hub page and pairing

- [x] A host announcing v2 receives only v2 envelopes.
- [x] A v1-paired host still opens v1 envelopes until it re-pairs.

### Tests

- Unit: v2 seal/open round trip, tamper, missing library; negative control.
- Integration: hub route hands a v2 envelope to a fake host.
- E2E: Chromium seals a secret to a paired v2 host; the host opens it.
