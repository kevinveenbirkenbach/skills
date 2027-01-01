# 471 - Every Cloud Machine Is Ready

## User Story

As the operator, I want to paste one short text once into the setup field of my cloud
environment, so that every new cloud agent starts with the same skills, the same Quality
and the same checks, without my help.

Evidence: the cloud agents of 22 to 25 December 2026 each lost up to an hour to their
machine. They looked for `shellcheck`, Quality came in another version than the repository
pins, and `git` 2.43 lacks an option the tests use.

## Decision of the operator

24 December 2026, decision `535ea998d7b7072d`: one setup script for all cloud agents.

## What stands already

- `cloud/setup.sh` prints a text that loads one commit and compares one checksum (441).
- `cloud/ready.py` installs the skills, the rules, `cloud-agent` and its hooks, then
  MEDUSA, `ruff`, `lizard`, `jscpd` and `markdownlint-cli2`, each by hash.
- A difference stops the text with exit code 1, which keeps every session from starting.
  Quality is not installed, and no file says what is absent.

## Proposals of agents (not confirmed by the operator)

1. **The text always ends with 0.** Without network, with a broken archive or another
   checksum it installs nothing, prints one line and writes the marker. The marker of an
   earlier setup stays, for what it names is still there, also when the skills of the
   later one are refused.
2. **The marker is `~/.cloud-ready.json`.** A program counts only when its name stands
   under `installed`: there it has answered with the version it is pinned to. What is
   absent stands under `left_out` with the reason, what runs and still finds less than
   it seems to stands under `limits`. [cloud/README.md](../../cloud/README.md) names the form.
3. **One list of tools**, `cloud/tools.json`, for this setup and made for the scan on
   GitHub (470) as well.
4. **Quality comes from its own flake with `nix`**, which the image brings: the commit of
   the release fixes it, its `flake.lock` every scanner, and the rest of the programs come
   from the same lock. It lands in `~/.nix-profile`, where the skill `kvb-code-clean` looks
   for it. A line that names Quality without a release of the list is refused and never
   becomes the newest one.
5. **One command, `cloud-ready`**: `show` prints the marker, `quality` changes to the
   version the repository pins, `install` prints the recipe of the install target of the
   repository, `load` loads what was left out. Only `load` runs without the agent, once,
   from the setup.
6. **`install` runs only with a second word, `--read`.** What `make` runs cannot be told
   without running it, so the print never claims to be all of it.
7. **Nothing of a checkout runs unasked**: every program starts in the folder of the setup,
   for Python and `markdownlint-cli2` run files of the folder they start in.
8. **The database of Quality is not part of the setup.** It is 4.7 GB from three more
   hosts, so the first whole check loads it by itself in about two minutes. Where these
   hosts are closed, a whole check ends with 2; `limits` says so.

## Question, answered

1. May the environment also reach `cache.nixos.org` and `github.com`? Answered with yes in
   the cloud session on 25 December 2026. Both are used by `nix` alone. That makes six
   hosts, with `codeload.github.com`, `pypi.org`, `files.pythonhosted.org` and
   `registry.npmjs.org`.

## Approach

```mermaid
flowchart TD
    T["📋 Text in the setup field"] --> L{"🌐 One commit loaded, checksum equal?"}
    L -- "🔴 no" --> N["🧾 One line, marker: nothing"] --> Z["✅ End with 0"]
    L -- "🟢 yes" --> R["🧰 ready.py: skills, rules, cloud-agent"]
    R --> C["📦 cloud-ready load: each group in its pinned versions"]
    C --> M["🧾 Marker: installed, left out, limits, seconds"] --> Z
    Z --> A["🤖 The agent starts"]
    A --> Q["🛡️ cloud-ready quality: the pinned version"]
    A --> I["🏗️ cloud-ready install: the target of the repository"]
```

## Acceptance Criteria

### The text

- [x] The printed text installs the skills, Quality, MEDUSA and the tools of the checks
      in a fresh home folder and ends with 0
      (`test_the_text_makes_a_machine_ready_and_a_second_run_loads_nothing_again`).
- [x] With another checksum it installs nothing, says so in one line, writes the marker
      and ends with 0 (`test_another_checksum`).
- [x] The same without network (`test_no_network`) and with a broken archive
      (`test_a_broken_archive`).
- [x] A second run on the same machine ends with the same marker and loads no package again
      (the test of the first box).
- [x] The whole setup asks no host but the six and the five for the images of core (532),
      also when a setting of the machine names another one: a file or a variable of `pip`,
      `npm`, `git` or `nix` (the test of the first box,
      `test_git_reads_no_file_that_could_name_another_host`).
- [x] A moving name, such as a branch or a tag, is refused when the text is printed
      (`test_whatever_can_move_or_says_too_much_is_refused`).
- [x] No file of the folder the setup starts in runs (the test of the first box).

### The marker

- [x] It names each program with its version or with the reason why it is absent (the test
      of the first box, `test_what_the_registries_did_not_give_is_named_and_loaded_later`).
- [x] A program that does not answer with its pinned version is not under `installed`
      (`test_the_commands_of_the_agent`,
      `test_a_program_that_names_its_pin_beside_another_version_does_not_count`). The
      Quality it asks is the one in `~/.nix-profile`, which `kvb-code-clean` runs, and
      counts only when `nix` loaded it from its pinned commit (`test_the_commands_of_the_agent`).
- [x] A later setup that gets nothing takes no program away
      (`test_what_the_registries_did_not_give_is_named_and_loaded_later`).
- [x] It is `ready` only after a setup that came to its end
      (`test_a_load_does_not_make_a_setup_whole_that_broke_off`,
      `test_skills_that_are_refused_or_do_not_come_to_their_end`).
- [x] It says `trivy has no database` as long as there is none
      (`test_a_limit_stands_as_long_as_it_holds`).
- [x] It names no address a setting of the machine points `pip`, `npm` or `nix` to (the test of
      the first box).
- [x] Without a marker `cloud-ready show` ends with 1 (`test_without_a_marker_nothing_counts`).

### The commands

- [x] `cloud-ready quality` changes to the version the repository pins
      (`test_the_commands_of_the_agent`), wherever it stands
      (`test_a_pin_is_found_where_it_stands`), in this repository to the one its workflow
      installs (`test_this_repository_gets_the_release_its_own_workflow_installs`), and
      refuses what it cannot read
      (`test_a_pin_nobody_can_read_is_refused_and_never_the_newest`).
- [x] It does so in under a minute. Measured by hand, several times: 10 to 21 seconds, on
      30 December 2026 4 to 13 seconds.
- [x] `cloud-ready install` prints the recipe and says that `make` can run more than it;
      nothing of the Makefile runs without `--read`, and the setup never calls it
      (`test_the_commands_of_the_agent`).

### Time

- [x] The setup ends within five minutes on two cores. Measured by hand with an empty store:
      90 seconds on two cores on 25 December 2026; with Quality 1.9.0 and the share of core
      (532) 160 seconds on two cores and 145, 147 and 166 on four on 30 December 2026.
- [x] A step that hangs is ended with all it started and leaves the others their time
      (`test_a_step_that_hangs_is_ended_with_all_it_started`,
      `test_a_step_that_hangs_leaves_the_others_their_time`). What such a step leaves does not
      count until it came anew (`test_a_group_whose_load_was_cut_off_counts_once_it_came_anew`).

### Tests

- Unit:
  - [x] The marker, the pins, the recipe, a step that hangs (`tests/test_cloud_machine.py`).
- Integration:
  - [x] The printed text against a local server in place of the six hosts: the good case,
        a wrong checksum, no network, a broken archive, a second run
        (`tests/test_cloud_setup_served.py`).
- E2E:
  - [ ] The printed text with the real packages in a fresh home folder on a cloud machine,
        its commit from GitHub. Run once with the archive from a local server, because the
        commit was not on GitHub yet.
