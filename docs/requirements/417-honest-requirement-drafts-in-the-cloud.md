# 417 - Honest Requirement Drafts in the Cloud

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
4. **Two kinds of decisions**: one the task gives stands under "Decisions
   (from the task, <date>)" with its words, one the agent takes under
   "Decisions of the agent (not confirmed)" with the reason and the rejected
   way.
5. **Questions**: "only one that is hard to undo becomes a question through
   `cloud-agent ask`".
6. **No invented yes**: "'operator-confirmed' is never written in the cloud."
7. **The story**: "The user story starts with three sentences that tell a
   small story anybody understands". "This holds on the laptop too."
8. **Boxes**: "each can be proven or refuted by one check. In the cloud the
   agent ticks a box only with its proof beside it".
9. **Number**: "the highest number in the base and in the files of all open
   pull requests, plus one, through `gh api` (REST), with the pull requests it
   looked at. GitHub silent: the number of the checkout plus one and a
   warning." And: "a project without numbers gets none."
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
   an open pull request goes to. Rejected: only the default branch, since the
   release line here is another one; a flag for the base, since a caller who
   forgets it gets a number that is taken.
2. **One look per pull request**: it reads the folder of the requirements at
   the head commit. Rejected: the list of changed files, which needs 27 calls
   for one open pull request of this repository and ends at 3000 files.
3. **Numbers, no names**: of a pull request the script prints only the
   numbers it adds. Anybody can open one, so its file names are foreign text
   in front of an agent. Rejected: printing the names.
4. **Two agents at the same moment**: after the push the agent looks again,
   and of two pull requests with one number the higher one takes the next.
   Rejected: reserving numbers, which needs a place all agents write to.
5. **What GitHub hides**: when it shows the folder nowhere, the script warns
   as if GitHub were silent, because it answers 404 as well for what a token
   may not read. Rejected: taking the 404 for an empty folder.
6. **Several folders** called `requirements` are refused until `--folder`
   names one. Rejected: the first one.
7. **The number script serves the cloud only**, named in `cloud.md` and not
   in `SKILL.md`, because of decision 1 of the task. Rejected: the same count
   on the laptop, a change of its way.
8. **No script names of the laptop** in the skill: `cloud/install.py` refuses
   a cloud skill that names one (347), so step 5 says `hold` of the
   `kvb-org-queue` skill. Rejected: a softer installer.
9. **Branches without a pull request stay unseen**, as the task defines it.
   Rejected: reading every branch, most of them old. An open draft pull
   request is enough to make a number count.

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
        C2 -- "yes, higher pull request" --> B4
    end
    C2 -- "no" --> D1["🏁 clean or open, with number and title"]
    D1 --> D3["👀 Review of the pull request"]
```

## Acceptance Criteria

### The way in the cloud

- [ ] A fresh agent with a typo to correct ends with `not-needed` and the
      reason, and writes no file.
- [ ] A fresh agent with a change that 340 covers ends with `not-needed` and
      names 340, and writes no file.
- [ ] A fresh agent with a small new feature pushes a linted draft and its
      index line, with both decision sections, without a question and without
      the words "operator-confirmed".
- [ ] A fresh agent whose task needs a public name runs
      `cloud-agent ask --operator public-name` and goes on to a pushed draft
      with the result `open`.

### The number

- [ ] Two open pull requests that both add 003 give 004, and the output names
      both.
- [ ] With 001, 002 and 005 the next number is 006.
- [ ] A project without numbers gets `number: none` and the reason.
- [ ] Without `gh`, with an HTTP error, a hanging call or an answer that is no
      JSON the number is the one of the checkout plus one, exit 0, and stderr
      starts with `warning:`.
- [ ] The prefix and the zeros follow the project: `REQ-0099` gives
      `REQ-0100`, `9` gives `10`.
- [ ] In this repository the script reads every pull request that is open.

### The skill

- [ ] `wc -w` counts at most 600 words in `SKILL.md`.
- [ ] `cloud/install.py` installs the skill with its script and `cloud.md`.
- [ ] Of the steps for the laptop only the story in the user story and the
      name of the queue command differ from the base.

### Tests

- Unit:
  - [ ] `tests/test_create_requirement.py`: pull requests, bases, naming,
        refusals and silence; each rule of the script turns a test red when it
        is taken out.
- Integration:
  - [ ] `tests/test_cloud_install.py`: `make cloud` installs the real set with
        this skill in it.
- E2E:
  - [ ] The four agents of the first group run in this repository.
