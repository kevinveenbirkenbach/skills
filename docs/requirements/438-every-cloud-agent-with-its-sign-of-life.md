# 438 - Every Cloud Agent With Its Sign of Life

## User Story

One night 43 agents worked in the cloud, and to learn who still lived somebody
counted their commits by hand. After this change one page lists all of them,
however they were started, and says when each one last gave a sign of life.
Whoever is silent for half an hour turns yellow by itself, and nobody has to
count again.

As the operator, I want one complete list with a sign of life and the use of
each account, so that I notice trouble within half an hour.

## Decisions (operator-confirmed 2026-12-23, answer `7f7d76f226e66fd7` checked by the coordinator; do not re-litigate)

1. **All five parts in the first version**: list with sign of life, messages
   with answers (435), handover (439), emergency stop (440) and use per
   account.
2. **30 minutes of silence are a warning.** This replaces the 45 minutes of
   423.

## Decisions of this document (operator-confirmed 2026-12-23, answer `c00f9b982be2fa6a`; do not re-litigate)

1. **The board of 423 grows**: no second page. The operator finds the cloud
   agents where they already stand.
2. **Complete by the author**: every open pull request of the cloud user (436)
   is an agent, whether a script, a project or a browser started it. The
   rounds of the laptop only add goal, model and owner.
3. **What counts as life**: the newest of status comment, answer and push. A
   finished, handed over or stopped agent is not silent, and one at its limit
   says until when.
4. **Use is measured, never guessed**: each agent reads the used share of its
   account's week in its own session and puts it into its status. The page
   shows the newest one with its age, or "not measured". An account shows
   its short label, never a mail address.
5. **One question to GitHub per run**: the timer of the host asks once for all
   agents. While GitHub is silent the last list stays with its age.
6. **Order of the list**: needs an answer, silent, at the limit, working,
   handed over, done.

## Added on 25 December 2026 from a day of use (operator-confirmed 2026-12-26, answer `a82d638a9dda6a29`; do not re-litigate)

1. **The agent writes its sign of life itself**, about every 20 minutes, so that the 30
   minutes of decision 2 only pass when something is wrong. A loop in the background never
   writes it: it would go on after the agent has stopped.
2. **One line, five things**: time, what is being done, what is handed in, how much is
   finished, and whether something waits for the owner. No weakness, password or person.
3. **The line does not hang on a Claude account.** It goes to the store of the packages
   ([464](464-packages-of-cloud-agents.md)) as well, so it arrives after the laptop has
   changed its account. The newest of all signs counts. This holds only for a store that
   hangs on no account, `nextcloud`, `github` or `gitea`: the store `claude` opens for the
   account that made it alone, so there no sign arrives after the change (issue 94).
4. **Two steps**: yellow after 30 minutes; after 60 the hub calls the coordinator once.
5. **Each agent says whether it can finish alone**, yes or no with the reason.
6. **A read value and an estimate are never mixed.** The use of an account shows the read
   value with its time; an estimate stands beside it and is marked as one. On 25 December
   the estimate was seven points too high.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔎 A · The list"]
        A1["🙋 One question to GitHub: all pull requests of the cloud user"] --> A2["🧾 Read each status comment"]
        A2 --> A3["➕ Add goal, model and owner of the rounds"]
        A3 --> A4{"🧪 Unit green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🖥️ B · The page"]
        B1["💓 Sign of life, warning after 30 minutes"] --> B2["🔋 Use per account with its age"]
        B2 --> B3["✍️ Message, handover, stop"]
        B3 --> B4{"🧪 Browser green at three widths?"}
        B4 -- "🔴 no: fix" --> B1
    end
    B4 -- "🟢 yes" --> CF{"💬 Operator feedback on pictures?"}
    CF -- "✏️ changes" --> B1
    CF -- "👍 fits" --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### The list

- [x] An agent that no script of the laptop started stands on the page with
      topic, repository, state, step, session and account.
- [x] An agent without a sign of life for 30 minutes reads silent and stands
      above the working ones; one that is done, handed over, stopped or at its
      limit never does.
- [x] A broken or forged status comment changes only the row of its own pull
      request, and its text shows as plain text.
- [x] In a repository only a brief names, no pull request but one of the cloud
      user becomes the one of an agent.
- [x] A message below a pull request that the operator's own account opened
      reads as from a shared account and closes no question.
- [x] 60 agents cost one question to GitHub per run, and a second one only for comments that
      changed, as on the first run.
      Evidence: tests/test_cloudstat.py,
      test_sixty_agents_cost_one_question_and_only_changed_comments_a_second_one.

### The accounts

- [x] Each account shows its label, its agents, and the measured share of the
      week with reset time and age, or "not measured".
- [x] One agent alone never puts the others of its account at the limit: its
      share shows with its name until a second one measures within 5 points.
- [x] No mail address stands in a status comment, in the list or on the page.

### The page

- [ ] The operator reaches list, message, handover and stop with the keyboard
      alone, and nothing scrolls sideways at 1920, 1366 and 390 pixels.
- [x] A warning is a word and a sign, not a colour alone.
- [x] A repository whose rule is missing (436) is named above the list.

### Added on 25 December

- [ ] With the agent stopped and its background programs running, no new sign appears.
- [ ] After a change of the Claude account on the laptop the next sign of a running agent
      shows on the page.
- [x] A line with a mail address, or with a hit of the leak check, is held and its place is
      named without the value.
      Evidence: tests/test_cloud_agent.py,
      test_a_step_with_a_mail_address_is_held_and_only_its_place_is_named and
      test_a_key_never_reaches_a_comment.
- [x] After 60 minutes of silence the coordinator is called once, and not again before a new
      sign.
      Evidence: cloud_agents.py tell_coordinator; tests/test_cloud_agents.py,
      test_an_hour_of_silence_calls_the_coordinator_once_and_again_only_after_a_new_sign.
- [ ] A read share of an account shows its time, an estimate the word "estimated".

### Tests

- Unit:
  - [x] States and order, silence, hostile status comments, agents without a
        round, accounts with old, missing and new measurements.
- Integration:
  - [x] The timer writes the list, the hub serves it, also with GitHub silent.
- E2E:
  - [x] The page in Chromium at three widths, light and dark, with 60 agents.
