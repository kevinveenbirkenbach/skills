# 112 - Live Job Output in the Task Popup

## User Story

As the operator, I want the task popup to stream the output of the task's
running jobs into a small terminal, so that I see what a job does without
asking its agent for the log.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **Per-job log**: `queue.py hold` also writes each job's combined output
   to a per-job log in the council directory (mode 0600, capped at 20 MB
   keeping the tail), removed by the queue cleanup together with the dead
   job.
2. **Terminal in the popup**: the task popup lists the task's running and
   recently finished queue jobs; picking one shows a small read-only
   terminal that streams the log, with ANSI colours, auto-scroll, pause
   and jump to the end; a finished job shows its last 500 lines and its
   result. Rejected: only the log path to copy; the agents' own shells.
3. **Blurred until the passkey**: the lines go out unmasked, but the
   terminal starts blurred; a passkey approval unblurs it for that popup
   until it closes. Without the approval the hub sends no log bytes at
   all. Rejected: masking with a secret filter.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📜 A · Job log"]
        A1["🧾 Per-job log in queue.py hold"] --> A2{"🧪 Unit tests green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🖥️ B · Terminal"]
        B1["🔐 Passkey-gated stream endpoint"] --> B2["🖥️ Blurred terminal in the task popup"]
        B2 --> B3{"🧪 Integration and E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Log

- [ ] A held job's output lands in its per-job log, mode 0600, while the
      agent still sees it as before.
- [ ] Past 20 MB the log keeps the tail.
- [ ] The queue cleanup removes the log of a dead job.

### Terminal

- [ ] The popup of a task lists its running and recent finished jobs.
- [ ] The terminal stays blurred and the hub sends no log bytes until a
      passkey approval; a canceled passkey sends nothing.
- [ ] After the approval, new lines of a running job appear within 2 s;
      pause stops the scrolling, jump to end resumes it.
- [ ] A finished job shows its last 500 lines and its result.

### Tests

- Unit:
  - [ ] Log writing, the tail cap and the cleanup in the queue tests.
- Integration:
  - [ ] The stream endpoint refuses without a passkey proof and streams
        with one.
- E2E:
  - [ ] A spec opens a task popup, sees the blur, approves and reads a
        streamed line.
