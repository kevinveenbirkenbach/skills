# 532 - A Cloud Agent Reuses What Is There

## User Story

Every cloud agent sets up its machine alone, loads the same images and reads the same rules
again. That costs minutes and tokens each time, for nothing new.

As the operator, I want a cloud agent to start on a machine that is ready and to go on from
work that exists, so that tokens and time go into the task.

## Decisions (operator-confirmed 2026-12-30, chat of EOC about 19:43 UTC; do not re-litigate)

1. **What can be reused is reused** when it saves tokens and time, for example the set-up of
   the system.
2. **Skills keeps this in mind always**, not only for this task.

## Orders of EOC with it

1. The set-up of requirement 471 comes into service early, with today's versions and with
   what agents of `infinito-nexus/core` load each time, together in less than four minutes.
2. The start program checks for reuse before each start.
3. Every task text carries the block "Reuse before you build".
4. The set-up holds no secret and no private address, always ends with 0, and
   `~/.cloud-ready.json` says what is there.
5. A result is never reused for code that changed since, and no check is left out to save
   time.
6. Ansible collections come from Git, never from Galaxy or a mirror of it.

## Facts read at the source

From <https://code.claude.com/docs/en/cloud-environments.md>, read 2026-12-30:

- A setup script that ends within roughly five minutes is kept as a copy of the file system.
  Later sessions start from it and skip the script. Packages, files and Docker images stay,
  running programs do not.
- The copy expires after roughly two days, or when the script or the allowed hosts change.
- A machine has 30 GB of disk and 16 GB of memory.

## Norms

The Development Containers specification, <https://containers.dev/implementors/spec/>, read
2026-12-30. `cloud/tools.json` does not follow it:

- It describes a container a tool builds or starts. A cloud session of Claude runs on a given
  machine and takes one shell text.
- What it installs is a Feature: a folder with `devcontainer-feature.json` and `install.sh`
  behind a tag of a registry or an archive. A list of programs with the version each one has to
  answer with has no place there, and every tool of ours would need a Feature of its own.
- One thing is alike and taken over: it parts `onCreateCommand`, which a prebuilt container
  has behind it and which sees no secret of the user, from what runs later. So the set-up holds
  no secret, and `cloud-ready load` brings what is missing later.

## Decisions of the agent (not confirmed)

1. **One set-up for all repositories.** The environment belongs to an account, so a second
   text would double the steps of the operator. Core's share comes last and is left out
   first when time runs short.
2. **What core needs is read from core's own files** at a named commit. No version is written
   down a second time in the skills.
3. **Images by measured use**: the task counts what the tests of core load, and takes the
   ones that save the most seconds for each second of set-up.
4. **The check before a start is a program** that reads the list of agents, the waiting
   packages and the task text. It says "go", or "reuse <agent or package>" with the reason.
   It starts nothing itself.
5. **An old set-up is said, not hidden**: the marker holds the commit and the day, and an
   agent on a set-up older than the newest text writes that into its hand-over.
6. **A session that finished counts as living**, for it can take the next task. One that is
   silent, stopped, failed or at the limit of its account does not.
7. **The check stands alone**: it reads the text, the list of agents and the packages it is
   given. Whoever starts an agent calls it, and `rounds.md` holds the form of each input.

## Approach

```mermaid
flowchart TD
    subgraph A["🧰 A · Machine"]
        A1["📦 Tools, skills, checks"] --> A2["🏗️ Share of core"]
        A2 --> A3{"⏱️ Under four minutes?"}
        A3 -- "🔴 no: drop what saves least" --> A2
    end
    A3 -- "🟢 yes" --> B1["👆 Operator pastes the text once per account"]
    B1 --> C1
    subgraph C["🚦 C · Before each start"]
        C1{"🧠 Agent that knows this work?"} -- "yes" --> C4["↪️ Task goes there"]
        C1 -- "no" --> C2{"📦 Package of the same work?"}
        C2 -- "yes" --> C5["🧩 Package goes along as base"]
        C2 -- "no" --> C3["🚀 New agent on the ready machine"]
    end
    C4 --> D1
    C5 --> C3
    C3 --> D1
    subgraph D["📏 D · Measured"]
        D1["🧾 Minutes of set-up in the hand-over"] --> DF{"💬 Operator feedback?"}
        DF -- "✏️ changes" --> A2
    end
    DF -- "👍 fits" --> E1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Machine

- [x] The boxes of 471 hold on today's master with the versions of today (471 names the test
      or the measurement of each).
- [x] The whole set-up with the share of core ends in less than four minutes on an empty
      machine, and in less than 20 seconds on a ready one; both times are in the hand-over.
      Measured three times each, all of them whole: 145, 147 and 166 seconds, and 13.
      What hangs is ended (`test_the_parts_of_core_wait_and_get_what_the_others_leave`), and a
      part that was cut off does not count
      (`test_a_part_that_was_cut_off_halfway_does_not_count_and_comes_anew`).
- [x] After it a check-out of core at the named commit runs its unit tests without loading a
      package, a collection or a listed image. Measured by hand with `make test-unit-python`:
      22614 passed, and no host was asked that hands out a package, a collection or the layers of
      an image; the eight that failed miss `rsync` on `PATH` or need a check-out outside `/tmp`.
- [x] At least 12 GB of the disk stay free (`test_what_would_fill_the_disk_is_left_out_and_said`,
      `test_the_size_of_a_part_counts_before_it_comes`); measured: 44 GB.
- [x] No request goes to Galaxy or a mirror of it, seen in the list of hosts that were asked
      (`test_what_core_names_comes_and_nothing_else_from_core`; a whole set-up behind a proxy
      that writes down each host asked exactly the eleven `cloud/README.md` names).
- [x] With each source closed in turn the set-up ends with 0 and the marker names what is
      missing (`TestClosed`, `test_no_network`).
- [x] The printed text and the marker hold no secret, no mail address and no private host
      (`test_whatever_can_move_or_says_too_much_is_refused`,
      `test_the_text_makes_a_machine_ready_and_a_second_run_loads_nothing_again`).

### Before a start

- [x] The check names the living agent on the same account whose last task touched the same
      repository and at least one of the same folders
      (`test_a_living_agent_that_knows_the_folder`,
      `test_the_package_of_an_agent_names_its_files`).
- [x] It names a package with the same topic or the same requirement number
      (`test_a_package_on_the_same_topic_or_requirement`,
      `test_the_newest_package_of_a_topic_counts`).
- [x] It refuses a task text without the reuse block, and names the missing line
      (`test_a_text_without_a_line_of_the_block_is_refused_and_the_line_named`).
- [x] A start that goes on in spite of a hint needs a reason, which is kept with the start
      (`test_a_start_in_spite_of_a_hint_keeps_its_reason`).

### Every task

- [x] The rules for cloud agents hold the reuse block once; the task template takes it from
      there: `package_norm.py order`, which writes every text (`test_the_text_of_an_order_passes`,
      `test_the_block_comes_once`).
- [x] `cloud-agent handover` asks for the minutes of the set-up and for what was installed by
      hand; the program sums them up for each week (`test_a_handover_says_what_the_setup_cost`,
      `test_each_week_is_summed_up_and_nobody_counts_twice`).

### Tests

- Unit:
  - [x] the check before a start with a fitting agent, a dead one, one on another account, a
        fitting package, and none of them (`TestBeforeAStart`).
- Integration:
  - [x] the set-up with a closed source, a wrong hash, a full disk and a time that ran out
        (`tests/test_cloud_core.py`: `TestClosed`, `TestFullDisk`, `TestTime`).
- E2E:
  - [ ] n/a: one real session per account is started by the operator and says "ready".
