# 426 - Cloud Starts That Explain Themselves

## User Story

One person approves the start of fifteen cloud agents and gets a red row
after three minutes of silence, because Claude waited for an answer nobody
could see. After this change the start asks no hidden question: it clones each
repository itself, and when something is missing it stops at once and says
what to do. So the second try works, and nobody searches a log.

As the operator, I want a failed cloud start to name its reason in one
sentence, so that I fix it once and go on.

## Decisions (operator-confirmed 2026-12-22, order of message `715e3e97ec2e9b71` through the coordinator; do not re-litigate)

1. **The start clones by itself**: each lane names repository and base
   branch; a small clone lives only as long as the start. Rejected: starting
   from an agent's own clone, which may hold changes that are not on GitHub.
2. **Trust for these clones only**: Claude asks about trust in every new
   folder. The start enters its own clones as trusted and takes the entries
   out again at the end, also after a failure. Rejected: trusting a whole
   folder tree.
3. **Never upload**: when Claude offers to upload the repository, the app is
   not installed there. The start stops and says so; it never answers that
   question.
4. **A failure holds back its repository only**: what stops one start stops
   the next one there, such as a missing app, while the lanes of the other
   repositories still start. Lanes that already have a session are skipped,
   so the same row can run again. Rejected: stopping the whole round, since
   the operator then signs once per repository without the app.
5. **The account as a label**: each log names the account as `account-1`,
   never as an address.

## Decisions of the review (order of the coordinator, 2026-12-23)

1. **One run of a round at a time**: a run holds `round.lock` in the round
   folder until it ends, and a second one is refused, so no lane gets two
   sessions.
2. **Only a session id counts**: an address of claude.ai without one, such as
   its setup page, is no session, and the same row tries that lane again.
3. **Checked before any start**: Claude is found by its path or by its name on
   `PATH`, and a brief that starts with `-` is refused, since Claude would
   read it as an option.
4. **An early end has its own reason**: when Claude ends without a session,
   the reason is its last line, without tokens and addresses, and not the
   time limit.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Two failed rounds"] --> P2{"✅ Causes proven?"}
        P2 -- "🔎 no: read logs and docs" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🚀 A · Start"]
        A1["🛡️ Check every brief first"] --> A2["📥 Clone, trust"]
        A2 --> A3["☁️ claude --cloud, watched"]
        A3 --> A4{"❓ Hidden question?"}
        A4 -- "🔴 yes: stop, name the reason" --> A6
        A4 -- "🟢 no" --> A5["🔗 Session address"]
        A5 --> A6["🧹 Remove trust entries and clones"]
    end
    A6 --> B1{"🧪 Tests green?"}
    B1 -- "🔴 no: fix" --> A1
    B1 -- "🟢 yes" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Start

- [x] A lane with repository and base branch starts from a fresh clone of
      exactly that branch.
- [x] While a lane starts, its clone is trusted; after the round neither a
      clone nor a trust entry is left, also when a lane failed or the row was
      stopped.
- [x] Every other entry of the Claude configuration is unchanged.
- [x] A lane whose log holds a session is skipped and counts as started; an
      address without a session id does not count.
- [x] A second run beside the first is refused and starts nothing.
- [x] A missing program, and a brief that reads as an option, are refused
      before any start.

### Reasons

- [x] The upload question ends the start before its time limit, with the
      sentence that GitHub is not connected to the account or the Claude
      GitHub App is missing on that repository.
- [x] The trust question ends it with the sentence that the folder is not
      trusted.
- [x] A start without a session address after the time limit names the log.
- [x] A start that ends early says so with the last line Claude printed, or
      that it printed nothing.
- [x] After a failed lane no other lane of its repository starts; the lanes
      of the other repositories do.

### Tests

- Unit:
  - [x] `tests/test_cloud_round.py`: clone, trust, clean up, each question,
        skip, stop, a second run, a missing program, an early end, and a start
        that says nothing until its time limit.
- Integration:
  - n/a: the script is one process with fakes for git and claude.
- E2E:
  - [ ] One real round starts through one operator row.
