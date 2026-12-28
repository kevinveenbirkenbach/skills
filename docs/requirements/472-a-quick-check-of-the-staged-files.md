# 472 - A Quick Check of the Staged Files

## User Story

A forgotten `__init__.py` or a dead link is found by a run of ten minutes, one
fault per run. Then the run starts again. After this change one command names
all cheap faults of the staged files within a minute.

As an agent that is about to commit, I want every cheap check to run at once
over what I staged, so that the long run finds only what needs it.

```bash
python3 skills/kvb-check-gate/scripts/quickcheck.py --repo <checkout> [--json]
```

It ends with 0 for `clean`, 1 for `findings`, 2 for wrong use or a failing git
and 3 for `incomplete`. It starts `quality`, the rule checker behind
`kvb-code-clean`, jscpd, which finds copied blocks, `ruff`, `shellcheck`,
`markdownlint-cli2` and `scripts/budget.py`, which counts the words of the
skills. The other checks are built in.

## Decisions (from the task, 2026-12-24)

1. **Only what a change touches**: "A quick check that runs only what a change
   touches".
2. **A small environment**: `budget.py` and `markdownlint-cli2` "must run with a
   small environment: PATH, an empty HOME, LANG".
3. **package.json**: "The markdownlint settings inside package.json count as
   settings."
4. **Long files**: "Try out whether jscpd skips files over 1000 lines, and say
   so in the page if it does." See Known Limits.

## Decisions of the agent (a proposal, not confirmed)

The operator has confirmed none of these points. The command is built and tested
on this branch. Point 1 asks for an exception to a rule, the others are details
of the build.

1. **A script of `kvb-check-gate` for now**, because pull request 62, the draft
   this change finishes, has it there. The rule in `AGENTS.md` puts such logic
   into `package-manager`. Open question: may it stay until a later move, or
   must it move first?
2. **Nothing calls it and it replaces no later check.** Naming it in a skill or a
   hook is a step of its own.
3. **What the commit touches, each staged file whole**, because the later checks
   judge whole files too: an old fault in a staged file is named. Only what is new
   counts for copied blocks, links and conflict markers (added lines), and for
   packages and requirements (new files). What a staged deletion breaks elsewhere
   is named as well: dead links, and a folder that loses its `__init__.py`.
4. **One end for all checks**, 58 seconds after the start. A limit per check was
   rejected, because a check that starts late would run past the minute.
5. **Never `clean` by silence**: a tool that a staged file needs and that is
   missing, fails or runs out of time is named with the next step, and so is what
   `quality` says it did not judge, except the rules `clean_cloud.py` counts as left
   out by design. The verdict is then `incomplete`, or `findings` when a check found
   something. A warning beside `clean` was rejected: nobody would read it.
6. **The small environment holds for every tool except `quality`**, which is
   found below the real HOME, and git, whose settings and filters stand there.
   LANG is always `C.UTF-8`, so the answers do not change with the language of the
   machine.
7. **The key `markdownlint-cli2` in the package.json of the top folder counts**
   and is named to the tool with `--config` and `--configPointer`: since 0.22 the
   tool does not look there by itself. A `.markdownlint-cli2.*` file in the top
   folder wins over it. A version number under the key is a dependency, no
   settings.
8. **Some faults are named twice**, by a built-in check and by `quality`. The
   built-in ones answer in seconds and also where `quality` is missing or late.
9. **It may run in a git hook**, because that is where a commit is still open:
   then the index of the commit counts, and git variables that the hook of another
   repository has set are ignored.
10. **`gates.py quick` stays**, the command of the pre-commit hook (requirement
    003). It also judges files the change leaves alone, refuses blanks at the end
    of a line, comments in JSON and a lone `=======` below a heading, and it alone
    writes the receipt, the note that lets a commit pass its hook. Joining the two
    is a step of its own.

## Approach

```mermaid
flowchart TD
    subgraph I["📥 1 · Index"]
        I1["🧾 git diff --cached"] --> I2["📂 Staged files in a temporary folder"]
    end
    subgraph C["🔎 2 · Checks, four at a time, 58 seconds"]
        C1["📐 Built in: conflict, package, JSON, YAML, TOML, link, requirement, words"]
        C2["🧰 Tools: quality, jscpd, markdownlint, shellcheck, ruff, budget"]
    end
    I2 --> C1
    I2 --> C2
    C1 --> F{"🔴 Something found?"}
    C2 --> F
    F -- "yes" --> V2["🛠️ findings: file, line, repair"]
    F -- "no" --> A{"⏱️ Did every tool answer?"}
    A -- "no" --> V3["❔ incomplete: tool, reason, next step"]
    A -- "yes" --> V1["✅ clean"]
    V2 --> I1
    V3 --> I1
    V1 --> G["📌 Commit, then the long run"]
    G --> R["👀 Review of the pull request"]
```

## Known Limits

- **jscpd and files over 1000 lines**: tried on 2026-12-24 with one block at the
  end of files of 999 to 3000 lines. jscpd 5.4.2, which `tools/package.json`
  pins, skips none of them. jscpd 4.3.0 leaves out every file over 1000 lines
  and says nothing, unless `--max-lines` allows more. The quick check allows
  more. If the repository has jscpd settings of its own, only those count, so
  jscpd 4 skips such files there.
- ruff and markdownlint judge only files with settings of theirs in the same
  folder or above, for ruff also `[tool.ruff]` in `pyproject.toml`. Without
  settings they are left out, and the output does not say so.
- jscpd compares only files with the suffix of a programming language, so no
  Terraform file and no script without a suffix. It reads files up to 100 MB; if
  the repository has jscpd settings their limit counts, or 1 MB if they name none.
  A `path` in those settings does not count: the whole repository is compared.
- jscpd leaves out a file that is no UTF-8 and says nothing, so a block copied out
  of one is not named.
- `principles.py` of `kvb-check-principles`, a later step before a commit, searches
  copied blocks as well. It takes no jscpd settings of the repository and leaves
  out files over 1 MB, so the two can differ.
- `quality` follows the exceptions in `.qualityignore.yml`, but none for a rule it
  lets nobody except. Of the other checks only the package check reads them: a
  copied block excepted there is still named.
- In a text file above 16 MB that git treats as binary, every line counts as
  added.
- The checks read a file as a checkout writes it: line ends, encodings and
  filters that `.gitattributes` sets apply. A symbolic link that leaves the
  repository is left out; settings behind such a link, or unmerged ones, end their
  check as not checked.
- A file name that is no UTF-8 ends the run as not checked. A message longer than
  500 characters is cut in the text output; `--json` holds all of it.
- A lone `=======` below a short title is taken for a heading in text files, so one
  below a word such as `Berlin` is not named.
- Links in Markdown are found by patterns, not by a Markdown parser. A link in code that is
  only indented is named; one whose target stands on the next line is not found.
- `markdownlint-cli2` up to 0.21 refuses a `package.json` behind `--config`, and a
  tool that a version manager starts through a file in the real HOME does not
  start with an empty one. Both end as not checked. A `.shellcheckrc` in the real
  HOME does not count.
- `budget.py` and settings that are code run as the caller, and a tool follows a
  path that a file or its settings name, also out of the repository. The small
  environment is no wall: run the command on repositories you trust, on a machine
  whose other users you trust.
- `shellcheck` gets 1 GB of memory; a script that needs more ends as not checked.
- After the verdict the temporary folder is deleted. In a repository of 3,500
  files on a busy machine that took 9 to 59 seconds more.
- Killed with SIGKILL the command leaves its temporary folder and the tools that
  still run behind. A signal while the folder is deleted leaves the rest of it.
- A `.ignore`, `.shellcheckrc`, `node_modules` or `package.json` in a folder above
  the temporary one would count for jscpd, `shellcheck` or `markdownlint-cli2`. If
  one is there when the tool is due, it is not started and ends as not checked.
  The tests of the command turn red on such a machine and name the file.
- Python before 3.11 ends with an error and no verdict.
- `python3 -I` does not find the package beside the script, so a hook must start
  it without `-I`.
- `quality` can take longer than the minute on a large change and is then named
  as not checked. That GitHub checks a repository with another version of it is
  not named here; `clean_cloud.py` says so.
- The limit of a `SKILL.md` is 600 words where a repository has no
  `scripts/budget.py`, and the one of that script where it has one.

## Acceptance Criteria

Run on 2026-12-24:
`python3 -m pytest tests/test_quickcheck.py tests/test_quickcheck_edges.py`:
59 passed, 127 subtests passed.

### Verdict

- [x] One planted fault per check is named with its file and line, each alone and all in one run.
      Evidence: `TestPlantedFaults`.
- [x] A fault that is not staged is not named. A staged fault is named even when the working tree is already repaired.
      Evidence: `TestPlantedFaults`.
- [x] Without a tool that a staged file needs the verdict is never `clean`, and the tool is named with its install command.
      Evidence: `TestIncomplete`.
- [x] A check that hangs is ended with the processes of its session, and `quality` can end the tools it started in sessions of their own.
      Evidence: `TestLimits`.
- [x] A file `quality` leaves unread is named, also beside findings; a file that is no text is not.
      Evidence: `test_a_file_quality_left_unread_is_not_clean`.
- [x] A folder the repository excepts from the package rule of `quality` is not named, in each form `quality` knows.
      Evidence: `test_a_package_exception_holds_in_each_form_quality_knows`.
- [x] The verdict stands within a minute, before the temporary folder is deleted.
      Evidence: `test_the_verdict_stands_within_a_minute_and_before_the_folder_is_deleted`.
- [x] In a git hook the index of the commit is judged, and that of no other work tree.
      Evidence: `test_a_hook_judges_the_index_of_the_commit_and_of_no_other_work_tree`.

### Repository code and settings

- [x] `scripts/budget.py`, `markdownlint-cli2`, jscpd, ruff and shellcheck see only PATH of the caller, an empty HOME and LANG.
      Evidence: `test_every_program_sees_a_small_environment_only`.
- [x] Settings under `markdownlint-cli2` in `package.json` are applied, and `fix: true` there changes no file.
      Evidence: `TestRealTools`.
- [x] They do not count beside a `.markdownlint-cli2.*` file. A dependency of that name is no settings file, and a `package.json` nobody can read ends as not checked.
      Evidence: `TestRealTools`, `test_each_edge_is_judged_as_the_later_checks_do`, `test_a_package_file_nobody_can_read_leaves_the_question_of_its_settings_open`.
- [x] What a staged link leads to stays as it is, also where the link replaces a folder.
      Evidence: `test_what_a_staged_link_leads_to_stays_as_it_is`.
- [x] A settings file above the temporary folder is named and not obeyed.
      Evidence: `test_a_settings_file_above_the_temporary_folder_is_named_and_not_obeyed`.
- [x] jscpd settings in `.config/` count like those in `.jscpd.json`.
      Evidence: `TestRealTools`.
- [x] A copied block below line 1000 is named, by the jscpd that `tools/package.json` pins and by one that skips such files by itself.
      Evidence: `TestRealTools`, `test_each_edge_is_judged_as_the_later_checks_do`.
- [x] A file up to 16 MB that `.gitattributes` keeps out of a diff is judged on its added lines only.
      Evidence: `test_each_edge_is_judged_as_the_later_checks_do`.
- [x] A template, a file git lfs holds and a script for another interpreter get no `shellcheck` finding.
      Evidence: `test_each_edge_is_judged_as_the_later_checks_do`.
- [x] A dead link below a code fence is named when the fence ended with its quote, is only indented code or stands inside a comment.
      Evidence: `test_each_edge_is_judged_as_the_later_checks_do`.

### Tests

- Unit: n/a: every rule is proven on a real git repository.
- Integration:
  - [x] the first two groups: `tests/test_quickcheck.py` and `tests/test_quickcheck_edges.py`.
- E2E: n/a: no page of the hub changes.
