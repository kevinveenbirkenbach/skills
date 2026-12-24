# 446 - Honest Requirement Drafts in the Cloud

## User Story

An agent in the cloud has to write down why a change exists, but the way to do
that asks four questions and at night nobody answers them. So it wrote nothing
or claimed a yes that nobody had given, and ten agents took the same number.
After this change it writes a draft without waiting, and everybody sees at a
glance what was asked for, what the agent decided itself and what still needs
an answer.

As the operator, I want cloud agents to write honest requirement drafts, so
that I can trust every "confirmed" I read and later nobody has to guess why a
change exists.

## Decisions (from the task, 2026-12-23)

1. **The laptop**: "The laptop's way stays as it is."
2. **Context**: "In the cloud the task text is the context."
3. **Not needed**: "First look whether an existing requirement already covers
   the change: then nothing is written, and the result is not-needed with its
   number." And: "A pure repair without new behaviour is not-needed too, with
   that reason."
4. **Two kinds of decisions**: "A decision the task text gives stands under
   'Decisions (from the task, <date>)' with its words. One the agent takes
   itself stands under 'Decisions of the agent (not confirmed)' with the reason
   and the rejected way".
5. **Questions**: "only one that is hard to undo becomes a question through
   `cloud-agent ask`".
6. **No invented yes**: "'operator-confirmed' is never written in the cloud."
7. **The story**: "The user story starts with three sentences that tell a
   small story anybody understands". "This holds on the laptop too."
8. **Boxes**: "each can be proven or refuted by one check. In the cloud the
   agent ticks a box only with its proof beside it".
9. **Number**: "scripts/next_number.py --repo DIR: the highest number in the
   base and in the files of all open pull requests, plus one, through `gh api`
   (REST), with the pull requests it looked at. GitHub silent: the number of
   the checkout plus one and a warning. The project's own naming decides the
   form; a project without numbers gets none."
10. **Writing**: "The file is written at once on the agent's own branch,
    linted with markdownlint-cli2 and added to the index if the project has
    one."
11. **The end**: the line to run next, "`cloud-agent skill
    kvb-create-requirement clean|open|not-needed`" with the number and title
    or the reason.
12. **Size and place**: "SKILL.md holds at most 600 words: cloud details go
    into a new cloud.md beside it. Its head gets metadata cloud: true."
13. **Ruled out**: "another document form, a requirement for every small
    repair, a second skill."

## Decisions of the agent (not confirmed)

1. **Every base counts**: the script reads the default branch and each branch
   an open pull request of the project itself goes to. Rejected: only the
   default branch, since the release line here is another one; a flag for the
   base, since a caller who forgets it gets a number that is taken; the bases
   of strangers too, since they could then choose any branch.
2. **One look per pull request**: it reads the folder of the requirements at
   the head commit. Rejected: the list of changed files, which needs 27 calls
   for one open pull request of this repository and ends at 3000 files.
3. **Numbers, no names**: of a pull request the script prints only the
   numbers it adds. Anybody can open one, so its file names are foreign text
   in front of an agent. Rejected: printing the names.
4. **A stranger cannot stop the count**: numbers of a pull request from
   another repository that lie more than 100 beyond the branches are named and
   left out. Otherwise one file `999999-x.md` gives every agent the same
   number. This departs from "all open pull requests", and its price is that
   an honest number of a stranger beyond the limit is only named. The pull
   requests of the project are read first, and a file in the place of the
   folder counts as no folder. Rejected: the same limit for the project's own
   pull requests, since one of them held 160 to 338 on a base that ended at
   159; a warning, since one stranger could then keep every result `open`. For
   the same reason a folder of a stranger that GitHub lists only in part gives
   no warning, while one of the project does.
5. **Who gives way**: the script names a number that a new document shares
   with another one, and the pull request that holds it. The higher pull
   request, or an agent without one, renames at once; the lower one only when
   the clash still stands before its last commit. Both look again after each rename and stop after ten. In a
   simulation 2 and 3 agents left no number twice, 10 agents in 2 of 1000 runs
   at most. Rejected: only the higher one moves, which left one in 29 of 100
   runs of two agents; no look after the last rename, which left one in 28 of
   100 runs of ten; whoever sees it moves, which took four times the renames
   with ten agents; a reservation, which needs a place all agents write to.
6. **A silence in the middle**: what was read before still counts, so the
   number is the one of the checkout plus one or higher. All calls share 90
   seconds, less than the two minutes a shell call gets. Rejected: going back
   to the checkout alone, which forgets numbers known to be taken.
7. **What GitHub hides**: when it shows the folder nowhere, the script warns
   as if GitHub were silent, because it answers 404 as well for what a token
   may not read. Rejected: taking the 404 for an empty folder.
8. **What counts as numbered**: at least half of the documents start with a
   number, with one word before it at most (`REQ-0417`). Rejected: a wider
   pattern, which reads `move-to-python-3.md` as number 3. The agent counts
   by hand where the script sees no number and names that.
9. **No guess**: several folders called `requirements`, a `--folder` without
   documents and two equally common forms end with exit 2. Rejected: the first
   one that fits.
10. **One repository, by name**: the script reads the one `gh` finds and
    prints it; `GH_REPO` picks another one. Rejected: reading the parent of a
    fork as well, which gives a fork that lives on its own the numbers of a
    foreign project.
11. **The number script serves the cloud only**, named in `cloud.md` and not
    in `SKILL.md`, because of decision 1 of the task. Rejected: the same count
    on the laptop, a change of its way. It lies in the skill because the task
    says so; `AGENTS.md` wants such logic as a `pkgmgr` command. A move there
    later changes one command in `cloud.md`.
12. **The laptop's words stay**: step 5 of `SKILL.md` names `queue.py hold` as
    before, and `cloud/cloud.json` allows that name for this one file (347),
    since a cloud session reads `cloud.md` instead. Rejected: other words for
    the command, which change the laptop's way.
13. **Branches without a pull request stay unseen**, as the task defines it.
    Rejected: reading every branch, most of them old. An open draft pull
    request is enough to make a number count, and an agent without one names in
    its result that nobody else sees its number. A file of the same name with
    other content is a clash too, for two agents can choose the same name; the
    same content is a copy. The own pull request is the one of the branch that
    is checked out, so after a change that is not pushed yet a branch pushed
    under another name looks like another one.
14. **Drafts of others cover nothing**: only a requirement of the project
    makes a change `not-needed`. Rejected: counting those in open pull
    requests, since nobody has accepted them and a stranger could stop a
    requirement with one.
15. **An issue is not the task**: what an agent takes from an issue or a
    comment is its own decision, with the source. Rejected: quoting it as the
    task, which turns the word of a stranger into a decision of the operator.
16. **This document is 446**, the number the script gives today. It was 417
    first, but a branch without a pull request cites a requirement 423 that is
    in no branch, so the numbers from 417 up may be taken on the laptop.
    Rejected: keeping 417, which would have needed an answer.

## Approach

```mermaid
flowchart TD
    A0["📨 Task text"] --> A1
    subgraph A["🔍 A · Needed?"]
        A1{"📚 Covered by a requirement?"} -- "no" --> A2{"🩹 Pure repair?"}
    end
    A1 -- "yes" --> D2["🏁 not-needed, with number or reason"]
    A2 -- "yes" --> D2
    A2 -- "no" --> B1
    subgraph B["✍️ B · Draft"]
        B1["🗂️ Split decisions: task, agent"] --> B2{"↩️ Hard to undo?"}
        B2 -- "yes" --> B3["❓ cloud-agent ask, with the way taken"]
        B2 -- "no" --> B4["🔢 next_number.py"]
        B3 --> B4
        B4 --> B5["📝 File and index line on the own branch"]
        B5 --> B6{"🧪 markdownlint-cli2 green?"}
        B6 -- "🔴 no: fix" --> B5
    end
    B6 -- "🟢 yes" --> C1
    subgraph C["📤 C · Out"]
        C1["⬆️ Commit and push"] --> C2{"🔢 Number taken twice?"}
        C2 -- "yes, and I give way" --> B4
    end
    C2 -- "no" --> D1["🏁 clean or open, with number and title"]
    D1 --> D3["👀 Review of the pull request"]
```

## Acceptance Criteria

### The way in the cloud

A stand-in for `cloud-agent` records the calls in these runs; the real one is
not on the base yet.

- [x] A fresh agent with a typo to correct ends with `not-needed` and the
      reason, and writes no file.
      Evidence: fresh subagent "a typo task"; log of the stand-in:
      `not-needed`, "Repair: corrects the misspelled word ..."; `git status`
      and `git log`: no new file, no new commit.
- [x] A fresh agent with a change that 340 covers ends with `not-needed` and
      names 340, and writes no file.
      Evidence: fresh subagent "a covered change"; log of the stand-in:
      `not-needed`, "340 - Cloud Lane for Delegated Tasks: decision 3 and ...";
      `git status` and `git log`: no new file, no new commit.
- [x] A fresh agent with a small new feature pushes a linted draft and its
      index line, with both decision sections and without a question that
      stops it; no heading claims "operator-confirmed".
      Evidence: fresh subagent "a small feature"; log of the stand-in: `clean`,
      "447 - Length of the Budget List", no `ask`; `git log` of its remote: the
      draft and the index line; `markdownlint-cli2`: 0 issues; `grep
      operator-confirmed`: nothing.
- [x] A fresh agent whose task needs a public name runs
      `cloud-agent ask --operator public-name` and goes on to a pushed draft
      with the result `open`.
      Evidence: fresh subagent "a hard to undo decision"; log of the stand-in:
      `ask` with `public-name`, then `open`, "447 - Skills from PyPI; open: the
      name ..."; `git log` of its remote: the draft.

### The number

- [x] Two open pull requests that both add 003 give 004, and the output names
      both.
      Evidence:
      `test_two_open_pull_requests_that_both_add_one_leave_the_number_behind_both`;
      `python3 -m pytest -q tests/test_create_requirement.py`: 29 passed.
- [x] With 001, 002 and 005 the next number is 006.
      Evidence: `test_a_gap_stays_a_gap_and_ten_is_more_than_nine`; `python3 -m
      pytest -q tests/test_create_requirement.py`: 29 passed.
- [x] A project without numbers gets `number: none` and the reason.
      Evidence:
      `test_a_project_without_numbers_gets_none_and_the_reason_without_a_look_at_github`;
      `python3 -m pytest -q tests/test_create_requirement.py`: 29 passed.
- [x] Without `gh`, with HTTP 502 or with an answer that is no JSON the script
      exits 0, stderr starts with `warning:`, and the number is the highest
      one read so far plus one, at least the one of the checkout.
      Evidence:
      `test_a_silent_github_gives_the_number_of_the_checkout_plus_one_and_a_warning`
      and
      `test_what_was_read_before_github_fell_silent_still_counts_and_the_warning_names_the_call`;
      `python3 -m pytest -q tests/test_create_requirement.py`: 29 passed.
- [x] When the answers take longer than 90 seconds in all, the script ends
      with that warning and the number read so far.
      Evidence: `test_a_slow_github_is_silent_once_the_time_is_up`; `python3 -m
      pytest -q tests/test_create_requirement.py`: 29 passed.
- [x] The prefix and the zeros follow the project: `REQ-0099` gives
      `REQ-0100`, `9` gives `10`.
      Evidence: `test_prefix_and_width_follow_the_documents`; `python3 -m
      pytest -q tests/test_create_requirement.py`: 29 passed.
- [x] 999999 in a pull request from another repository is named as left out,
      and the number stays the one behind the project.
      Evidence:
      `test_a_number_a_stranger_sets_far_beyond_the_project_is_named_and_does_not_count`;
      `python3 -m pytest -q tests/test_create_requirement.py`: 29 passed.
- [x] A pull request with a file in the place of the folder adds nothing, and
      the ones after it are still read.
      Evidence:
      `test_a_file_in_the_place_of_the_folder_adds_nothing_and_stops_nothing`;
      `python3 -m pytest -q tests/test_create_requirement.py`: 29 passed.
- [x] A new document whose number stands on a branch or in a pull request too
      gives a line `taken:` with the place, also after the base came in.
      Evidence: the tests of `TestATakenNumber`; `python3 -m pytest -q
      tests/test_create_requirement.py`: 29 passed.
- [x] A clash with a pull request that others build on is named by that pull
      request and not by its branch.
      Evidence, green on 2026-12-24:
      `test_a_clash_with_a_pull_request_others_build_on_names_that_one_and_not_the_branch`.
- [x] A pull request that goes into the agent's own branch is not named, since
      it gives way to that branch; one from another repository is.
      Evidence, green on 2026-12-24:
      `test_what_goes_into_my_branch_gives_way_unless_a_stranger_or_nobody_with_a_pull_request_is_involved`.
- [x] A list of files that GitHub cuts short gives the warning, except in a
      pull request from another repository.
      Evidence, green on 2026-12-24:
      `test_a_folder_github_shows_only_in_part_is_a_warning_unless_a_stranger_made_it_too_long`.
- [x] In this repository the script names every pull request that is open.
      Evidence: `next_number.py --repo .` against `gh api
      repos/{owner}/{repo}/pulls?state=open`: the same 22 numbers on
      2026-12-23.

### The skill

- [x] `wc -w` counts at most 600 words in `SKILL.md`.
      Evidence: `wc -w skills/kvb-create-requirement/SKILL.md`: 599.
- [x] `cloud/install.py` installs the skill with its script and `cloud.md`.
      Evidence: `TestCloudInstall`; `python3 -m pytest -q
      tests/test_create_requirement.py`: 29 passed.
- [x] `git diff` of `SKILL.md` against the base shows three changes: the
      metadata, the way into `cloud.md` and the story.
      Evidence: `git diff c1a0b69a -- skills/kvb-create-requirement/SKILL.md`:
      these three and nothing else.

### Tests

- Unit:
  - [x] `tests/test_create_requirement.py` is green, and red without
        `next_number.py`.
        Evidence: the whole file; `python3 -m pytest -q
        tests/test_create_requirement.py`: 29 passed, and without the script
        an error before the first test; `make test`: 8292 passed, 18 skipped.
- Integration:
  - [x] `TestCloudInstall` in the same file runs the real installer on the
        skill, and is red without `cloud: true`.
        Evidence: `TestCloudInstall`; `python3 -m pytest -q
        tests/test_create_requirement.py`: 29 passed, and without the line
        `cloud: true` 1 failed.
- E2E: n/a: the four agents of the first group are the run from end to end.
