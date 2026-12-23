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
   159; a warning, since one stranger could then keep every result `open`.
5. **Who gives way**: the script names a number that a new document shares
   with another one. The higher pull request, or an agent without one, renames
   at once; the lower one only when the clash still stands before its last
   commit. Both look again after each rename and stop after ten. In a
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
12. **No script names of the laptop** in the skill: `cloud/install.py` refuses
    a cloud skill that names one (347), so step 5 says `hold` of the
    `kvb-org-queue` skill. Rejected: a softer installer.
13. **Branches without a pull request stay unseen**, as the task defines it.
    Rejected: reading every branch, most of them old. An open draft pull
    request is enough to make a number count. A clash stays unseen as well
    when the local branch has another name than the pushed one and a pull
    request goes to that one.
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

- [ ] A fresh agent with a typo to correct ends with `not-needed` and the
      reason, and writes no file.
- [ ] A fresh agent with a change that 340 covers ends with `not-needed` and
      names 340, and writes no file.
- [ ] A fresh agent with a small new feature pushes a linted draft and its
      index line, with both decision sections and without a question that
      stops it; no heading claims "operator-confirmed".
- [ ] A fresh agent whose task needs a public name runs
      `cloud-agent ask --operator public-name` and goes on to a pushed draft
      with the result `open`.

### The number

- [ ] Two open pull requests that both add 003 give 004, and the output names
      both.
- [ ] With 001, 002 and 005 the next number is 006.
- [ ] A project without numbers gets `number: none` and the reason.
- [ ] Without `gh`, with HTTP 502 or with an answer that is no JSON the script
      exits 0, stderr starts with `warning:`, and the number is the highest
      one read so far plus one, at least the one of the checkout.
- [ ] When the answers take longer than 90 seconds in all, the script ends
      with that warning and the number read so far.
- [ ] The prefix and the zeros follow the project: `REQ-0099` gives
      `REQ-0100`, `9` gives `10`.
- [ ] 999999 in a pull request from another repository is named as left out,
      and the number stays the one behind the project.
- [ ] A pull request with a file in the place of the folder adds nothing, and
      the ones after it are still read.
- [ ] A new document whose number stands on a branch or in a pull request too
      gives a line `taken:` with the place, also after the base came in.
- [ ] In this repository the script names every pull request that is open.

### The skill

- [ ] `wc -w` counts at most 600 words in `SKILL.md`.
- [ ] `cloud/install.py` installs the skill with its script and `cloud.md`.
- [ ] `git diff` of `SKILL.md` against the base shows four changes: the
      metadata, the way into `cloud.md`, the story, and the name of the queue
      command.

### Tests

- Unit:
  - [ ] `tests/test_create_requirement.py` is green, and red without
        `next_number.py`.
- Integration:
  - [ ] `TestCloudInstall` in the same file runs the real installer on the
        skill, and is red without `cloud: true`.
- E2E: n/a: the four agents of the first group are the run from end to end.
