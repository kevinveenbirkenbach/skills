# 324 - Start an Agent from the Hub

## User Story

As the operator, I want to start an agent on a register task from the hub,
by a task's menu in Row mode or by a new workbench in the Harbour, signed
once with my passkey, so that I can put work in motion without a terminal,
while every agent started this way runs in a container on its task's
worktree, guarded, capped and without credentials of its own.

## Decisions (proposal of 2026-12-09; pending operator confirmation)

1. **Own requirement, inert until then** (operator pick 2026-12-09, card
   95c13c5f553d28f7 "Keep inert, own requirements"): starting an agent from
   the hub gets its own requirement, because it launches a process under
   the operator's account; the workbench entry stays visible and sends
   nothing until this lands. Rejected by the pick: building it inside the
   317 line with account, permissions and limits decided by an agent.
2. **Signed, with a Row-mode twin** (317 decisions 13 and 14,
   operator-confirmed): a new workbench starts an agent with a task through
   a signed request, signed exactly like its Row-mode twin.
3. **Today** (context, no decision): the hub starts no agent session. The
   Harbour offers "New workbench" with `SEAMS.workbench` ("the hub has no
   signed route that starts an agent with a task",
   `orchestrator/templates/harbour/steer/plan.js`), which only toasts "not
   sent" (`harbour/steer/page.js`). Agents are started by the operator in
   a terminal. The only process the hub launches is a signed operator row:
   the host runner verifies it (`refusal()`) and starts it with `spawn()`
   (`orchestrator/client/runner.py`) under the operator's Unix user;
   requirement 282 moves the runner to its own system user `kvb-runner`.
   Requirement 283 names the sandbox modes `guarded` and `free` and
   observes each session's mode through its hook beat (281). Requirement
   315 holds proposals for agent credentials through the operator's SSO
   login. The repository `kevinveenbirkenbach/agentbox` runs coding agents
   in a per-project container with nothing of the host but the project
   directory.
4. **What is signed** (proposal): one item `{kind: "agent-start", task,
   worktree, prompt_sha256, runtime, profile, limits}`, where `profile`
   names the launch profile of decisions 9 to 13 and `limits` the values of
   decision 11. The page shows the whole prompt and every field before the
   passkey (239); the runner verifies the item like an operator row before
   it starts anything. Rejected: signing only the task id (the prompt and
   the limits would not be covered).
5. **The prompt** (proposal): built from the task's title, objective and
   key results, plus an optional one-line operator note; it is shown whole
   and signed by digest. Tasks under `operator/` and `hotfix/` and ended
   tasks cannot be started.
6. **Visible like every agent** (proposal): the started agent claims its
   radio name, beats through its hooks and shows its mode badge like a
   terminal agent, plus a "started from the hub" mark on its face, and the
   task's worker becomes its name. A Stop action ends it without a
   signature, because stopping only takes rights away (as 227's unbind).
7. **Row-mode twin** (proposal): "Start agent" in the task card's menu on
   the board (`page-kanban.js`) and in the task popup; the Harbour
   workbench sends the same request.
8. **Out of scope**: agents on other hosts and Raspberry Pi nodes (315,
   318); hub-started subagents.
9. **agentbox container** (operator pick 2026-12-09, card 87313a4d01cc2fb6
   "agentbox container"): an agent started from the hub runs in a
   container of the agentbox repository with only the task's worktree
   mounted: no host home, no host Docker socket, no sibling repositories.
   Rejected: the operator's own Unix user (it reaches everything the
   account reaches outside its sandbox); the runner's user `kvb-runner` of
   282 (it owns the runner's Docker daemon); a dedicated system user per
   agent (it still sees the host's filesystem beyond the operator's home).
10. **Guarded, worktree only** (operator pick 2026-12-09, card
    b7f776d664cf9e3e "Guarded, worktree only"): `guarded`, writes only to
    the task's worktree and the scratch directory, network only through the
    allowlist proxy, never a bypass permission mode; every ask reaches the
    hub as a card and nothing is allowed by default. Rejected: `guarded`
    with the repository's own agent settings (they allow writes beyond the
    task's worktree); the same mode as the terminal agents (it may be
    `free`, without a sandbox).
11. **One at a time, capped** (operator pick 2026-12-09, card
    0ffe21aa0ba96763 "One at a time, capped"): at most one hub-started
    agent at a time; it is stopped after 2 h wall clock; its own cgroup
    scope with a memory cap; a token budget per start shown before signing;
    every heavy step through `queue.py hold`. Rejected: up to N at once with
    the same caps (more spend per click than one run needs); no caps of its
    own (one click could run unbounded until the account limits hit).
12. **No credentials** (operator pick 2026-12-09, card 96f5560799e3506c
    "No credentials"): no forge token, no SSH key, no Secret Service;
    outside actions only through operator rows and the principal tools of
    227. Rejected: the `gh-agents` login read-only (a token in the agent's
    reach that the task does not need); the credentials of the terminal
    agents (everything those can do, from one click).
13. **Headless run** (operator pick 2026-12-09, card 16fe48d3c39d4bee
    "Headless run"): one non-interactive run whose output streams into a
    hub job log (112); it ends when the task's turn ends or a limit hits.
    Rejected: an interactive session in a detached terminal (needs a
    terminal on the host and the operator attached); both, picked per
    start (two forms to build and to secure).
14. **Launch and identity** (robot pick 2026-12-11, speed run): the item,
    prompt and launch live in `orchestrator/client/agentstart.py`, which the
    hub loads through `clientload` and the runner imports
    (`client/agentrun.py`), so both check the same bytes. The agent's name
    is `Hub <task>` (at most 64 characters, the worker shape of 323); the
    prompt opens with that name and its `caller_bind` step, so the started
    agent binds its session the 325 way: its only MCP server is the stdio
    signing proxy (`--strict-mcp-config`), the operator signs the binding
    with a second passkey on the Agent sessions sheet, and no unsigned path
    exists. The run is `agentbox --workspace <worktree> run timeout
    --kill-after=30 7200 claude -p --restricted --tools
    Bash,Read,Edit,Write,Glob,Grep --permission-mode manual --settings
    <guarded> ...` with the prompt on its input and only PATH and HOME in
    its environment; the runner checks that argv and its settings before it
    starts. Rejected: a binding signed together with the start (the key does
    not exist before the run; first claim wins was rejected by 325 decision
    9); the repository's own settings (`--restricted` ignores them).
15. **The token budget is counted by the runner** (proposal of 2027-01-01;
    pending operator confirmation): `orchestrator/client/agentbounds.py`
    counts the new tokens of the run's own stream-json output, each message
    once and without what the cache gave back. Once the signed number is
    passed the runner ends its call with its next report; the run's log and
    its row in the Stream say why, that the run in the box may go on until
    its 2 h are over, and how to end it there. Only `claude` can be started
    and only its stream is read: another runtime needs a reader of its own
    before it may start. Rejected: counting what the cache gives back (a long
    run reads the same text again with each step, so the budget would end it
    by its number of steps).
16. **Where the mark comes from** (proposal of 2027-01-01; pending operator
    confirmation): an agent wears "started from the hub" while the runner
    runs an `agent-start` job of its name
    (`kvb_orchestrator/agentstarting.py with_origin`), never because it says
    so itself. The name is all that ties the two: another agent that takes it
    during the run wears the mark as well, and it opens no right.
    Its face holds a square at the top and its words say the
    same, so the mark does not hang on a colour. Model and effort of a
    start come from the agent's settings once the table of 336 is in; until
    then the run takes the defaults of its runtime.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📦 A · Launch profile"]
        A1["🧱 agentbox container, worktree only, guarded"] --> A2["⏱️ One at a time, 2 h, memory cap, token budget, no credentials"]
        A2 --> A3{"🧪 Escape tests red where they must be, unit green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on a dry-run start log?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🔏 B · Signed start"]
        B1["🧾 agent-start item, prompt shown whole"] --> B2["🛂 Runner verifies, starts one headless run"]
        B2 --> B3["👤 Agent claims, beats, task worker set, output in the job log"]
        B3 --> B4{"🧪 Integration green, forged item refused?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on one real start?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🖱️ C · Row mode and Harbour"]
        C1["📋 Start agent in the task menu"] --> C2["🔨 Workbench sends the same request"]
        C2 --> C3{"🧪 E2E green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Security review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Signing

- [x] The start dialog shows the task, the worktree, the whole prompt, the
      runtime, the 2 h cap, the memory cap and the token budget before the
      passkey prompt.
- [x] A start item with one changed byte in the prompt, a changed limit or
      another task is refused by the runner and starts no process.
- [x] A task under `operator/` or `hotfix/`, or an ended task, offers no
      Start action and the route refuses it.

### Container

The open boxes of Container, Permissions, Limits and Credentials need a run
inside the image of the agentbox repository; this repository holds the
signed argv, its settings and the runner that checks both, and no image was
built for them yet.

- [ ] `docker inspect` of the started container shows the task's worktree
      as its only bind mount, no Docker socket and no path of the host
      home.
- [ ] Inside the container, the operator's home, a sibling repository and
      `/var/run/docker.sock` are absent.

### Permissions

- [ ] A write outside the task's worktree and the scratch directory fails
      inside the agent, and its hook beat reports the mode `guarded`.
- [ ] A request to a host outside the allowlist fails inside the agent.
- [x] The run's permission mode is never a bypass mode (the start argv and
      the agent's settings are checked by the runner before it starts).
- [ ] A command outside the allow rules shows up as an ask card in the hub
      and waits; nothing runs before the operator answers.

### Limits

- [x] A second start while one hub-started agent runs is refused with the
      reason, in the dialog and by the route.
      Evidence: tests/test_hub_agent_start.py,
      test_a_second_start_while_one_is_queued_or_runs_is_refused_with_the_reason_in_the_dialog_and_by_the_route.
      A run whose call was cut off, by Stop, the budget or the end of the
      runner, may go on in its container: until its signed time is over, a
      second start is refused too, unless the operator ended the container
      and closed the row in the Inbox. The hub takes the operator's word for
      that and does not look into the container. Evidence: TestCutOff of the
      same file.
- [x] The agent is stopped when 2 h of wall clock pass, and the stop shows
      in the Stream.
      Evidence: tests/test_hub_agent_bounds.py,
      test_a_run_the_box_ended_after_two_hours_says_so_in_the_stream; the
      stop itself is `timeout 7200` in the signed argv
      (tests/test_agent_start.py).
- [ ] A run that has used more new tokens than its signed budget is ended,
      and its log and the Stream say why.
      Open: the runner ends its own call, but the run is a child of the
      container and may go on in the box until its 2 h are over; ending it
      there needs a run inside the image. The count and the words are built
      (tests/test_hub_agent_bounds.py,
      test_a_run_past_its_signed_tokens_is_let_go_and_the_stream_says_that_its_box_may_go_on and
      test_a_message_counts_once_and_what_the_cache_gave_back_does_not_count).
- [ ] The container's cgroup holds a memory cap; a fixture that allocates
      past it is stopped without touching other processes.
- [ ] A heavy step the agent runs outside `queue.py hold` is refused by the
      queue's block hook.

### Credentials

- [ ] `gh auth status`, an SSH agent query and a Secret Service lookup
      inside the agent find no credential.

### Lifecycle

- [ ] Within one poll after the start, the agent shows on the agent faces
      with the "started from the hub" mark, its radio name is claimed, and
      the task's worker is that name. The mark and the worker are built
      (tests/test_hub_agent_bounds.py,
      test_the_agent_of_a_signed_start_carries_the_mark_and_no_other_agent_does;
      tests/e2e/test_agent_origin_e2e.py, by mouse and by key at 390 and
      1920 px); the claim is open: a run in the box makes it, and no run in
      the box was made here.
- [x] The run's output streams into a hub job log while it runs, and the
      job ends when the task's turn ends.
      Evidence: tests/test_hub_agent_start.py,
      test_the_output_shows_while_the_agent_runs_and_stop_ends_its_whole_process_tree and
      test_the_runner_starts_one_headless_run_in_the_box_with_the_prompt_on_its_input_and_its_output_in_the_job_log.
      (`tests/test_hub_agent_start.py`
      test_the_output_reaches_the_job_log_while_the_run_goes_on_and_the_job_ends_with_the_run,
      against a stand-in runtime).
- [ ] Stop ends the agent's process tree without a passkey prompt and
      writes an audit row.
      Open: Stop ends the call on this computer, but the run is a child of
      the container and may go on in the box until its 2 h are over; ending
      it there needs a run inside the image. The start dialog and the answer
      to Stop say so, for how long at most, and name the command that ends
      it. The rest is built (tests/test_hub_agent_start.py,
      test_the_output_shows_while_the_agent_runs_and_stop_ends_its_whole_process_tree,
      test_stop_ends_a_queued_start_without_a_passkey_and_writes_one_audit_row and
      test_stop_of_a_running_start_reaches_the_runner_at_its_next_report_and_says_what_goes_on).

### Harbour

- [x] "New workbench" sends the same signed item as the Row-mode "Start
      agent" for the same task (integration test compares both payloads).
- [x] `SEAMS.workbench` and its "not sent" toast are gone.

### Tests

- Unit: the start item and its refusal cases; prompt building from a
  fixture task; the one-at-a-time check; the bypass-mode refusal; each with
  a negative control that fails on HEAD (a forged item starts a process).
- Integration: a fake runtime binary started by the runner from a signed
  item in an agentbox container: mounts, write fence, network allowlist,
  memory cap, wall-clock stop and the absence of credentials checked from
  inside; a tampered item is refused; the output reaches the job log.
- E2E: `tests/e2e/test_harbour_steer_e2e.py` extended (workbench, keyboard
  path) and a Row-mode start from the task menu against the fake runtime,
  one passkey each, screenshots at 1366 and 390; 306 design check green.
