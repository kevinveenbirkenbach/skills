# 281 - Hooks Always Present

## User Story

As the operator, I want every agent session to run with the hub, radio and
organize hooks loaded and their listeners alive, and to see the session by
name the moment one is missing, so that asks, row results and peer calls
never vanish silently.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: call b5a9fbd3 2026-12-07 10:45, "No ask reached the hub for
   66 min ... the hooks may be gone". Measured:
   - Both user settings files hold every hook, unchanged since 12-06 01:27.
   - `permission_hook.py` ran on every tool call (`closers/` 10:45,
     `hook.json` 10:42).
   - All 12 live sessions run in auto mode, which raises a permission
     dialog only for `ask` rules. The last ask came at 09:38:39, so the
     banner's ask silence was no evidence.
   - A security call at 10:51 found no live radio listener in any of 14
     sessions; every call fell back to `wake: SendMessage`.
2. **Managed hooks**: the hooks the organisation depends on move into
   `/etc/claude-code/managed-settings.json` (root-owned, read-only) and out
   of the user files, so they cannot run twice. That set is:
   - `permission_hook.py`: PermissionRequest, PostToolUse, Stop, SessionEnd,
     UserPromptSubmit;
   - `radio.py`: PreToolUse, PostToolBatch, Stop, UserPromptSubmit;
   - `hooks.py` and `council.py` of kvb-org-organize;
   - `operator.py` Stop.

   The file also carries Quality's sandbox stages (stage 1 at 09:16, stage
   1b at 10:14, sources in `agents-shared/sandbox-stage1/`). The render
   keeps every key of the installed file but its hooks, which it adds anew. A
   new stage of Quality counts only with the sha256 its card shows.
   Agents and project files cannot remove them. Optional hooks (coach,
   dream, perform log, graph) stay in the user files. The skills `make
   install` renders the file, and one CLI-only sudo row installs it,
   sha-pinned. Rejected:
   - a signed manifest with auto-restore, since agents can still edit in
     between;
   - `chattr +i` on the user files, since it blocks Claude Code's own
     writes and misses sessions started without hooks.
3. **Per-session hook beat**: the hub keeps the time of the last
   `/api/asks/ran` report per session. A session that is running and busy,
   with no report for 10 minutes, shows as `hooks not loaded in <agent>`
   with a restart card. The global ask-silence banner goes.
4. **Listener heartbeat**: the radio listener writes a beat every 60 s.
   The dock marks an agent whose listener beat is older than 3 minutes as
   `radio deaf: <agent>`. Req 278 keeps its wake list and lifecycle log;
   this requirement adds only the beat and the mark.
5. **Agents never edit hook settings**: a change to any settings or hook
   file goes through a Skills row (security call 2026-12-07 10:51).
6. **Order**: hub line, right after 278, before 279.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from call b5a9fbd3 and the security audit"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔒 A · Managed hooks"]
        A1["🧩 make install renders managed-settings.json"] --> A2["🧹 must-have hooks leave the user files"]
        A2 --> A3["🔑 sudo row installs it, sha-pinned"]
        A3 --> A4{"🧪 Unit green, /hooks shows each once?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["💓 B · Beats"]
        B1["⏱️ hub hook beat per session"] --> B2["📻 radio listener beat"]
        B2 --> B3["🚨 dock: hooks not loaded / radio deaf + restart card"]
        B3 --> B4{"🧪 Unit + E2E green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, restart all sessions, newsletter"]
```

## Acceptance Criteria

### Managed hooks

- [x] `make install` writes a rendered `managed-settings.json` whose hooks
      are exactly the must-have set of decision 2.
- [ ] After the install row, no user settings file holds a must-have hook;
      a fresh session's `/hooks` lists each must-have hook once.
- [ ] An agent's write to `/etc/claude-code/managed-settings.json` fails.

### Hook beat

- [x] A busy running session without a hook report for 10 minutes shows
      `hooks not loaded in <agent>` and a restart card; a report clears it.
- [x] Sessions in auto mode that raise no ask for hours show no banner
      while their hooks report.

### Listener beat

- [x] A live listener's beat file is never older than 90 s.
- [x] Killing a listener shows `radio deaf: <agent>` in the dock within
      3 minutes; a new listener clears it.
- [x] A session an editor restart resumes has a fresh beat before its first
      turn: `listen` also runs as the SessionStart hook of a resume. On
      2026-12-22 the restart at 14:45 left 12 idle sessions without one until
      their next turn ended.
      Proof: `test_radio_wake.py`, `test_a_resumed_session_has_a_fresh_beat_before_its_first_turn`;
      `test_managed_hooks.py`, `test_the_listener_starts_on_a_resume_exactly_as_after_a_turn`.

### Tests

- Unit:
  - [x] the rendered file holds the must-have set and the user files are
        left without it; negative control: today's user files hold it.
  - [x] per-session beat: busy without a report flags only that session;
        negative control: today's `hooks_down()` flags all on ask silence.
  - [x] listener beat age rule.
- Integration:
  - [x] a fake listener stops beating, and the hub view marks its agent
        deaf.
- E2E:
  - [x] Chromium at 1366 px: the dock shows `hooks not loaded in <agent>`
        and `radio deaf: <agent>` from fixtures and clears them; screenshot.
