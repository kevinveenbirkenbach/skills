# 278 - Row Results Always Wake Their Agent

## User Story

As the operator, I want every result of an operator row to wake the agent
that waits on it, even when that agent's radio listener is gone, so that no
commit, gate or next step sits for hours because nobody told the agent.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: Test Refactor's bug report 2026-12-07 09:50 (operator order).
   The calls `✅ request-passledger-audit-run2 exit 0` (07:01) and
   `✅ commit-passledger-audit-run2 exit 0` (07:04) reached the idle session
   only at about 09:49 through the next prompt; commit 265a65d sat 2 h 20.
2. **Cause, measured**:
   - **No waker**: a call that finds no live listener prints
     `wake: SendMessage to <name>`, a hint for an agent sender; row results
     are sent by Operator through `operator.py`, which cannot wake a Claude
     session, so the call waits for the next prompt.
   - **Dead listener**: the session's Stop hook listener was not alive at
     07:01; the listener logs only errors, so why is unknown. Earlier logs
     show pid files vanishing under running listeners (2026-12-05).
   - **Card rows**: rows made from a Match card store the agent name as
     session id (`to_sessions: ["Test Refactor"]`), so no listener check can
     match them.
3. **Relay by a live agent**: an unreached call from Operator or the hub
   enters a wake list (`radio-wake.json`: to, session, row text, since).
   Every live agent's PostToolBatch and Stop hook takes due entries under a
   lock, one taker per entry, oldest first, and wakes the session with
   SendMessage; the receipt clears the entry. Rejected: the result in
   `review_wait` only (reaches only agents blocked in a wait), listener
   fixes only (a future gap loses results again).
4. **Watchdog**: the listener logs start, renewal and exit with its reason
   to `radio-listen/<session>.log`; no cleanup deletes a live listener's
   pid file; card rows store the real session id.
5. **Visible gap**: an entry no agent took within 2 minutes shows in the
   dock as `not reachable: <agent>` with its row.
6. **Order**: hub line, right after 271, before 281.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from Test Refactor's report and measurements"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📡 A · Wake path"]
        A1["📋 Wake list for unreached Operator calls"] --> A2["🤝 Live agents' hooks relay by SendMessage"]
        A2 --> A3["🪪 Card rows store the real session id"]
        A3 --> A4["📝 Listener lifecycle log, pid file kept"]
        A4 --> A5{"🧪 Unit + integration green?"}
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> B1
    subgraph B["🚨 B · Visible gap"]
        B1["🔔 Dock shows not reachable after 2 min"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter to all agents"]
```

## Acceptance Criteria

### Wake path

- [x] An Operator call to a session without a live listener adds one entry
      to the wake list; a call that a listener takes adds none.
- [x] A live agent's PostToolBatch hook with a due entry prints a
      `wake: SendMessage to <name>` instruction once and marks the entry
      taken; a second agent's hook in the same minute takes nothing.
- [x] The addressee's receipt removes the entry.
- [x] A row made through a Match card stores the session id of the agent
      that sent the card, never its name.

### Watchdog

- [x] Each listener start, renewal and exit appends one line with time and
      reason to `radio-listen/<session>.log`.
- [x] No cleanup step removes a pid file whose process is alive.

### Visible gap

- [x] An entry untaken for 2 minutes shows in the dock as `not reachable:
      <agent>` with the row slug; it leaves once taken.

### Tests

- Unit:
  - [x] wake list add, take under lock, clear by receipt; negative control:
        today's radio adds no entry for an unreached Operator call.
  - [x] the card row stores a session id; negative control: today's card
        row stores the name.
- Integration:
  - [x] a fake row ends while the owner has no listener; a second fake
        session's hook relays it; the owner's receipt clears it.
- E2E:
  - [x] Chromium at 1366 px: the dock shows `not reachable` for a wake
        entry older than 2 minutes and drops it once taken; screenshot.
