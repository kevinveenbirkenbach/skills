# 385 - Match Cards Never Silently Missing

## User Story

As the operator, I want every card an agent sends to show on Match within
seconds, or else a visible reason why not, so that I never see "No card
waits" while cards wait, and no agent has to ask whether I saw its card.

## Decisions (operator-confirmed 2026-12-15; do not re-litigate)

1. **Nothing hides silently**: cards the browser dropped or handed back
   count in the hidden eye and come back with Unhide; their key includes
   the row's added time, so a re-added row with the same command shows
   again; dropped keys expire after 7 days. Rejected: clearing the
   stores at each load (loses the operator's real drops).
2. **Errors look like errors**: a failed or hung fetch (aborted after
   10 s) keeps the previous deck and shows "Hub unreachable since …";
   the empty deck appears only after a successful answer with no card.
   On the server, an exception in one card serves that card as an error
   card and the rest normally; any unhandled error answers 500 JSON.
   Rejected: retry silently (hides the outage).
3. **Light polls, also off-screen**: `/api/match` answers with an ETag
   (304 when unchanged) and without diffs, which load per card when it is
   shown; the deck is polled at the Match refresh even when another page
   is open, and the Tasks badge shows new cards at once. Rejected: push
   over WebSocket (a new channel for one page).
4. **Calls wait for the rebind** (pick 3e93af99): session keys stay in
   memory only. After a restart the binding cards come first on the deck
   with one "Sign all" for every known agent fingerprint, and an agent's
   MCP call waits up to 10 minutes for its binding instead of failing,
   then goes through. Rejected: keys on disk (a bearer secret readable by
   any process of the operator's user); refusing until rebind as today
   (cards sent in the window are lost).
5. **Agents check, not assume**: MCP `match_visible(id)` answers
   `{listed, operator_polled_s_ago}`; `kvb-match`, decision and review
   flows call it 30 s after sending and radio the operator only when the
   card is listed but the operator view has not polled for 60 s.
6. **Bind requests are Match cards** (operator 2026-12-16, pick
   c8c2f1f9f2f61735, refines decision 4): every session that waits for
   the passkey is its own card of kind Bind on the deck, ahead of the
   other cards, with the agent's avatar and name and the key's
   fingerprint large enough to compare. Accept signs every waiting
   session with one passkey (the card says how many); Reject unbinds that
   one key, and its agent asks again with a new key. A session that asks
   again later gets a new card of its own. No banner or section above the
   deck. Rejected: a banner above the deck (breaks the card design); one
   card listing all sessions (one card, one agent); Accept signing only
   its own session (one passkey tap per agent after a restart).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🙈 A · Nothing hides silently"]
        A1["👁️ dropped and handed count in the eye, key with added time, 7-day expiry"] --> A2{"🧪 Unit + E2E green, negative control red?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🚨 B · Errors look like errors"]
        B1["🧱 per-card isolation, 500 JSON, fetch timeout, keep deck, unreachable notice"] --> B2{"🧪 Unit + E2E green?"}
        B2 -- "🔴 no: fix" --> B1
    end
    B2 -- "🟢 yes" --> C1
    subgraph C["⚡ C · Light polls"]
        C1["🏷️ ETag, diffs per card, off-screen polling, badge"] --> C2{"🧪 Integration + E2E green?"}
        C2 -- "🔴 no: fix" --> C1
    end
    C2 -- "🟢 yes" --> R1
    subgraph R["🔁 R · Restart"]
        R1["⏳ calls wait for the rebind, Sign all"] --> R2{"🧪 Integration + E2E green?"}
        R2 -- "🔴 no: fix" --> R1
    end
    R2 -- "🟢 yes" --> D1
    subgraph D["🔎 D · Self-check"]
        D1["📡 match_visible MCP, skills call it"] --> D2{"🧪 Unit + integration green?"}
        D2 -- "🔴 no: fix" --> D1
        D2 -- "🟢 yes" --> DF{"💬 Operator feedback on screenshots?"}
        DF -- "✏️ changes" --> A1
    end
    DF -- "👍 fits" --> E1["🏁 Review, commit card, install from local"]
```

## Acceptance Criteria

### Nothing hides silently

- [ ] A card whose key is in the dropped store counts in the hidden eye,
      and Unhide shows it (E2E).
- [ ] A handed-back card counts in the hidden eye while held (E2E).
- [ ] An operator row removed and added again with the same command and
      payload shows on the deck (E2E).
- [ ] A dropped key older than 7 days no longer hides its card (unit).

### Errors look like errors

- [ ] A rejected fetch on a fresh page shows "Hub unreachable since …"
      and never "No card waits" (unit over drawMatch, E2E with the hub
      stopped).
- [ ] A fetch that does not answer within 10 s is aborted and polling
      continues (unit with a fake clock).
- [ ] A record that raises inside `match_cards` yields one error card and
      every other card unchanged (unit, Python).
- [ ] An unhandled exception in a handler answers 500 with a JSON body
      (integration).

### Light polls

- [ ] A second `/api/match` with the first answer's ETag gets 304 and no
      body (integration).
- [ ] `/api/match` carries no diff hunks; opening a card loads its diff
      (integration, E2E).
- [ ] With another page open, a card added by an agent raises the Tasks
      badge within two refresh intervals (E2E).

### Restart

- [ ] After a hub restart, a `decision_request` sent before the rebind
      returns its card id once the operator signs, and the card is listed
      (integration).
- [ ] The binding cards lead the deck after a restart and one "Sign all"
      binds every known fingerprint (E2E).
- [ ] Each waiting session shows as one Match card of kind Bind ahead of
      the other cards, with avatar, name and fingerprint, and no
      `.match-bindings` section exists (E2E at 1366x768 and 390x844).
- [ ] Accept on one Bind card signs every waiting session with one
      passkey assertion and every Bind card leaves the deck (E2E).
- [ ] Reject on a Bind card posts `/api/callers/unbind` with its
      fingerprint and only that card leaves (E2E).
- [ ] A session that asks again after a signing shows a new Bind card
      (E2E).
- [ ] A call still unbound after 10 minutes fails with a clear error
      naming the missing binding (unit with a fake clock).

### Self-check

- [ ] `match_visible(id)` answers `listed: true` for a pending card and
      `listed: false` for an unknown id (unit).
- [ ] `operator_polled_s_ago` grows while no browser polls and resets on
      the next poll (integration).
- [ ] `kvb-match` and the decision flow call it after sending
      (unit over the skill scripts).

### Tests

- Unit: the Python and Node criteria above, each with a negative control
  that fails on the base code.
- Integration: ETag/304, diff-free list, 500 JSON, `operator_polled_s_ago`,
  a call held across a restart until the rebind.
- E2E: hidden-eye counts for dropped and handed cards, re-added row,
  unreachable notice, off-screen badge; screenshots for the operator.
