# 209 - Tend Security

## User Story

As the operator, I want an agent to check every new Dependabot, code
scanning and secret scanning alert, fix the real ones and hand me only the
decisions to dismiss, so that security alerts close fast without an agent
waiving its own findings.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Skill**: `kvb-ci-tend-security`, routed by `kvb-ci-tend`, woken by
   the tend trigger (206).
2. **Validity check** per alert: is the vulnerable code reachable from a
   shipped path, is it a false positive.
3. **Real alert**: fixed in a `kvb-org-swarm` sidetree at the 90/5 bar; a
   version pin only with its proven cause, never a patch pin.
4. **Dismiss is the operator's**: a false positive or an unreachable alert
   becomes a decision card with the evidence and the restrictive option
   recommended. Rejected: the agent dismissing with a reason (an agent
   waiving its own findings). *(Issue 97 replaced the fixed recommendation:
   the card recommends the answer the agent names from the evidence, or
   none.)*
5. **Secrets at once**: a secret scanning alert is a radio call to the
   operator naming the secret type and where to rotate it, never its
   value.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛡️ A · Alerts"]
        A1["🔍 Reachable, false positive; fix sidetree or dismiss card"] --> A2{"🧪 Unit and integration green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🃏 B · Dismiss card"]
        B1["🗳️ Decision card with evidence"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Alerts

- [x] A real alert gets a sidetree branch whose score block meets 90/5.
- [x] No alert is dismissed without the operator's answer on its card.
- [x] A secret alert sends one call to the operator without the secret's
      value.

### Tests

- Unit:
  - [x] `tests/test_tend_security.py`: routing per alert kind, the dismiss
        card, the secret call without a value; negative controls.
- Integration:
  - [x] `tests/test_tend_security_flow.py`: a fake alert reaches its
        sidetree or its card.
- E2E:
  - [x] `test_tend_security_e2e.py`: the dismiss card with its evidence and
        the restrictive option first.
