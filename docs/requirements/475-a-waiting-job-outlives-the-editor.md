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
   limits, as it would have to be told these limits by somebody. Limits on files and network
   hold for guarded agents only: a free agent ([283](283-guarded-and-free-agents.md)) has
   none, and its job keeps what it had (issue 94).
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

The tests stand in `tests/kvb_org_queue/test_outlives.py` unless a line names another file.

- [x] A running job ends with its own exit code after the process of its session was killed (`test_a_running_and_a_waiting_job_go_on_as_the_same_process_and_their_session_hears_of_both_once`).
- [x] A waiting job starts on its turn after its session was killed (the same test).
- [x] Before and after the move the job has the same process number, the same mounts, the same network and the same variables (the same test).
- [x] After the move a write outside the folders of its guarded agent fails, and a request to a host outside its list gets no answer (`test_a_job_keeps_the_limits_of_its_session_and_has_no_network_once_the_filter_ended_with_it`).
- [x] When the filter of the network ended with the session, the job has no network at all (the same test).
- [x] A session that starts again is told once which of its jobs ended, with exit code and log (the first test, and `test_another_session_hears_nothing_of_these_jobs`).
- [x] A session that is resumed while its jobs go on hears at once which ones, and gets one call at the end of each (`test_it_hears_which_jobs_still_go_on_and_of_the_end_of_each`).
- [x] `queue.py ended` answers for the session that calls it, and leaves the result of a session it is only given (`test_no_session_reads_or_takes_the_result_of_another_one`).
- [x] A waiting job that an older version hands over keeps its number, its place and its marks (`test_a_job_that_a_version_without_a_keeper_hands_over_keeps_its_place_and_its_marks`).
- [x] A job with Docker stays a child of the session, and its line in the queue says so (`test_a_job_with_docker_ends_with_its_session_and_the_list_says_so_before`, on the page `tests/e2e/test_queue_fate_e2e.py`).
- [x] A changed entry changes nothing about a job that waits already: not its command, not its limits, not its log (`test_a_changed_entry_changes_neither_the_command_nor_the_limit_nor_the_log_nor_who_hears_of_it`).
- [x] A log path that is a link to a file outside the limits of the job is not written (`test_a_log_folder_that_is_a_link_to_the_outside_is_not_written`).
- [x] `queue.py cancel` with a reason removes a waiting job whose session is gone, and none of its processes is left (`test_the_list_says_that_the_session_is_gone_and_the_operator_ends_both_jobs`).
- [x] A running job whose session is gone ends at its limit of memory (`test_a_running_job_ends_at_its_limit_of_memory`).
- [x] After a restart of the machine no job runs twice: one that was running or waiting counts as ended without a result (`test_nothing_runs_twice_and_both_jobs_count_as_ended_without_a_result`).
- [x] The page on the queue says for Claude Code, Codex and Gemini CLI whether a job outlives the session (`skills/kvb-org-queue/outlive.md`).

### Tests

- Unit:
  - [x] which jobs may move, the state after a restart, the one message to a new session (`tests/test_queue_bond.py`).
- Integration:
  - [x] a real session process that is killed with one running and one waiting job; mounts, network and variables read before and after (`tests/kvb_org_queue/test_outlives.py`).
  - [x] an entry changed between hand-in and start, one in the name of another agent, a log path that is a link (`tests/kvb_org_queue/test_outlives.py`).
- E2E: n/a: the page of the queue shows the same entries as today.

## Built otherwise (proposal of the agent, not confirmed)

- **No group of its own**: the job stays in the control group of its session, because a move
  into the group of a service would lift the limit of memory `claude-scope` sets for that
  session, and decision 2 forbids more than it had. That group lives as long as a job lives in
  it. A session inside the editor's own group loses its jobs only when systemd ends that group
  as a whole.
- **The sandbox option of decision 3 is not in this repository**: the runtime of the agent
  starts its sandbox. A job in a sandbox that ends with its parent therefore ends with it, and
  its line says so, instead of a hope the queue cannot keep.
- **Cancel reaches a running job once its session is gone**, as nobody else can end it. While
  the session lives, decision 6 holds as written.

## Open

- The line that owns security reads the change, with one reader who only tries to get out of the sandbox, before the operator gets it.
