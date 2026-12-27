# 475 - A Waiting Job Outlives the Editor

## User Story

As the operator, I want the jobs in the queue of the laptop to go on when the editor closes
or crashes, so that hours of tests and reviews are not lost.

Evidence: a job is a child of the session that asked for it. In December the editor crashed
twice, and every running and waiting job ended with it.

## Decisions (operator-confirmed 2026-12-25, decision 5a6afc1065288890, asked and checked by the coordinator)

1. **Both go on**: running and waiting jobs continue, and the agent fetches the result later.
   Rejected: only running ones end their work and waiting ones are dropped; everything ends
   as today.

## Decisions of the agent (operator-confirmed 2026-12-26, answer `a82d638a9dda6a29`; do not re-litigate)

1. **The job moves, nobody builds it again**: it starts inside the sandbox of its session at
   the moment it is handed in, and waits there for its turn. When the session ends, only its
   place among the processes changes: it goes into a group of the service. Files, network and
   variables stay what they are, as it is the same process. Nothing is read back, so nothing
   can be forged. Rejected: a service that starts the job from its entry with the same
   limits, as it would have to be told these limits by somebody.
2. **Less is fine, more is not**: a program of the session that the job needs, such as the
   filter of the network, may end with the session. The job then fails; it never gets more
   than it had.
3. **One option changes**: where the sandbox ends its processes together with the session, the
   hand-in starts the job without that one option and with nothing else changed.
4. **An exception to the decision above: jobs with Docker**. They stay children of the
   session and end with it, and their line in the queue says so, because such a job reaches
   the whole machine. The operator can refuse this exception. The service itself has no access to Docker, no network and none of the
   operator's keys.
5. **The result waits**: the job writes its log and its exit code inside its own limits. A
   session that starts again is told once which of its jobs ended. The service opens no path
   an agent chose.
6. **What ends a job stays the same**: a waiting one is cancelled with a reason, a running one
   is not cut short (240, decision 5), and the limit of memory ends one as before. All of it
   holds for a job without a session too.

## Approach

```mermaid
flowchart TD
    J1["📝 Agent hands in a job"] --> J2{"🐳 Does it need Docker?"}
    J2 -- "🟢 yes" --> J3["👶 Child of the session, as today, and it says so"]
    J2 -- "🔴 no" --> J4["🅿️ It starts in the sandbox of the session and waits there"]
    J4 --> J5{"💥 Does the session end?"}
    J5 -- "🔴 no" --> J7["▶️ It runs on its turn"]
    J5 -- "🟢 yes" --> J6["📦 The same process moves into the group of the service"]
    J6 --> J7
    J7 --> J8["📄 Log and exit code wait for the agent, also after a restart"]
```

## Acceptance Criteria

- [ ] A running job ends with its own exit code after the process of its session was killed.
- [ ] A waiting job starts on its turn after its session was killed.
- [ ] Before and after the move the job has the same process number, the same mounts, the same network and the same variables.
- [ ] After the move a write outside the folders of its agent fails, and a request to a host outside its list gets no answer.
- [ ] When the filter of the network ended with the session, the job has no network at all.
- [ ] A session that starts again is told once which of its jobs ended, with exit code and log.
- [ ] A job with Docker stays a child of the session, and its line in the queue says so.
- [ ] A changed entry changes nothing about a job that waits already: not its command, not its limits, not its log.
- [ ] A log path that is a link to a file outside the limits of the job is not written.
- [ ] `queue.py cancel` with a reason removes a waiting job whose session is gone, and none of its processes is left.
- [ ] A running job whose session is gone ends at its limit of memory.
- [ ] After a restart of the machine no job runs twice: one that was running or waiting counts as ended without a result.
- [ ] The page on the queue says for Claude Code, Codex and Gemini CLI whether a job outlives the session.

### Tests

- Unit:
  - [ ] which jobs may move, the state after a restart, the one message to a new session.
- Integration:
  - [ ] a real session process that is killed with one running and one waiting job; mounts, network and variables read before and after.
  - [ ] an entry changed between hand-in and start, one in the name of another agent, a log path that is a link.
- E2E: n/a: the page of the queue shows the same entries as today.

## Open

- The line that owns security reads the change, with one reader who only tries to get out of the sandbox, before the operator gets it.
