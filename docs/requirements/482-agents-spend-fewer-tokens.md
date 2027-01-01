# 482 - Agents Spend Fewer Tokens

## User Story

As the operator, I want the agents to measure what they spend, to give repeated steps to
scripts and to end a conversation before it grows expensive, so that the same work costs
fewer tokens.

Evidence: 15 sessions over 48 hours, measured on 26 December 2026. Reading the old
conversation again was 49 to 72 % of the cost, the answers 4 to 11 %. A conversation held
300,000 tokens on average. Most sessions are cheapest when compacted at about 280,000.

## Decisions (operator-confirmed 2026-12-26, answer `e7d082ca84f3b300` checked by EOC; do not re-litigate)

1. **Compact at 280,000 tokens.** This replaces the 300,000 of `kvb-skill-silence`.
2. **Release audits and reviews of public projects may run in the cloud.** An agent on the
   laptop reads every result. Private projects and weaknesses that are not repaired stay on
   the laptop.
3. **Simple cloud work runs on Sonnet 5.6**: tests that follow a change, texts, tidying.
   Opus 5.6 plans and checks. An exception to the table of [479](479-one-table-of-models.md).
4. **A cloud agent starts fresh from its saved state after every large task**
   ([464](464-packages-of-cloud-agents.md)). Reuse stays for small follow-up tasks, 25 agents
   at most.
5. **Scripts in daily use without a skill become part of one**, together with the
   requirements that exist.

## Decisions of the agent (operator-confirmed 2026-12-26, answer `a82d638a9dda6a29`; do not re-litigate)

1. **One measuring program.** `token_report.py` of EOC and `context.py` of
   `kvb-skill-silence` become one: cost by kind, repeated calls, cheapest size, scripts
   without a skill. It starts no model and prints no text of a conversation.
2. **Each script goes to the skill whose field it is, as one copy**:

   | Work | Today | Skill |
   | --- | --- | --- |
   | What changed since my last look | `look.py`, `loop_state.py`, `jobs.py`, `counts.py` | `kvb-org-matrix` |
   | Wait for a run and name its red tests | `wait_run.py`, `run-wait-red-v1.py`, `run_proof.py`, `watch_run.py`, `ci_tick.py`, `reds.py` | `kvb-ci-observe` |
   | Check, format and stage a change | `stage.sh`, `staged_check.py` | `kvb-code-clean` |
   | Commit, push, open, answer, merge | the scripts for operator rows | a `pkgmgr` command each, called by `kvb-git-push`, `kvb-git-pr-create`, `kvb-git-pr-merge` (see below) |
   | Packages of cloud agents | `package_calls.py`, `packages.py`, `acts_by_itself.sh` | the skill of 464 |

3. **A wake needs content.** The radio wakes a session only for a call that it has not read
   under any of its names; a post never wakes.
4. **A refusal comes before the wait.** `queue.py hold` refuses at once what the program
   behind it would refuse after the wait: `review.py run` without a task, or inside a second
   hold.
5. **Short lists by default.** `review.py plan` prints counts, and names only when asked.
6. **The limit is checked where it counts.** A project's local settings outrank the user's
   settings, so a check compares the value a session really has with the wanted one and
   names the file that wins. It changes no settings.
7. **What comes back after a compaction gets shorter.** Each skill text keeps the 600 words
   of `kvb-skill-silence`; its arguments of an earlier call do not count as a new order.
8. **An audit starts only when the change stands still**: the merge gate and the check for
   copied code are green first.

## Added on 30 December 2026 (issue 93)

1. **A step an operator can run without an agent is a `pkgmgr` command**, not a script in a
   skill: staging a change, committing, pushing, and opening, answering and merging a pull
   request. Its code and its tests stand in package-manager, as the scope rule in
   [AGENTS.md](../../AGENTS.md) says. The skill only calls it and holds what an agent has to
   heed. This replaces decision 2 of the agent for these steps; the other rows of its table
   stay.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📏 A · Measure"]
        A1["🧮 One program"] --> A2["📓 Numbers of a week as the start"]
        A2 --> A3{"🧪 Same sums as both old programs?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🧰 B · Scripts"]
        B1["📦 One script per work, in its skill"] --> B2{"🧪 Same result as the old ones?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> B3["🔕 Wakes, refusals, short lists"]
    end
    B3 --> C1
    subgraph C["📉 C · Compare"]
        C1["🧮 Numbers of the next week"] --> C2{"💬 Operator feedback?"}
        C2 -- "✏️ changes" --> B1
    end
    C2 -- "👍 fits" --> D1["🏁 Old scripts go"]
```

## Acceptance Criteria

### Measure

- [x] One command shows for a session the cost by kind, its repeated calls and its cheapest
      size to compact at.
      Proof: `context.py --session`, `test_spend.py`.
- [x] Its output holds no word of a conversation, proven with a record that holds a marker.
      Proof: `test_no_word_of_the_conversation_is_printed`.
- [x] A session whose limit differs from the wanted one is named with the file that sets it.
      Proof: `test_the_session_is_named_with_the_file_that_wins`.

### Scripts

- [ ] Every work of the table has one script in one skill, or one `pkgmgr` command that a
      skill calls, and no skill or agent text names an old one.
- [ ] No skill holds a script that stages, commits, pushes, or opens, answers or merges a
      pull request.
- [ ] A second look without a change prints one line.
- [ ] The waiting script ends with the names of the red tests, or with one line when all is
      green.
- [ ] A script that writes to GitHub runs only from an operator row, as before.

### Quiet

- [x] A session with two names that read a call under one of them is not woken for it again.
      Proof: `test_a_call_read_under_one_name_wakes_the_session_under_none_of_its_others`.
- [x] A post wakes nobody.
- [x] `queue.py hold` refuses a call that cannot run in under two seconds, before it takes a
      place.
      Proof: `kvb_org_queue/test_hold_review.py`,
      `test_a_review_that_would_refuse_behind_the_wait_is_refused_before_it`.

### Cloud

- [ ] A cloud agent that starts from a saved state names the next step of the old one without
      a question.
- [ ] A task on Sonnet 5.6 carries the name of the agent on Opus 5.6 that checked it.
- [ ] No audit or review of a private project starts in the cloud.

### Result

- [ ] The mean cost of a step over a week is lower than in the week before, both numbers
      from the same program.

### Tests

- Unit:
  - [x] Cost by kind from a made-up record; the cheapest size for three courses of a
        conversation; the file that wins among user, project and local settings.
        Proof: `test_spend.py`.
- Integration:
  - [ ] Two looks at one state, then one after a change.
  - [x] A call to a session with two names, read under one.
        Proof: `test_radio_wake.py`.
- E2E: n/a: no page changes.
