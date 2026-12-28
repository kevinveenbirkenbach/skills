# 162 - Hooks Down Banner

## User Story

As the operator, I want a red hub banner when the agents' PermissionRequest
hook is gone, with one button that restores it, so that asks never wait
unseen in the terminals again.

## Decisions (operator-confirmed 2026-12-01; do not re-litigate)

1. **Two signals**: the host settings writer reports `ask_hook` for
   `~/.claude/settings.json` (a `*` matcher running
   `kvb-orchestrator/client/permission_hook.py`, the check of
   `orchestrator.sh`); without it the banner names the missing hook. With
   the hook present, no ask for an hour while agent sessions are busy
   raises the banner as a suspicion. Rejected: reading the settings file
   from the hub container, which has no mount of `~/.claude`.
2. **Restore in the CLI**: the button "Restore agent hooks" adds the
   operator row `restore-agent-hooks` with `--cli` (requirement 160);
   `connect.py hooks` runs `make install` and `make orchestrator-hook` in
   the checkout `make install` recorded in `state/source.json`. Rejected:
   running install from the hub, which `install.sh` refuses inside the
   runner.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🚨 A · Banner"]
        A1["🔎 Writer reports ask_hook"] --> A2["🟥 hooks_down in the state, banner drawn"]
        A2 --> A3["🔌 Restore button adds the CLI row"]
        A3 --> A4{"🧪 Unit green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Signal

- [x] `signing.ask_hook()` is true only for a `*` matcher whose command runs
      the hub client; the writer's view carries it per file.
- [x] `hooks_down()` returns HOOK_MISSING for an own file without the hook,
      ASKS_SILENT after ASK_SILENCE without an ask while sessions are busy,
      and "" otherwise, also before the first ask and for an older writer.

### Banner

- [x] `/api/state` carries `hooks_down`; `#hooks-down` shows its text and
      the button "Restore agent hooks".
- [x] `POST /api/operator/connect {"kind": "hooks"}` adds the row
      `restore-agent-hooks` with `--cli`; `make install` records
      `state/source.json`.

### Tests

- Unit:
  - [x] `test_hub_hooks_down.py`: hook detection and both banner texts.
  - [x] `test_settings_writer_view.py`: the view's `ask_hook` per file.
- Integration:
  - [x] `test_hub_connect.py`: the restore row and the page's banner.
- E2E:
  - n/a: the banner is the existing alarm banner with new text; the state
    and page tests cover its data and markup.
