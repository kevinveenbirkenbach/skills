# 328 - Agents Outside the Editor's Cgroup

## User Story

As the operator, I want every Claude session to run in its own systemd user
scope with its own memory limit instead of inside the Code OSS process, so
that when memory runs out systemd-oomd ends one agent, never the editor with
every other agent in it.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Own scope per session.** A launcher in the skills repository starts
   `claude` through `systemd-run --user --scope --slice=agents.slice
   --unit=claude-<name>-<id>`, so each session is its own cgroup.
   Evidence: on 2026-12-09 oomd killed `app-code-oss` with all sessions and
   their subagents at once. Rejected: one shared scope for all agents (oomd
   would still kill them all together).
2. **Limits per session (operator pick 2026-12-09).** `MemoryHigh` 6 GB,
   `MemoryMax` 8 GB per session scope. oomd watches
   `agents.slice` (`ManagedOOMMemoryPressure=kill`), and the editor's scope
   gets `ManagedOOMPreference=avoid`.
3. **Editor stays the front end.** The session runs as the CLI in the
   editor's integrated terminal (through the launcher as the terminal
   profile) and connects back with `/ide`, so diffs and selections still
   show in the editor. Rejected: running agents only in a separate terminal
   window (loses the editor integration).
4. **Install.** `make install` of the skills repository installs the
   launcher, the slice unit and the oomd drop-ins; the editor's terminal
   profile is a printed one-time step (an operator settings change).
5. **Resume across restarts.** A killed session scope is resumed with
   `claude --resume <id>` through the launcher; `kvb-org-resume` names the
   command per session.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧱 A · Scopes"]
        A1["🚀 Launcher with systemd-run scope"] --> A2["📦 agents.slice + oomd drop-ins"]
        A2 --> A3{"🧪 Unit green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🖥️ B · Live check"]
        B1["🖥️ Operator starts a session through the launcher"] --> B2["🔎 systemd-cgls shows its own scope"]
        B2 --> BF{"💬 Operator feedback?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Scopes

- [x] A session started through the launcher runs in
      `agents.slice/claude-<name>-<id>.scope`, not under `app-code-oss-*`
      (`scripts/claude-scope.sh`, installed as `~/.local/bin/claude-scope`
      by `scripts/agent-scopes.sh install` from `make install`; the live
      `systemd-cgls` look stays the operator's check).
- [x] The scope carries the picked `MemoryHigh` and `MemoryMax`.
- [ ] With a memory hog inside one session scope, oomd or the kernel ends
      that scope only; the editor and a second session keep running.

### Use

- [ ] A launched session connects to the editor with `/ide` and shows its
      diffs there.
- [x] `kvb-org-resume` prints the launcher's resume command for a session
      whose scope was killed (`claude-scope resume-command <agent> <id>`).

### Tests

- Unit: the launcher's command line and unit names from a fake
  `systemd-run`; the drop-ins rendered into a temporary HOME.
- Integration: `make install` into a temporary HOME writes the launcher,
  slice and drop-ins.
- E2E: n/a: needs a live editor; covered by the operator's live check
  (memory hog in one scope).
