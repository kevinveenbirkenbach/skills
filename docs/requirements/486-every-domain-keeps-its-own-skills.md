# 486 - Every Domain Keeps Its Own Skills

## User Story

Much of what agents can do lies in folders of single agents. It shall become
skills, and each skill shall live where its subject lives: a skill about the
shop in the repository of the shop. Then several repositories install skills
into the same folder, and today the last one wins: the installer here
deletes an installed skill of the same name without a word.

As the operator, I want every repository to bring its own skills without
harming those of another one, so that agents and people without access to
the code can use them.

## Decisions (operator-confirmed 2026-12-27, answers `dd9a303fda38db6f` and `4e2ef652c57bfa9d` checked by the coordinator; do not re-litigate)

1. **The agents' tools become shared skills**, each with a requirement of its
   own.
2. **Skills for people and agents without access to the code** lie in the
   repository of their domain.
3. **Money, customer data and everything public** always need the operator's
   click.

## Decisions of the agent (not confirmed)

1. **The source is `skills/<prefix>-<name>/SKILL.md`** in the repository of
   the domain. `.claude/skills` and `.agents/skills` hold copies only.
2. **Each repository installs its own skills**, as 022, decision 1 has it for
   Quality; this repository starts that installer at a pinned version.
   Repositories without an installer stay pinned by commit and hash in
   `skills-lock.json`. Rejected: copying the files of every domain from
   here, which makes two installers for one folder.
3. **One list of prefixes**, `skill-prefixes.json` in the root of this
   repository: for each prefix its repository and its installer, sorted. No
   prefix stands twice or begins with another one; `kvb-quality-` below
   `kvb-` is the one exception, and the list marks it.
4. **Every copy names its owner**: the installer writes the repository into
   a file beside the copied `SKILL.md`.
5. **An installer replaces and deletes only its own copies.** A folder of
   another owner, or without that file, stays and is named; the install goes
   on with the others and ends with an error. A copy from before this change
   counts as its own once, when the prefix in the list belongs to it and its
   files are those of a version of its repository. The prefix alone proves
   nothing: an old folder that stays unclear is left alone and named.
6. **The list is public**: it names prefix and repository, never what a
   private domain does.
7. **A skill for people without the code** names in `compatibility` what it
   needs, and uses only pages and programs they can reach.
8. **The form is checked by Quality**, with rules for form and place. The
   shorter limit for the skills of this repository stays.

## Approach

```mermaid
flowchart TD
    subgraph A["🏠 A · In the domain"]
        A1["✍️ skills/prefix-name"] --> A2["🔎 Quality checks form and place"]
    end
    A2 --> B1["📌 Version pinned here"]
    B1 --> C1["📦 Installer of the domain"]
    L["🗒️ List of prefixes"] --> C1
    C1 --> C2{"🏷️ Folder free or own?"}
    C2 -- "🟢 yes" --> C3["✅ Copy with its owner"]
    C2 -- "🔴 no" --> C4["🛑 Named and left alone"]
```

## Acceptance Criteria

### List

- [ ] A prefix that stands twice, or begins with another one without the
      mark, fails the tests of this repository.
- [ ] Every installed skill of ours has a prefix of the list or an entry in
      `skills-lock.json`.

### Install

- [ ] After an install every copied skill names its repository.
- [ ] A folder of another owner has the same content after the install, its
      name stands in the output, and the install ends with an error.
- [ ] A skill that left its repository is removed by that repository's
      installer and by no other one.
- [ ] The first install after this change takes over the copies made before
      it whose files are those of a version of its repository, leaves every
      other one alone and names it.
- [ ] An install for one project follows the same rules.

### Skills without the code

- [ ] Each of them names in `compatibility` what it needs.
- [ ] A step that costs money, touches customer data or shows something in
      public ends at a card for the operator.

### Tests

- Unit:
  - [ ] the list with a doubled and an overlapping prefix, the owner of a
        copy, a copy without an owner.
- Integration:
  - [ ] two repositories that bring a skill of the same name, in both
        orders.
- E2E: n/a: no page changes.
