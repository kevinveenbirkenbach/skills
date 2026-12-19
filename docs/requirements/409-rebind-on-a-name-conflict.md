# 409 - Rebind on a name conflict

## User Story

As the operator, I want a restarted agent session to ask for its old name and get it back with one passkey signature, so that a restart never leaves an agent blocked without a card I can see, and its open cards stay reachable.

## Decisions (operator-confirmed 2026-12-19; do not re-litigate)

1. **Rebind instead of refusal** (pick 3aaebd66): `caller_bind` for a name another live session key holds no longer fails. It records a pending ask that names the key it replaces and answers `pending` with that key's fingerprint as `replaces`. Today `CallerDesk.ask()` in `orchestrator/kvb_orchestrator/callers.py` answers `TAKEN`, and `Callers.caller_conflict()` only writes one deduplicated log entry, so the operator sees no card. Rejected: a conflict card that only unbinds the old key, because every restart then needs two signatures and the old cards stay orphaned; a heartbeat that unbinds a silent key by itself, because the name would move without the operator's signature.
2. **One signature moves the name**: the Bind card shows the agent name, the new fingerprint and the replaced fingerprint. Signing it binds the new key and retires the old one inside one `CallerDesk.bind()` call under its lock, so no moment exists in which two keys or no key hold the name. A retired key is never taken again (`CallerDesk.retire()`).
3. **The signed item names both keys**: `caller_item()` gains the replaced fingerprint, so a proof over a plain binding cannot confirm a rebind, and the other way round.
4. **Open cards follow the name**: review and decision cards record the agent name (`reviewing.py`), and the new key acts under that same name. The `bound:` call of a rebind lists the open review and decision cards of that name with id and title, so the new session can follow them up. The old session's withdraw tokens are gone; withdrawing such a card goes through the hub.
5. **Visible, not only logged**: a pending rebind stands under Waits on Operator like every Bind card, marked `replaces <fingerprint>`. The log entry of `caller_conflict()` stays for the audit.
6. **Same limits as a bind**: names that `alike()` folds together count as one name; a key that already holds a name cannot rebind another (`BOUND_ONCE`); `KEYS_LIMIT` applies. A rebind whose replaced key was unbound before the signature fails as stale, and the agent asks again.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement 409"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔑 A · Binding desk"]
        A1["🧩 ask() records replaces instead of TAKEN"] --> A2["🔁 bind() binds the new key and retires the old one"]
        A2 --> A3["🧾 caller_item() names both fingerprints"]
        A3 --> A4{"🧪 Unit tests green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🃏 B · Card and call"]
        B1["🖼️ Bind card shows replaces"] --> B2["📻 bound: call lists the open cards"]
        B2 --> B3{"🧪 Integration and e2e green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on a real restart?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Binding desk

- [ ] `caller_bind` for a name another live key holds answers `pending` with `replaces` set to that key's fingerprint and raises no error (unit on `Callers.caller_bind`).
- [ ] `callers_view()` lists the pending rebind with agent, fingerprint and replaces (unit).
- [ ] Confirming the rebind binds the new key and retires the old one in one `CallerDesk.bind()` call; the old key's next call is refused as retired (unit).
- [ ] A passkey proof over a plain binding item does not confirm a rebind of the same key and name (unit).
- [ ] A rebind whose replaced key was unbound before the signature fails as stale and binds nothing (unit).
- [ ] A key that already holds a name gets `BOUND_ONCE` when it asks for another (unit).

### Cards and calls

- [ ] The `bound:` call of a rebind names every open review and decision card of that agent name with id and title (integration).
- [ ] A plain bind's `bound:` call is unchanged (integration).

### Hub page

- [ ] The Bind card of a rebind shows `replaces <fingerprint>` beside the new fingerprint, and one passkey signature completes it (e2e).

### Tests

- **Unit**: `CallerDesk.ask()`, `bind()` and `retire()` for the rebind, the stale and the `BOUND_ONCE` cases; the item with both fingerprints.
- **Integration**: `caller_bind` then `confirm_callers` through the handler with a test passkey proof; the `bound:` text with open cards.
- **E2E**: Chromium signs a rebind card with a virtual authenticator, and the old key's next call is refused.
