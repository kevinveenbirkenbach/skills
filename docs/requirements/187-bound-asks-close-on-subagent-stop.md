# 187 - Bound Asks Close on SubagentStop

## User Story

As the operator, I want an IN CLAUDE card to leave the hub once the subagent
whose call it asked for has stopped, so that a call denied or answered in
Claude never stays open in Match.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Closing event**: `SubagentStop` joins `asking.CLOSING`; it closes only
   the bound asks and questions of its session whose `agent_id` it names,
   guarded by the closer token like every other close.
2. **agent_id recorded**: the permission hook sends the hook's `agent_id`
   with each ask and question; the hub stores it bounded.
3. **Held**: the fix is built and tested, but MEDUSA flags EXA009 and
   WEB-SSRF in `permission_hook.ask_question` again, since the edit changed
   the context hash of the findings the operator accepted on 2026-11-28.
   It lands only after the operator accepts them again (operator pick
   2026-12-03: "Hold SubagentStop").

## Approach

```mermaid
flowchart TD
    subgraph A["🛠️ A · Fix (built, uncommitted)"]
        A1["🧩 SubagentStop in CLOSING, agent_id stored"] --> A2{"🧪 26 + 21 tests green, negative control red?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> S1{"🛡️ Operator re-accepts EXA009 + WEB-SSRF?"}
    S1 -- "⏳ not yet" --> S1
    S1 -- "✅ yes" --> D1["🏁 Install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Hub

- [x] A SubagentStop report with `agent_id` X closes the bound asks of X in its session and no other (`test_hub_dialog_bound_cards.py`).
- [x] A SubagentStop report without closer token or without `agent_id` is refused.

### Security

- [ ] The operator re-accepts the two findings, or the edit is reshaped so their context hash stays unchanged.

### Tests

- [x] Unit: the new bound-card test fails without the fix.
- [x] Integration: `tests/test_hook_exec_hardening.py` covers the SubagentStop hook shape.
- [x] E2E: a subagent's denied call leaves no IN CLAUDE card after the subagent ends.
