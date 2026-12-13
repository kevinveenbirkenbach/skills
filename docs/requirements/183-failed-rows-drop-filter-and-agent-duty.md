# 183 - Failed Rows: Drop, Filter and Agent Duty

## User Story

As the operator, I want failed operator rows to leave my view with one click
and agents to clear or re-add their own failed rows, so that failures never
pile up in Match, Tasks or `operator.py list`.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Drop in Match**: Reject on a FAILED card drops it at once as
   `Drop (failed)`, without dialog or radio message (as 096 for expired
   cards); the release signs a dismissal with scope `failed`.
2. **Hub dismissal clears the register**: a dismissed failed row that the
   register lists as failed runs `operator.py dismiss <slug>` and dismisses
   its hub job console; the dismissal then records no hiding mark for it.
   A refused job of an open row keeps the mark-based hiding.
3. **Filter**: the Match State filter gains Failed and Waiting (waiting,
   missed and approved-row-waiting stamps).
4. **Clear failed at once**: Tasks → Operator → Failed → select all → Delete
   uses the same dismissal path.
5. **Agent duty**: an agent whose row failed re-adds the corrected command
   under its slug or dismisses it in the same turn it receives the failure
   call; the `kvb-org-operator` skill states it, and the Stop hook reminds
   an agent of its own failed rows.
6. **Migration**: rows that failed before req 172 was installed were
   dismissed once by hand on 2026-12-03 (backup
   `rasci.json.before-failed-dismiss-20261203`).

## Approach

```mermaid
flowchart TD
    subgraph A["🛠️ A · Hub (done 1bc9f5d)"]
        A1["🗑️ Drop (failed) in Match"] --> A2["🧹 dismiss runs operator.py dismiss"]
        A2 --> A3["🔎 Failed + Waiting filter"]
        A3 --> A4{"🧪 Unit tests green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🤖 B · Agent duty (open)"]
        B1["📜 kvb-org-operator SKILL.md rule"] --> B2["⏰ Stop hook lists own failed rows"]
        B2 --> B3{"🧪 Tests green?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Match

- [x] Reject on a card with `blocked_kind: failed` gives verdict `drop` without a sheet (`test_hub_match_silent_drop.py`).
- [x] Its release entry is `{kind: dismiss, target: operator, id, scope: failed}`.
- [x] `showState` maps failed to `failed`, waiting, missed and handed to `waiting` (`test_hub_match_show_filter.py`).

### Hub

- [x] A dismissed register-failed row calls `operator.py dismiss <slug>`, its console is dismissed and no ref is recorded (`test_hub_stale_requests.py`).
- [x] A row `operator.py` refuses stays hidden by its mark.

### Agent duty

- [x] `skills/kvb-org-operator/SKILL.md` names the duty: re-add or dismiss a failed row in the same turn.
- [x] The Stop hook prints the session's own failed rows with both commands; a session without failed rows gets no line.

### Tests

- [x] Unit: drop, filter, dismissal and its negative controls.
- [x] Integration: Stop hook reminder against a register with one failed row of the session and one of another session (`test_operator.py::test_the_stop_hook_names_only_the_session_own_failed_rows`).
- [ ] E2E: a FAILED card in Match is dropped with Reject and is gone after the release and a reload.
