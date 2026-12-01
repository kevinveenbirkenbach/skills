# 126 - Signed GitHub Actions from the Hub

## User Story

As the operator, I want to review, comment, merge, close and label pull
requests and issues from their Match cards, each confirmed with my
passkey, so that I manage GitHub without leaving the hub and no agent can
act there in my name.

## Decisions (operator-confirmed 2026-11-29; do not re-litigate)

1. **Signed, run on the host**: every write is a passkey-signed operator
   action carried out on the host with the operator's `gh` login, like the
   hub's command rows; the hub container holds no token. An agent cannot
   start one. Rejected: a write token in the hub.
2. **Actions**: review (approve or request changes, with the per-file and
   line comments of 123 as review comments), comment and reply (mentions
   of 108), merge (repo default method, refused while checks are red),
   close or reopen, add or remove labels.
3. **Card gestures**: on a PR card, Accept = approve (merge is a separate
   button with its own passkey), Reject = request changes with the
   comments; on an issue card, Accept = comment, Reject = close.
4. **Scope split**: MIG stays read-only for Infinito detail; the hub owns
   all GitHub writes (agreed with MIG 2026-11-29).
5. *(not recorded in this file)*
6. *(not recorded in this file)*
7. **Host confirms destructive writes** (operator, 2026-11-29): merge,
   close and request changes additionally need a confirmation on the
   host: a desktop notification showing the exact action, repo, number,
   title and short head sha with an Allow button; no click within 120 s
   or Deny means refused, nothing sent, and the card shows "refused on
   host". Comment, label and approve run on the signature alone. A host
   without a notifier (notify-send with a session bus) refuses the
   destructive writes (fail closed). One GitHub proof covers the items of
   ONE card only, run as one job in the signed order; the host refuses a
   payload that holds any other hash. The owners and sources live in the
   host file `~/.config/kvb-orchestrator/github-sources.json`, inside the
   approvers mount the hub sees read-only, changed only by an operator row
   (`client/github_sources.py --file ... --owners ... --on ...`); the hub
   shows them read-only with a copy button for that row. Rejected: a host
   policy only, without a click; accepting the hub as trusted.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["✍️ A · Signed actions"]
        A1["🔐 Passkey-signed action record"] --> A2["🛰️ Host runner calls gh"]
        A2 --> A3["🃏 Card gestures and merge button"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Actions

- [x] Accept on a fixture PR card asks for the passkey and hands the host
      runner exactly one `gh` review approve call with the card's comments.
- [x] Merge is refused with a reason while a check is red.
- [x] An action record without a valid passkey signature is refused by the
      host runner and nothing reaches GitHub.
- [x] Merge, close and request changes run only after Allow on the host
      notification; Deny, silence or no notifier refuse with "refused on
      host" and send nothing (decision 7).
- [x] Merge waits until every check run (all pages) is completed green and
      the combined status is success; pending, queued and conclusionless
      runs count as not green.
- [x] A card's batch runs as one job in order: a close never follows a
      failed comment; a payload with a hash of another card or kind is
      refused.
- [x] The owners come only from the host sources file; the hub settings
      hold mig only.

### Tests

- Unit:
  - [x] Action records, signature check, the gh argument lists per action
        (python).
- Integration:
  - [x] The host runner against a stub `gh` executes each action and
        refuses unsigned or altered records.
- E2E:
  - [ ] A Match spec approves, comments on and closes fixture items with a
        stubbed passkey and stub `gh`.
