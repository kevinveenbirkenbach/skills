# 326 - Subagent Guard on the Editor's Memory

## User Story

As the operator running many agent sessions inside Code OSS, I want every
subagent spawn and resume to be checked against the editor's own memory and
a per-session cap, and the resource watch to make the session with the most
live subagents stop its youngest ones before the editor runs out, so that one
session's fan-out never gets the editor, and every agent harness in it,
killed by systemd-oomd.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Signal: the editor's cgroup.** The guard reads `memory.current` and
   `memory.peak` of `app-code-oss-*.scope` under the user slice. MemAvailable
   and memory pressure stay as second signals. Evidence: oomd killed
   app-code-oss at 2026-12-09 09:20:11 UTC; the queue blamed a 95 MB pytest
   because it only saw the host-wide delta. Jobs a session starts through
   `queue.py hold` are children of that session and count in the same
   cgroup: at 10:1x UTC one whole-suite pytest (queue test-8959) held 31 GB
   of the editor's 40 GB. Rejected: MemAvailable alone (blind to which
   cgroup grows).
2. **Resumes count.** The gate covers `Agent` spawns AND a `SendMessage` to a
   finished subagent, which resumes it with its whole context. Evidence:
   21 resumes after the restart drove the editor to 40.7 GB peak in 20
   minutes. Rejected: gating new spawns only.
3. **Live count from a ledger.** The harness has no API for live subagents;
   the hook keeps a per-session ledger in the council directory: a
   PreToolUse entry on spawn or resume, removed on `SubagentStop`. An entry
   older than its time cap without a stop counts as live until the session
   ends.
4. **Cap from requirement 329.** The cap per session is the hub's signed WIP
   setting (329); until 329 exists, 4. A refused spawn says why in one line
   (cap or memory line) and what is live.
5. **Two lines (operator pick 2026-12-09).** Spawn line: no spawn
   or resume while the editor cgroup is above 60 % of its budget. Stop line:
   above 75 % the resource watch sends ONE radio call to the session with the
   most live subagents: "stop your youngest N"; that session stops them with
   its own tool, and they stay resumable. Rejected: the watch kills harness
   processes itself (it cannot see inside the extension host; work is lost).
6. **No editor, no editor signal.** Without an `app-code-oss-*.scope` (agent
   run as CLI, requirement 328), the editor signal is skipped and the
   MemAvailable and pressure rules apply as today.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛡️ A · Spawn gate"]
        A1["📒 Ledger: spawn, resume, stop"] --> A2["📏 Read editor cgroup"]
        A2 --> A3["🚦 Refuse above cap or spawn line"]
        A3 --> A4{"🧪 Unit green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["👀 B · Watch"]
        B1["📈 Stop line in the resource watch"] --> B2["📻 One call to the heaviest session"]
        B2 --> B3{"🧪 Unit green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Gate

- [x] With a fake cgroup above the spawn line, the spawn hook refuses an
      `Agent` call and names the line and the editor's memory
      (`kvb-org-organize/scripts/spawnguard.py` gate(), called by
      `kvb-org-perform/scripts/log.py spawn`; the editor signal is the
      scope's `memory.stat` anon, `memory.current` only where stat lacks it).
- [x] A `SendMessage` to a finished subagent of this session is refused the
      same way; a message to a live subagent or a peer session is not.
- [x] At the cap, the next spawn is refused naming the cap and the live
      subagents; after a `SubagentStop` the next one passes.
- [x] Without any `app-code-oss-*.scope`, only today's MemAvailable and
      pressure rules decide (plus the swap lines of 327 and the WIP limit
      of 329).

### Watch

- [x] Above the stop line, the watch sends exactly one radio call to the
      session with the most live subagents, naming how many to stop; no
      second call while that session's count falls.

### Tests

- Unit: the hook and the watch against a temporary proc and cgroup tree
  and a temporary council directory, each case with a negative control.
- Integration: n/a: the harness cannot be started in a test; the hook's
  command line is exercised with recorded hook payloads.
- E2E: n/a: covered by the operator's live check with a burst of spawns.
