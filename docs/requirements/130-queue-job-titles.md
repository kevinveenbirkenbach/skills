# 130 - Queue Jobs Carry the Agent's Task Title

## User Story

As the operator, I want each queue job card to show the same title the
agent's Claude shows for its background task, so that I find the card at
a glance and can filter by it.

## Decisions (operator-confirmed 2026-11-29; do not re-litigate)

1. **Hook records, queue picks up**: the pre-Bash hook that already sees
   every agent Bash call stores the call's `description` keyed by session
   and exact command, short-lived and bounded (061); `queue.py hold` looks
   up its own command line there when it enqueues and saves the text as
   the job's `title`. Agents call queue.py as before; a job started by
   hand has no title and shows its command. Rejected: a `--title` flag
   agents must remember; a hook that rewrites commands.
2. **Headline**: the title is the card headline above the command, which
   stays below in smaller type, on Queue cards, queue jobs in the Tasks
   board and list, the queue head popup (115) and Match command cards.
   Rejected: title only as a tooltip.
3. **Searchable**: the Tasks search matches the title as plain text, and
   the 128 syntax offers `title:`.
4. **Safety**: the title is display text only, length-capped and stripped
   of control characters; it never reaches a shell or a signed relay.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🏷️ A · Titles"]
        A1["🪝 Hook stores description per session and command"] --> A2["📥 queue.py saves the title"]
        A2 --> A3["🃏 Headline and search in the hub"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Capture

- [x] A Bash call with description `Queue full tests/lint` that runs
      `queue.py hold ... -- make test` yields a job whose `title` is that
      text.
- [x] A hand-started `queue.py hold` has no title; another session's
      description is never attached to it.
- [x] Stored descriptions expire after 10 minutes and the store stays
      under its bound.
- [x] Two calls of one session in two worktrees (`cd /wt1 && queue.py
      hold ...`, `cd /wt2 && ...`) title each job with its own
      description: the hook keeps the directory each hold starts in (the
      payload's `cwd` moved by `cd`), the hold matches its own directory
      and claims the oldest match first thing, so one call titles one job;
      the same command sent twice titles its jobs in order.
- [x] `~`, `$VAR` and `${VAR}` words match as the shell expands them;
      globs and substitutions stay untitled; a call the hook refuses keeps
      no title.
- [x] Fillers that render blank (U+115F, U+1160, U+3164, U+FFA0, U+2800)
      are stripped; a description without a letter or digit gives no
      title.

### Hub

- [x] A queue card shows the title as headline and the command below.
- [x] The headline and command on Queue cards and in the Tasks board and
      list go through revealed(), so a bidi or zero-width character in a
      command shows as a marker next to the signed Start now (073).
- [ ] Typing `stacked card` in the Tasks search finds the job by its
      title; `title:lint` matches it in the 128 syntax.

### Tests

- Unit:
  - [x] Hook store and lookup, expiry, sanitising (python); headline and
        search (node).
- Integration:
  - [x] A stub hook event followed by `queue.py hold` in an isolated root
        records the title.
- E2E:
  - [ ] A Queue spec with a titled fixture job checks headline and
        search.
