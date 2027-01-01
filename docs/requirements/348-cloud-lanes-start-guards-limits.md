# 348 - Cloud Lanes: Start, Guards and Limits

## User Story

As the operator, I want long swarm lanes of public repositories to run as
Claude Code cloud sessions that start safely, stay within my plan and CI
limits and come back through my review rules, so that my workstation's RAM
and CPU serve only the work that must stay local.

## Decisions (operator-confirmed 2026-12-13; do not re-litigate)

1. **Scope** (pick 68e1d226): swarm lanes of public repositories in the
   classes spec-fix, review-lens, verify and judgement run in the cloud by
   default; lookup and mechanical-edit stay local, since a VM start, clone and
   context load cost more than such a task. A private repository stays local
   until the operator opts it in; a file under the secret rules (341 decision
   3) forces local; the main session always stays local. Rejected: every
   class of public repositories (start overhead for small tasks); private
   repositories by default (private code in VMs); opt-in only (least
   offloading).
2. **Staged start** (pick 66ec4261): stage 1, the chair bundles every cloud
   lane of a swarm round into one operator CLI row (`cloud_round.py`, briefs
   pinned by sha256, guards in the script), so the operator clicks once per
   round. Stage 2, the hub starts lanes itself through the Routines API (a
   routine's token starts only that routine; the answer carries the session
   URL), only while the operator has turned on Auto-start in Controls ›
   Routing. This replaces 341 decision 2: the sandbox hides the Claude login,
   so a sandboxed agent cannot run `claude --cloud`. Rejected: rows forever;
   auto-start at once (research-preview API, no measured round yet); the hub
   runner starting sessions with the operator's login (full account rights in
   the runner).
3. **Guards in both stages**: public repository or opted in; a ruleset on the
   default branch without bypass (340 decision 2 for every repository); the
   Claude GitHub App installed; brief and touched files pass leaks.py and the
   secret rules; branch `feature/<topic>` or another of the six names of
   2026-12-23, `cloud/<topic>` before, one branch per lane, since the CI
   concurrency per ref cancels a run on a shared branch; the limits of
   decision 4 free.
4. **Limits gate** (picks 95c46b9c and f25dd0bb): before every start the hub
   checks the usage gate (no new lane while the plan's 5-hour window is at or
   above 80 % or the weekly pace runs out before its reset; data: the
   `rate_limits` (five_hour, seven_day) the hub captures from Claude Code's
   status line JSON, plan pick dbe62393 D3; without data the gate refuses with
   "no data") and the CI cap (at most 8 jobs per lane, 16 of the 20 shared
   runners in total). A fuse of parallel cloud sessions guards against a
   runaway loop; the operator sets it in Controls › Routing, 0 means no fuse,
   and 0 is the default. A refusal names the limit and the retry time;
   running lanes go on. This replaces the fixed cap of 3 of 340 decision 6.
   Rejected: a fixed cap of 3 or 10 and a fixed 500 (a low cap only
   throttles, a fixed high one only hides the real limits; the usage gate,
   disjoint files and the CI cap set the pace); a preset fuse of 20 or 50
   (the operator sets the fuse, by default none).
5. **Lane loop** (pick fc0a4060): the primary target is every non-e2e test in
   the VM. The lane measures whether a small role's stack or an e2e run fits
   the VM instead of deciding in advance; when e2e fits it runs the
   pre-tests, commits, and runs e2e in the background while it goes on. What
   does not fit goes to the repository's CI wrapper on the lane's own branch.
6. **Core waits for the smoke** (pick d01afb99): no cloud lane on
   Infinito.Nexus core before the card of core requirement 146 decision 1 is
   answered.
7. **Results unchanged** (340 decisions 4, 9, 10): a lane's result is a
   proposal on its own branch; the review stamp, MEDUSA and the leak check
   come before any card; the operator deletes the session once the result
   landed or was dropped.

## Decisions of the agent (not confirmed)

1. **The numbers of the usage gate come from the reading of 484** instead of
   the status line of decision 4: the status line runs only in an open
   terminal session, and 484 reads each account by a timer. It keeps its
   reading in `account-use.json`; `rate-limits.json`, which `limits.py`
   reads, is written by nothing yet (open box of 484).
2. **Without a number for the 5-hour window the gate refuses with "no
   data"**, as today. The answer measured in 484 named no such meter, so its
   box below stays open until one arrives or the operator lets the weekly
   pace decide alone.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛡️ A · Guards and limits"]
        A1["🔍 Visibility, ruleset, App, leaks, secret rules"] --> A2["📊 Usage gate, CI cap, fuse"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🚀 B · Stage 1 start"]
        B1["📦 cloud_round.py: one row per round, pinned briefs"] --> B2["🔗 Session id and URL into the register, cloud plate"]
        B2 --> B3{"🧪 Integration green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback after one real round?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🤖 C · Stage 2 switch"]
        C1["🔑 Routine token held by the hub"] --> C2["🎚️ Auto-start switch, off by default"]
        C2 --> C3{"🧪 E2E green?"}
        C3 -- "🔴 no: fix" --> C1
    end
    C3 -- "🟢 yes" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Scope

- [x] `route.py resolve` prints `where: local` for lookup and
      mechanical-edit and `where: cloud` for spec-fix, review-lens, verify and
      judgement of a public repository.
      Evidence: matrix.json agent places, place.py:70; tests/test_route_cloud.py:121,
      tests/test_route_cloud_gates.py:25.
- [x] A private repository resolves to local until its opt-in is set.
      Evidence: refs.py:109 repo_refusal, visibility.py:55 public (gh api, fails closed);
      tests/test_route_cloud_gates.py:25, 30, 37, 49.

### Stage 1 start

- [x] `cloud_round.py` starts one `claude --cloud` per pinned brief and
      records each lane's session id and URL ~~in the register~~ in the start log of
      the lane (423 decision 3).
      Evidence: tests/test_cloud_round.py,
      test_each_lane_starts_from_a_trusted_clone_of_its_base_and_nothing_stays_behind; the start log
      of the lane holds the address and the list of 423 decision 3 reads it from there;
      tests/test_cloudstat.py.
- [x] `cloud_round.py` exits non-zero before any start when a brief's sha256
      differs from its pin.
      Evidence: tests/test_cloud_round.py,
      test_each_guard_refuses_before_any_lane_starts.

### Guards

- [x] Each guard refuses with its own message: private repository without
      opt-in, missing ruleset, missing App, leak finding, secret-rule file,
      branch without one of these names, a branch two lanes share, a core lane
      before the 146 card.
      Evidence: place.py:70 place, refs.py confirm_refusal (ruleset and app for every repository,
      card146 for infinito-nexus/core only; operator pick d167bc7f); tests/test_route_cloud_gates.py (core and non-core card146 tests),
      tests/test_route_cloud.py:150, 163, 200, tests/test_cloud_round.py:80, 99.

### Limits

- [x] A start is refused with "no data" while the hub holds no captured rate
      limits.
      Evidence: limits.py usage_refusal; tests/test_route_cloud_gates.py.
- [ ] A start is refused while the 5-hour window is at or above the
      threshold, naming the reset time. Open again: the check stands and is
      tested, but nothing writes the captured limits yet.
      Evidence: limits.py:45 usage_refusal reads the hub's rate-limits.json (the
      captured status line rate_limits); tests/test_route_cloud_gates.py:76, 86. The reason line and
      the page name the reset time: tests/test_hub_routing_cloud.py,
      test_a_start_refused_by_a_usage_window_says_on_the_page_when_to_try_again.
      The two files have no writer yet; the writers are open as a separate requirement (operator pick 74f215ab),
      the one of rate-limits.json as 484 (decision 1 of the agent).
- [x] A start is refused when it would exceed the lane's or the total CI
      cap.
      Evidence: limits.py:70 ci_refusal; tests/test_route_cloud_gates.py:90, 97.
- [ ] With a fuse above 0, a start is refused while that many cloud sessions
      run; running lanes are not stopped.
- [ ] With the fuse at 0, the default, no session count refuses a start.

### Stage 2 switch

- [ ] With Auto-start off, the hub refuses every `cloud_start` request.
- [ ] With Auto-start on, `cloud_start` passes the guards, fires the routine
      and records the session URL it returns.

### Return

- ~~A lane branch reaches a card only with its hand-back (349), a review stamp, a clean MEDUSA scan
  and a clean leak check.~~ Superseded by 441 decisions 3 and 6: the merge gate holds a pull request
  until its status names the five skills for its last commit; tests/test_cloud_duty.py.
- [ ] Closing a lane asks the operator to delete its session; the register
      keeps the lane open until the operator confirms.

### Tests

- Unit:
  - [ ] Scope resolution per class and visibility, each guard, each limit
        including the fuse at 0 and above 0, the switch.
- Integration:
  - [x] `cloud_round.py` with a stubbed `claude` starts two lanes and
        refuses a changed brief.
- E2E:
  - [ ] One real round of two docs-only lanes returns two
        branches through the local review stamp.
