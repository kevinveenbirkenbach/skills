# 322 - Queue Pause

## User Story

As the operator, I want to pause the queue with one signed click, in Row
mode or by pulling the Harbour lever, so that no new heavy job starts while
the running ones finish, and the queue only moves on once I resume it.

## Decisions (proposal of 2026-12-09; pending operator confirmation)

1. **Pause and resume verbs** (operator pick 2026-12-09, card
   5f7dbedcadd64fea "Build a queue pause"): the queue gets a new verb.
   While paused nothing new is granted, running jobs finish; resume lifts
   it. It is signed like override, jump and barrier, Row mode gets a button
   as its twin, then the Harbour lever sends the same request. Rejected by
   the pick: the lever as the existing barrier (renames the lever, no
   pause); dropping the lever.
2. **Lever inert until this lands** (operator pick 2026-12-09, card
   95c13c5f553d28f7 "Keep inert, own requirements"): the lever stays
   visible and sends nothing until this requirement is built.
3. **Today** (context, no decision): `queue.py` knows no pause; its signed
   verbs are `cmd_override()`, `cmd_jump()` and `cmd_barrier()`
   (`skills/kvb-org-queue/scripts/queue.py`). The only global holds are
   `host_reason()`: memory stage stop and radio silence (`silenced()` reads
   `radio-silence.json`). The hub signs queue changes through
   `signing.QUEUE_VERBS` and `queue_argv()` (`orchestrator/client/signing.py`),
   `Queueing.queue_changes()` and `change_queue()`
   (`orchestrator/kvb_orchestrator/queueing.py`); the runner checks them in
   `queue_refusal()` and runs `queue.py` directly through `queue()` and
   `council_script()` (`orchestrator/client/runner.py`), not through a
   hold. The page signs with `proveQueue()` and `signQueue()`
   (`orchestrator/templates/queue/page.js`). The Harbour offers "Pull the
   lever: pause the queue" with `SEAMS.pause` ("queue.py has no pause or
   resume", `orchestrator/templates/harbour/steer/plan.js`), which only
   toasts "not sent" (`harbour/steer/page.js`); the `lever` sprite binds
   `queue.pause` in `harbour/scene/sprites.json` and is not placed. The
   runner drain flag of 304 is a different thing: it stops the runner from
   starting rows during an install, not the queue from granting holds.
4. **Store** (proposal): one top-level key `pause` in `queue.json`,
   `{"since": <epoch>, "by": <setter()>}`, plus `"until": <epoch>` only for
   a pause with a duration (decision 14), written under `queue.lock` by
   `store()` like the barrier and jump pins, read by every pass. Rejected:
   a separate file like `radio-silence.json` (a second source, written
   without the queue lock); a flag in a process (the queue has no daemon,
   every hold evaluates for itself).
5. **Survives every crash** (proposal): because the pause lives in
   `queue.json`, a crashed hold, a failsafe pass of 286, a hub or runner
   restart and a reboot leave it set; only `resume`, or the first pass
   after its `until`, lifts it. A `pause` value of the wrong shape reads as
   paused (fail closed) and `queue.py list` names it.
6. **Grant gate** (proposal): a `pause_reason()` beside `host_reason()`.
   While paused every waiting entry that no pass switch of decision 13
   lets through waits with `queue paused by <by> since <HH:MM>`; running
   entries and their child processes are untouched, and neither
   `stalled()` escalation nor the head's disk cleanup fires for a paused
   head.
7. **Shown in the queue head** (proposal): `queueHeadStrip()`
   (`orchestrator/templates/queue/card.js`) shows a ⏸ symbol with the time
   since, and the end time when a duration was set; its tooltip names who
   paused and that Resume lifts it; Clock mode and the Home queue strip
   show the same mark; the Harbour lever is drawn pulled while paused.
   `queue.py list` prints `paused since <HH:MM> by <by>` (and `until
   <HH:MM>` when set) as its first line and `list --json` carries `pause`.
8. **Row-mode twin** (proposal): one icon button ⏸ / ▶ in the queue tabs
   row next to the Row menu (`queueMenu()`, `queue/row.js`), no text label,
   the hub tooltip and an `aria-label` (265 decision 2). It signs
   `["pause"]` or `["resume"]` through `signQueue()`; the lever's menu entry
   and its pull send exactly that argv. `signing.queue_argv()` accepts
   exactly `["pause"]`, `["pause", "--for", <hours>]` (decision 14) and
   `["resume"]`, plus the `config set` keys of decisions 12 and 13.
9. **Idempotent** (proposal): `pause` while paused keeps the first `since`
   and exits 0; `resume` while not paused exits 0 with `not paused`.
10. **Agents learn why** (proposal): one radio post to all agents on pause
    and one on resume, so an agent whose hold waits reads the reason
    instead of escalating.
11. **Who may pause, three modes, default operator only** (operator pick
    2026-12-09, card 3919e9841f2d6232, answer translated: "1, 2, 3, but
    configurable in a menu, default 1"): all three modes exist and the operator switches
    between them in a menu; the default is operator only.
    - Mode 1, operator only (default): only the operator's signed hub
      request pauses; `queue.py pause` exits 2 when `CLAUDE_CODE_SESSION_ID`
      is set, the way `setter()` already tells a session from the runner.
    - Mode 2, operator and the chair (Main 2.0): the chair's session may
      pause too, for an emergency; a pause by the chair posts a security
      message to the operator.
    - Mode 3, any agent: every session may pause, like a radio-silence
      mayday.
    - Proposal: the same mode governs `resume`, as the first option of the
      card named pause and resume together; a pause or resume by any
      session other than the operator posts one security message to the
      operator in mode 3 too.
    - Residual in every mode: `queue.json` is writable by every agent on
      this host, and a session's council name is written by the agents, so
      the check guards discipline, not a boundary, as for override today
      (`skills/kvb-org-queue/controls.md`: "agents never run these
      commands").
12. **The mode is an operator-signed setting** (decided consequence of
    "default operator only" in decision 11): an agent must not be able to
    widen who may pause. The mode is the queue config key `pause.who` (1, 2
    or 3, default 1), changed only through the operator's passkey-signed
    `queue.py config set` from the hub, like every key of
    `signing.QUEUE_SETTINGS`; `queue.py config set pause.<any>` exits 2 when
    `CLAUDE_CODE_SESSION_ID` is set. The same residual as decision 11
    applies to the config file.
13. **What passes a pause, one switch per kind, default nothing** (operator
    pick 2026-12-09, card 07eb93a447f3a054, answer "1 2 3 aber
    konfigurierbar im detail. default 1"): which kinds may still start
    while paused is configurable in detail, each with its own switch: the
    operator's Start now (`pause.start_now`), light job kinds
    (`pause.light`) and hub card rows of 279 and 287 (`pause.card_rows`);
    each 1 on, 0 off, default 0, so by default nothing passes. They are
    operator-signed settings exactly as in decision 12. Resume works in
    every setting, because queue changes run `queue.py` directly through
    the runner's `queue()` and never wait in a hold.
14. **No expiry by default, an optional duration behind the menu**
    (operator pick 2026-12-09, card 3250c8525ccfb12d, answer translated: "1
    and 2, but 2 hidden, not the default"): the default pause has no expiry; it lasts
    until resume and the head shows how long. An optional duration exists
    as a secondary choice, "Pause for…" behind the pause control's menu,
    never preselected and never offered on the button itself; it signs
    `["pause", "--for", <hours>]` and the pause lifts itself at the first
    pass after its `until`. Rejected: a fixed ceiling after which every
    pause lifts itself, because an automatic end restarts work the operator
    meant to keep stopped.
15. **The pause control's menu** (proposal for decisions 11, 13 and 14):
    a ▾ beside the ⏸ / ▶ button opens one menu with the three modes of
    decision 11 (mode 1 preselected on a fresh config), the three switches
    of decision 13 (all off on a fresh config) and, below a divider, "Pause
    for…". A changed mode or switch is staged and signed with one passkey
    assertion, like the queue tab's settings.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⏸️ A · Queue verb"]
        A1["🗃️ pause key in queue.json, pause, pause --for, resume"] --> A2["🚦 pause_reason beside host_reason"]
        A2 --> A3["🔐 pause.who and the three pass switches, signed config only"]
        A3 --> A4["📋 list head line and --json"]
        A4 --> A5{"🧪 Unit per mode and switch + crash injection green, negative control red?"}
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> B1
    subgraph B["🔏 B · Signing and Row mode"]
        B1["✍️ queue_argv accepts pause, pause --for, resume, pause.* keys"] --> B2["🔘 Row-mode button, head mark"]
        B2 --> B3["📂 Pause menu: modes, switches, Pause for… hidden below"]
        B3 --> B4{"🧪 Integration + E2E green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on queue tab and menu screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["⚓ C · Harbour lever"]
        C1["🎚️ Lever placed, sends the Row-mode argv"] --> C2["🖼️ Lever drawn pulled while paused"]
        C2 --> C3{"🧪 Harbour steer E2E green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback on Harbour screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Queue

- [x] `queue.py pause` writes `pause` with `since` and `by` and no `until`
      into `queue.json`; `queue.py resume` removes it.
- [x] With a pause set and every pass switch off, a waiting job that would
      start shows the reason `queue paused by Operator since <HH:MM>` in
      `queue.py list` and is not granted after three polls.
- [x] A job running when the pause is set keeps running and leaves the
      queue normally when its command ends.
- [x] After `queue.py resume` the first waiting job is granted at its next
      poll without a requeue.
- [x] `queue.py pause` twice keeps the first `since`; `queue.py resume`
      without a pause exits 0 and prints `not paused`.
- [x] While paused, the head's `stalled()` escalation sends no radio post.
- [x] `queue.py list` prints `paused since <HH:MM> by <by>` as its first
      line; `queue.py list --json` holds `pause` (on every row while paused;
      `learned --json` carries the record as `paused`).

### Who may pause

- [x] A config without `pause.who` reads as 1.
- [x] With `pause.who` 1, `queue.py pause` and `queue.py resume` with
      `CLAUDE_CODE_SESSION_ID` set exit 2 and change nothing; run by the
      runner without it, they pause and resume.
- [x] With `pause.who` 2, the chair's session pauses and the operator gets
      exactly one security post; any other agent session exits 2 and
      changes nothing.
- [x] With `pause.who` 3, any agent session pauses, and the operator gets
      exactly one security post naming it.
- [x] `queue.py config set pause.who 3` with `CLAUDE_CODE_SESSION_ID` set
      exits 2 and leaves `pause.who` unchanged; the same set through a
      signed hub change is applied.

### What passes

- [x] A config without the three switches reads each as 0: a light-kind
      job, a hub card row and an overridden job all wait while paused.
- [x] With only `pause.start_now` 1, an overridden job starts while
      paused; a light-kind job and a hub card row wait.
- [x] With only `pause.light` 1, a light-kind job starts while paused; an
      overridden job and a hub card row wait.
- [x] With only `pause.card_rows` 1, a hub card row starts while paused; an
      overridden job and a light-kind job wait.
- [x] `queue.py config set pause.light 1` with `CLAUDE_CODE_SESSION_ID` set
      exits 2 and changes nothing (same for `pause.start_now` and
      `pause.card_rows`).

### Duration

- [x] `queue.py pause --for 2` stores `until` two hours after `since`; at
      the first pass after `until` the pause is gone and the first waiting
      job is granted.
- [x] `queue.py pause` without `--for` stores no `until` and is still set
      after a pass 48 hours later (fixture clock).

### Crash and restart

- [x] With `decide` patched to raise (286), the pause is still set after
      the failing passes and nothing is granted.
- [x] A `queue.json` whose `pause` is a string reads as paused, and `queue.py
      list` names the malformed key.
- [x] Killing every hold process and starting a new hold leaves the queue
      paused.

### Signing

- [x] `signing.queue_argv()` returns `["pause"]`, `["pause", "--for", "2"]`
      and `["resume"]` unchanged; `["pause", "x"]`, `["pause", "--for",
      "x"]` and `["resume", "--lift"]` raise `Refused`.
- [x] `signing.queue_argv(["config", "set", "pause.who", "2"])` and the same
      for `pause.start_now`, `pause.light` and `pause.card_rows` return the
      argv; `pause.other` raises `Refused`.
- [x] A signed pause reaches the runner, which runs `queue.py pause`
      through `council_script()`; an unsigned or tampered one is refused by
      `queue_refusal()` (the unsigned one already by the hub, 400).

### Hub

- [x] Row mode shows one ⏸ button while running and one ▶ button while
      paused, each icon only with the hub tooltip and an `aria-label`.
- [x] One click asks the passkey once; within one poll the head shows ⏸
      with the time since, and its tooltip names who paused.
- [x] The Clock mode and the Home queue strip show the same ⏸ mark.
- [x] The ▾ menu of the pause control shows the three modes with mode 1
      preselected and the three pass switches off on a fresh config.
- [x] Changing a mode or a switch in the menu asks the passkey once, and
      after the runner applied it the menu shows the new value on reload
      (`tests/e2e/test_queue_pause_e2e.py`
      test_a_mode_and_a_switch_changed_in_the_menu_show_on_reload_once_the_runner_applied_them).
- [x] "Pause for…" appears only inside the ▾ menu, below a divider, with no
      duration preselected; the ⏸ button itself always pauses without an
      end, and a duration pause shows its end time in the head.

### Harbour

- [x] The lever sprite is placed; its menu entry and its pull send the
      same `{kind: "queue", argv: ["pause"]}` item as the Row-mode button
      (integration test compares both payloads).
- [x] While paused the lever is drawn pulled; its menu entry reads
      "Release the lever: resume the queue" and sends `["resume"]`.
- [x] `SEAMS.pause` and its "not sent" toast are gone.

### Tests

- Unit: `tests/test_queue_controls.py` pause, resume, idempotence, the
  grant gate with and without a running job, each mode of `pause.who`,
  each pass switch alone, the duration, the refused session `config set`,
  the list head line; `tests/test_queue_failsafe.py` the pause through an
  injected evaluation error; `signing.queue_argv()` accepted and refused
  shapes; each with a negative control that fails on HEAD (a waiting job
  is granted while `pause` is set).
- Integration: two real `queue.py hold` processes on a temp council dir: a
  pause keeps the second waiting while the first runs to its end; resume
  grants it; a pause with `--for` lifts itself. The signed pause and a
  signed `pause.who` change through the hub handler and the runner's argv
  (`tests/test_hub_runner_restart.py` style fake runner).
- E2E: `tests/e2e/test_queue_tab_e2e.py` extended: the ⏸ button signs once,
  the head shows the mark, ▶ resumes, the ▾ menu shows the defaults, a
  switch change signs once, "Pause for…" sits only in the menu;
  screenshots at 1920, 1366 and 390; `tests/e2e/test_harbour_steer_e2e.py`
  extended: the lever pull and its keyboard path send the same request;
  306 design check green.
