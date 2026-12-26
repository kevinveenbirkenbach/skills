# 283 - Guarded and Free Agents

## User Story

As the operator, I want every skill to work both for agents in a restricted
sandbox and for agents without any restriction, with one command that sets
up and checks each mode and a colour that tells me at a glance which agent
runs how, so that I can mix both kinds of agents safely.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Names**: `guarded` (bubblewrap, denyRead, write allowlist, network
   proxy, no escape hatch) and `free` (no restriction); `mixed` is the third
   state of the whole host when guarded and free agents, or agents with
   only single guards, run at once. Quality adapts its two-profile design
   (decision b6f432bc) to these names. Rejected: sandbox/free, guarded/open,
   fenced/unfenced, host/vm.
2. **Colours**: free red, guarded green, mixed orange, everywhere.
3. **Setup and check**: one central `kvb-mode setup|check guarded|free`,
   triggerable by a make target and from the hub's settings. It runs each
   skill's own configure step, declared next to the skill's SKILL.md; check
   prints OK, WARN or FAIL per step. Guarded steps include the gh-agents
   login and `GH_CONFIG_DIR`, TMPDIR/XDG/nix caches, the quality DB path,
   `ANSIBLE_LOCAL_TEMP`, uv/npm caches, the runner's `DOCKER_HOST` and the
   settings env. Rejected: one monolithic script (couples every skill),
   per-skill rows only (no overview).
4. **Observed, never declared**: each session's hook reads its effective
   sandbox settings plus one probe (a write outside the allowlist) and sends
   the mode with its hook beat (281) to the hub; skills read the same value
   as `KVB_MODE`. Unknown shows orange. Rejected: a declared profile value
   alone (a wrong profile shows green for a free agent), declared plus
   observed (two sources).
5. **One helper decides**: skills call one run-or-row helper for every step
   that needs outside access (push, install, Docker, gh with write). Through
   the queue runner it runs the step directly for a free agent and adds an
   operator row for a guarded one. Skills never branch on the mode.
   Rejected: each skill branches, always operator rows.
6. **Worst case shows**: the status-bar symbol is red as soon as one agent is
   free, orange when one agent is only partly guarded or unknown, green only
   when every agent is fully guarded. Each agent carries its own badge
   (symbol plus colour) wherever agents are listed.
7. **Order**: queue line, right after 282 (the rootless runner the helper
   hands Docker steps to).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the brainstorm picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔎 A · Observe"]
        A1["🔎 Hook reads effective sandbox + probe"] --> A2["📡 Mode in the hook beat, KVB_MODE"]
        A2 --> A3{"🧪 Unit + integration green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["⚙️ B · Setup and check"]
        B1["🧩 Per-skill configure steps"] --> B2["⚙️ kvb-mode setup|check, make + hub settings"]
        B2 --> B3["🚦 run-or-row helper via the queue runner"]
        B3 --> B4{"🧪 Tests green?"}
        B4 -- "🔴 no: fix" --> B1
    end
    B4 -- "🟢 yes" --> C1
    subgraph C["🎨 C · Show"]
        C1["🟢 Agent badges"] --> C2["🟠 Status-bar symbol, worst case"]
        C2 --> C3{"🧪 Unit + E2E green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback (screenshots)?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Observe

- [x] A guarded session reports `guarded` in its hook beat and sees
      `KVB_MODE=guarded`; a session with the sandbox off reports `free`.
- [x] A session whose sandbox is on but whose probe can write outside the
      allowlist reports `partly guarded`, never `guarded`.
- [x] A session without any report for 10 minutes shows as unknown (orange).

### Setup and check

- [x] `make mode-setup MODE=guarded` and the hub's settings button run the
      same `kvb-mode setup guarded`; `make mode-check` prints one
      OK/WARN/FAIL line per declared step and exits 1 on any FAIL.
- [x] Every skill with a configure step declares it in one file next to its
      SKILL.md; a test fails when a skill writes outside its declared paths
      in guarded mode without a step.
- [x] The run-or-row helper runs a step at once for a free agent and adds a
      `CLI ONLY` operator row with the same command for a guarded one; no
      skill script reads `KVB_MODE` to choose a path itself.

### Show

- [x] Every place that lists agents shows each agent's badge: green
      guarded, orange partly guarded or unknown, red free, with a tooltip
      naming the mode and the probe result.
- [x] The status-bar symbol follows the worst case: red with one free agent,
      orange with one partly guarded or unknown agent, green only when all
      are guarded.

### Tests

- Unit:
  - [x] mode from effective settings and probe for guarded, partly guarded,
        free; negative control: a declared `guarded` with a writable probe
        still yields partly guarded.
  - [x] worst-case colour for all-green, one orange, one red.
- Integration:
  - [x] hook beats of three fake sessions (guarded, free, unknown) drive the
        hub state to red, and the helper turns a guarded step into a row.
- E2E:
  - [x] Chromium at 1366 and 390 px: agent badges and the status symbol in
        green, orange and red; screenshots.
