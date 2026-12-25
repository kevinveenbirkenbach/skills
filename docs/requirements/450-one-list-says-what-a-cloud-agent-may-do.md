# 450 - One List Says What a Cloud Agent May Do

## User Story

The agents in the cloud believed they were not allowed to push. They were. The
ban stood in the settings of seven repositories, and the text that started them
said it once more. Finished work stayed in packages, and somebody had to unpack
each by hand.

As the operator, I want to set what remote agents may do in one place, once for
all and once per repository, so that no agent waits for a right it has and none
takes one it lacks.

## Decisions (operator-confirmed 2026-12-23; do not re-litigate)

1. **Cloud agents may push** and need no approval for it. It means their own
   branch.
2. **Adjustable in the hub, in the part for remote agents**, once for all and
   once per repository.
3. **The rule lists that exist are improved**, no second list is built.
4. **Allowed without a question, for all repositories** (answer
   `219144fefabddd66`): commit and push on the own branch, open and change a
   draft, install packages, mark a draft ready, open any web address.
5. **A repository may be stricter and looser** than the value for all (answer
   `fd32366bf5dee873`).
6. **Never, and not adjustable** (both cards): main, a merge, a tag, a release,
   the settings of a repository and its secrets.

The first three were relayed by EOC from the operator's chat, the others are
signed answers.

## Decisions of the agent (not confirmed)

1. **One table**: a row per right, a column for all repositories and one per
   repository. Each cell is allow, ask or never. An empty cell of a repository
   takes the value for all.
2. **One more right**: run a command that is on no list. It starts as ask, which
   is a card ([449](449-a-cloud-agent-asks-and-the-hub-answers.md)).
3. **GitHub enforces the first four of decision 6** by its own rules, so a
   mistake in the table opens nothing. That is true only for a user who cannot
   change those rules, so the cloud user of
   [436](436-cloud-agents-reach-main-only-through-a-pull-request.md) comes first.
4. **The source is the hub's rule list** with its scopes for all and for one
   repository. A rule gets one more field, for whom it counts: the laptop, the
   cloud or both. Without it a rule counts for the laptop, as today.
5. **One list, two outputs**: the hub writes the table into
   `.claude/settings.json` of each repository by a pull request, and the start
   text of an agent is made from the same table. So text and settings cannot
   contradict each other. Rejected: a rule written by hand into a start text;
   that is how this ban came back.
6. **No start against the list**: before an agent starts, the settings on its
   base branch are compared with the table. When they differ, it does not
   start, and the page names the line that differs.
7. **A repository keeps its own lines**: the hub changes only what stands in the
   table. Any other line of the file stays, and the page shows one that forbids
   what the table allows.
8. **A right covers every program that uses it.** `pkgmgr push`,
   `pkgmgr release` and `pkgmgr branch close` push as well (note of the
   PKGMGR line), so a line on `git push` alone misses them. The table keeps
   the commands of a right together, each bare and with arguments.
9. **"Never" is longer than decision 6 names** (reading of Security 2.0): who
   works on a repository, its keys, webhooks, environments and visibility;
   approving a pull request, automatic merges and the label Trusted; a workflow
   that has secrets; publishing a package or a page; closing a security alert;
   the comments of others and every answer of the hub; writing through a
   connector; a second repository; starting more sessions or schedules.
10. **Allowed on the own branch, with a colleague before the merge**:
    `.claude/`, hooks, `AGENTS.md`, `CLAUDE.md` and lock files with a new
    source. The page marks such a draft. A changed file below
    `.github/workflows/` runs with the secrets of the repository as soon as it
    is pushed, so it is "never" until cloud branches live in a fork.

## Approach

```mermaid
flowchart TD
    subgraph H["🖥️ A · In the hub"]
        H1["🎚️ Table: all, and per repository"] --> H2["📜 Rule list, for the cloud"]
    end
    H2 --> S1
    H2 --> T1
    subgraph O["📤 B · One list, two outputs"]
        S1["📝 Pull request: settings of the repository"]
        T1["🗒️ Start text of the agent"]
    end
    S1 --> C1
    T1 --> C1
    subgraph C["☁️ C · Before each start"]
        C1{"🔎 Settings on the base branch = table?"} -- "yes" --> C2["▶️ Agent starts"]
        C1 -- "no" --> C3["⛔ No start, the page names the line"]
        C2 --> C4{"❓ Right = ask?"}
        C4 -- "yes" --> C5["🃏 Card"]
    end
```

## Acceptance Criteria

### The table

- [ ] The part for cloud agents shows every right with its value for all and for each repository of the list, and says where a value comes
      from.
- [ ] A change needs the passkey, like every rule.
- [ ] What decision 6 names stands there as "never" and cannot be changed.

### What comes out

- [ ] A change opens one pull request per repository it concerns, and a second
      change before the merge updates the same one.
- [ ] Lines of the settings that the table does not know stay byte for byte.
- [ ] Every command of a right gets the same value: `git push` and the three
      commands of pkgmgr that push never differ.
- [ ] The start text names every right with its value and nothing else about
      rights.

### Before a start

- [ ] Settings that forbid what the table allows stop the start, and the page
      names file, line and right.
- [ ] A refused push writes its reason and its source into the package of the
      agent.

### Tests

- Unit:
  - [ ] The value for a repository wins, an empty one takes the value for all,
        and a rule without the new field changes nothing on the laptop.
  - [ ] Settings with foreign lines keep them.
- Integration:
  - [ ] Table, pull request, start text and check agree for a repository of the
        tests, and a ban written by hand stops the start.
- E2E:
  - [ ] The test agent of [442](442-the-cloud-opens-in-three-steps.md) pushes
        its branch without a question and gets a card for a right set to ask.
