# 466 - A Repository Is Watched and the Right Line Is Told

## User Story

As the operator, I want `infinito-nexus/core` watched every ten minutes without an agent
thinking about it, so that a red main, a hotfix or an open comment reaches the line that
owns it at once, and nobody else is disturbed.

Evidence: until this is installed the program `core_watch.py` of EOC does it. Before, the
timer of `kvb-ci-tend` called once per finding (25 calls for one pull request on
2026-12-24), knew one owner per repository, and saw neither red jobs nor conflicts.

## Decisions (operator-confirmed 2026-12-23; do not re-litigate)

1. **Watched permanently, every ten minutes** (order 8774111f269976fc): hotfixes and open
   comments first, the owning line is told at once.

## Decisions of the agent (not confirmed)

1. **`kvb-ci-tend` learns it**, no second watcher: one timer and one registry. Replaced by
   [481](481-the-observer-tells-every-owner.md), which takes over the timer for all
   repositories; the other points stay.
2. **What is watched**: red jobs on the default branch, red jobs on the head of an open
   pull request, open threads and comments of people, conflicts with the default branch,
   reports of a failed run, new issues. Drafts and pull requests with the label for
   blocked ones stay out. A thread and a comment are open until the login that asks
   GitHub wrote last. The lines answer with that login too, so a question the operator
   writes on GitHub themselves is not told apart from an answer. The pull request of a
   stranger is told by its number alone until a line takes it. On the default branch only a run that a push started counts, and
   everywhere only a run of the last 30 hours. The newest 100 pull requests and 100
   threads of each are looked at; more pull requests are named in the journal.
3. **Who is told**: the line set with `tend.py owner`, else the worker of an open task on
   this branch, else the owner of the repository. A task belongs to the repository its
   row names, or that a remote of its folder names. The owner also stands in for a line
   without a running session; the journal says so when nobody took the news. A session that
   crashed and left its file behind counts as running: its news waits in the radio until
   it is resumed, and `tend.py open` shows it. Only Claude Code keeps a list of its
   sessions; on a host without one every line counts as running, and its news waits in
   the radio as well. What `tend.py owner` gives to a line is told
   once more. The register alone named the right line for only five of nine pull requests
   in core on 2026-12-24; a table alone goes stale.
4. **One message per line and look**, most urgent first: default branch, hotfix, open
   comment, report, red job, conflict, issue. The first two are a call, the rest is a post
   that waits for the end of a turn.
5. **Told once, no acknowledgement**: GitHub itself shows when a finding is settled, and
   then it leaves the list. `tend.py open` prints what is still open. Neither the list
   nor a message holds the login of who wrote or waits: the radio keeps its messages
   without a limit, and the line reads on GitHub whom it answers.
6. **The first look takes the present state as known.** Open comments are told, as
   somebody waits for an answer.
7. **No foreign sentences**: a message names kind, number and file or job, each as
   one word of plain signs, never what a comment, a title or a report by a person says.
8. **A run is known by its workflow, never by its name**: core names each run after its
   pull request or its selection, and `core_watch.py`, which compared names, saw none of
   the 35 red jobs of 2026-12-24 05:28 UTC. A run started by hand is outdated only by one
   with the same selection.

## Approach

```mermaid
flowchart TD
    subgraph W["⏱️ 1 · Timer"]
        W1["📡 Ask GitHub, ten minutes after the last look"] --> W2{"🆕 Anything new?"}
        W2 -- "🟢 no" --> W3["😴 Nothing happens"]
    end
    W2 -- "🔔 yes" --> O1
    subgraph O["🧭 2 · Who and how urgent"]
        O1["🙋 Set line, else register, else owner"] --> O2["📋 One list per line, most urgent first"]
        O2 --> O3{"🚑 Main or hotfix?"}
    end
    O3 -- "🔴 yes" --> C1["📞 Call at once"]
    O3 -- "🟢 no" --> C2["✉️ Post at the end of the turn"]
    C1 --> A1
    C2 --> A1
    subgraph A["🛠️ 3 · The line"]
        A1["🔧 Repairs, answers, resolves on GitHub"] --> A2["🧹 The next look drops it from the list"]
    end
    A2 --> W1
```

## Acceptance Criteria

### What Is Seen

- [x] A failed job of the newest run of the default branch is told, one of an older run is not.
- [x] A failed job on the head of an open pull request is told, one of an older commit is not.
- [x] A conflict with the default branch is told once, also while GitHub works it out anew, and leaves the list when it is gone.
- [x] A draft and a pull request with the label for blocked ones cause no message, one of a stranger only its number.

### Who Is Told

- [x] The set line goes before the worker of an open task on the branch in this repository, that worker before the owner of the repository.
- [x] What `tend.py owner` gives to a line goes out once more, also to one that did not live before.
- [x] A task whose row names only its folder counts for each repository that a remote of the clone names.
- [x] Two new findings of one line in one look are one message, the more urgent one first.
- [x] A red default branch and a hotfix are a call; everything else is a post.
- [x] A message holds no word of a comment, no title written by a person, and a file or job only as one word.
- [x] Several new findings of one skill that `tend.py poll` calls are one call that names their number and the command that lists them (since issue 133; before, each fingerprint).

### Start and Failure

- [x] The first look tells open comments and nothing else.
- [x] When GitHub does not answer, nothing counts as gone and the timer's journal says why.
- [x] A line without a running session is covered by the owner of the repository; when nobody is there, the journal says so and the next look tells it again.
- [x] A pass that is killed has already sent what the last one left.
- [x] A sign that some programs take for the end of a line does not stop the watch.
- [ ] `infinito-nexus/core` is registered and `core_watch.py` has stopped, in this order.

### Tests

- Unit:
  - [x] order of the kinds, one message per line, the three ways to a line, the newest run, the first look; each with a counter-check: `tests/test_tend_watch.py`.
- Integration:
  - [x] several rounds of the timer against recorded answers of GitHub, a round without news silent: `tests/test_tend_watch.py`.
- E2E:
  - [x] one look at `infinito-nexus/core` that only prints, compared with `core_watch.py`: the same 81 issues, 18 reports and 11 comments, 35 red jobs more, each on the present head of its pull request, and one conflict less, as a stranger opened that pull request and no line was set for it (2026-12-24 05:28 UTC). At 05:45, with the repaired `core_watch.py`, both named the same 35 red jobs; it named four findings more, all of two pull requests of strangers.
