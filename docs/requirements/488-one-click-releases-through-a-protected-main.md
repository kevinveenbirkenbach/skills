# 488 - One Click Releases Through a Protected Main

## User Story

Since the main branches take only pull requests, a release ends half done: the tag is out, but
the commit it stands on still waits for a pull request of its own, and a wrong kind of merge
leaves the tag outside of main for good. Somebody has to know that and do the rest by hand.
After this change one click takes a checked release through all its steps, and the first step
that fails stops the others.

As the operator, I want to sign a release once and find it merged, tagged and published, so
that a protected main branch costs me no second round.

As a line that prepares a release, I want to read which step stopped and why, so that I repair
that one and nothing runs twice.

As a user of the software, I want every tag to stand on main and on exactly the code that was
audited, so that I know what I install.

## What Exists and What Is Missing

| Part | Where | State |
| --- | --- | --- |
| Audit of the range, message, signed row, proof of the tag | `kvb-release-cut`, [076](076-release-cut.md) | there |
| Cutting the release | `pkgmgr release` of package-manager | there, for a main that takes direct uploads |
| What happens on a protected main | `kvb-release-cut/limits.md` | the tag goes out first; the rest is done by hand |
| Gate before a merge | `merge_gate.py`, [214](214-pr-merge-gate.md) | there |
| Who may merge into main | [436](436-cloud-agents-reach-main-only-through-a-pull-request.md) | there for a release by hand: 0.4.0 came in by a pull request, the operator pushed its tag |
| Findings already judged | [492](492-a-judged-finding-stays-judged.md) | proposed |
| Merge before the tag, publishing, a stop between the steps | nowhere | **this document** |

## Decisions (from the task, 2026-12-27)

The tool is one of seven picked with the signed answer `dd9a303fda38db6f`, as the task says.

1. **One click**: "audit, merge, tag, release, also on a protected main branch".
2. **The click stays**, and "each step stops the rest when it fails".

## Decisions of the agent (not confirmed)

1. **It extends 076, no second release tool.** What a person could run without an agent goes
   into `pkgmgr`, as `AGENTS.md` asks: a way of `pkgmgr release` through a pull request. The
   skill keeps the audit, the message and the card.
2. **The audit comes before the card.** Without a green attestation for the exact tree there
   is no card. A click never stands in for an audit.
3. **The release commit goes in first, the tag follows.** The commit with changelog and
   version lies on a branch `chore/release-<version>` on top of the audited tree, comes into
   main by a pull request, and only then gets the tag.
4. **The tag stands on the release commit, not on the merge.** Tree, parent and message of
   that commit stand on the card. The merge commit does not exist at the click and can hold
   what others merged meanwhile, unaudited. `newest_tag()` in `cut.py` counts only tags on the
   first line of main, so it has to learn a tag that came in by a merge; else every later audit
   starts too early. Open question: the release commit or the merge commit?
5. **Only a true merge.** Where a repository allows nothing but squash or rebase, the commit
   would never reach main, so the card is refused with this reason.
6. **One program does all steps.** Rows chained with `operator.py add --after` do not stop
   each other: the next one becomes free as soon as the one before is no longer open, and a
   failed one is not open (`gate_state` in `operator.py`, tried on 27 December 2026).
7. **Each step is proven by reading the server** before the next begins, never by the exit
   code of a program: 076 saw a release end with 0 and no tag.
8. **It waits for GitHub without a place** ([469](469-a-waiting-row-frees-its-place.md)) while
   the checks of the pull request run, and asks the merge gate right before the merge.
   Twelve hours after the click no further step begins.
9. **Main may move meanwhile.** Without a conflict the merge goes on: the tag holds only the
   audited tree, and the next audit reads what others brought. With a conflict, or where the
   rules of main ask for a current branch, it stops.
10. **A new try goes on where the last one stopped**, with a new click. A tag that is out is
   never moved and never deleted; the card says what is missing after it.
11. **Publishing** is done by the workflow of the tag where the repository has one; then the
    step only waits and checks. Else the step creates it from the tag.
12. **A repository without pull requests keeps the row of 076.** The announcement stays with
    `kvb-release`.

## Alone and With a Click

| Alone | Only with a signed click | Never |
| --- | --- | --- |
| audit, message, version, card, reading the server, waiting | commit, upload and pull request of the release, merge, tag, publishing | go on after a red step, move or delete a tag, change a rule of the repository, mark a finding as accepted |

## Approach

```mermaid
flowchart TD
    subgraph A["🛡️ A · Without a click"]
        A1["🔎 Audit of the range"] --> A2{"🧪 Green for this tree?"}
        A2 -- "🔴 no: repair" --> A1
        A2 -- "🟢 yes" --> A3["🃏 Card: version, message, tree, steps"]
    end
    A3 --> B0["🔑 One click"]
    subgraph B["🏷️ B · Each step proven on the server"]
        B0 --> B1["📤 Release commit as pull request"]
        B1 --> B2{"🚦 Merge gate green, no conflict, in time?"}
        B2 -- "yes" --> B3["🔀 Merge"]
        B3 --> B4{"📍 Main holds the commit?"}
        B4 -- "yes" --> B5["🏷️ Tag on this commit"]
        B5 --> B6{"📍 Server shows the tag?"}
        B6 -- "yes" --> B7["📦 Publish"]
        B7 --> B8{"📍 Page and files there?"}
    end
    B2 -- "no" --> S["⛔ Stop: names step and reason, nothing after it runs"]
    B4 -- "no" --> S
    B6 -- "no" --> S
    B8 -- "no" --> S
    B8 -- "yes" --> D["🏁 Released; offer kvb-release"]
```

## Acceptance Criteria

### The Way

- [ ] On a server whose main refuses direct uploads one signature leads to a merged pull
      request, a tag and a published release with the message of the card, in this order.
- [ ] The tag names the release commit, `git merge-base --is-ancestor <tag> <main>` ends with
      0, and the parent of the commit holds the audited tree.
- [ ] The audit of the next release starts at this tag.
- [ ] The rules and settings of the repository are the same before and after.

### Stops

- [ ] A fault planted in each step (gate, merge, tag, publishing) leaves every later step
      undone, and the card names the step and its reason.
- [ ] A red check, an open thread or a changed head leads to no merge and no tag.
- [ ] A main that moved without a conflict is merged and the tag keeps its commit; one with a
      conflict leads to no merge and no tag.
- [ ] A gate that turns green later than twelve hours after the click leads to no merge, no tag
      and no publishing.
- [ ] A second try does only the steps that are missing; a tag that is out keeps its commit.
- [ ] A merge command that ends with 0 without merging counts as failed.

### Before the Card

- [ ] Without a green attestation for the tree no card is made, and the missing part is named.
- [ ] A repository that allows only squash or rebase gets no card, with that reason.

### Tests

- Unit: each step with its proof and a counter-check; where a second try goes on.
- Integration: a local bare repository whose hook refuses direct uploads to main, with a
  stand-in for GitHub: whole way, one planted fault per step, a main that moved.
- E2E: one release of a small repository of our own, signed on the card.
