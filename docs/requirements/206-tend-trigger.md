# 206 - Tend Trigger

## User Story

As the operator, I want a host service to watch the pull requests, issues
and security alerts of every registered repository and to wake only the
owning agent, and only when something new arrived, so that tending costs no
tokens while nothing happens and no finding waits for a loop tick.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Hub runner, not the agent**: a timer `kvb-orchestrator-tend.timer`
   runs `track.py` of `kvb-ci-observe` for every repository the
   `kvb-ci-tend` skill registered. Rejected: a `/loop` cron in an agent
   (tokens on every tick, also when quiet); GitHub webhooks (the hub is
   local and would need a public endpoint).
2. **Cheap polling**: every 5 minutes with conditional requests (ETag); a
   304 answer costs no rate limit and starts nothing.
3. **Wake on change only**: a fingerprint `track.py` has not seen and no
   agent acked becomes one radio call to the repository's owner, naming
   the tender skill (`kvb-ci-tend-prs`, `-issues`, `-security`) and the
   fingerprint, never the finding's text. Since 466 the new fingerprints
   of one skill in one repository share a call. Since issue 133 a call for
   several names their number and the command that lists them, and an alert of
   a rule on style calls nobody.
4. **Delivery ack**: an owner who does not ack the fingerprint within 30
   minutes gets the call once more; the Tasks card of the repository then
   shows "agent not listening". Needs the self-renewing radio listener
   (the 6-hour listen timeout, reported by Avatar 3.0 on 2026-12-04).
5. **Registry**: `kvb-ci-tend add <repo> --owner <agent>`, `remove`,
   `list`; the registry lives in the council directory.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⏱️ A · Runner timer"]
        A1["🔁 Registry, ETag polling, call on new fingerprint"] --> A2{"🧪 Unit and integration green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["📮 B · Delivery ack"]
        B1["🔔 Re-send after 30 min, not-listening marker"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Runner

- [ ] `systemctl --user list-timers` lists `kvb-orchestrator-tend.timer`
      after `make install`.
- [x] A poll whose answers are all 304 sends no radio message.
- [x] A new fingerprint sends exactly one call to the registered owner;
      the call holds the tender skill and the fingerprint, no finding text.
- [x] An acked fingerprint never sends again.

### Delivery

- [x] No ack within 30 minutes: one more call, and the card shows
      "agent not listening".

### Tests

- Unit:
  - [x] `tests/test_tend_trigger.py`: registry add, remove and list; 304
        sends nothing; new fingerprint calls once; ack silences; re-send
        after 30 minutes; negative controls.
- Integration:
  - [x] `tests/test_hub_tend.py`: the runner pass against a fake GitHub
        reaches the radio store and the card state.
- E2E:
  - [x] `test_tend_trigger_e2e.py`: the "agent not listening" marker on
        the Tasks card.
