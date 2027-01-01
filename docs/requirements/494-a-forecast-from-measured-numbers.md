# 494 - A Forecast From Measured Numbers

Proposal of 27 December 2026, with the answers of the owner to its questions. The part in the hub
is not built.

## User Story

Today somebody guesses in the evening how many cloud agents still fit into the week, and such
a guess was already too high. After this change a small program says it from what was measured:
how long a task takes, what it costs and when the budget is used up. Each number comes with a range and its age, and the range learns from every miss.

As the operator, I want a forecast of time, cost and budget from measured numbers, so that I
can plan a week and use its budget up to a goal without running into the wall.

## Decisions (from the task, 2026-12-27)

1. **Three questions**: "one task: minutes and percent of the budget"; "a list: when it ends
   with N places, and how full the budget is then"; "backwards: how many of the planned tasks
   fit until the budget stands at a goal, for example 96 percent, with a range of 94 to 98,
   and when other use of the same budget has to stop".
2. **Every answer is a middle value and a range**: "a range that holds 90 of 100 cases".
3. **Deterministic**: "the same input gives the same answer, byte for byte. Draws use a fixed
   seed. No model is asked."
4. **Only the standard library**: "Plain Python of the standard library."
5. **Few cases**: "fall back to the wider kind and say so. Fewer than five in all: say 'not
   enough data' in place of a number."
6. **Measured and estimated**: "A measured value and an estimate are never mixed; each number
   says which one it is and how old it is."
7. **It learns**: "after each finished task and each reading the error of the last forecast is
   stored, and the document says how the range follows from that error."
8. **No person**: "No name of an account, no address, no login: the budget has a label its
   owner picks."
9. **Numbers to start with**: percent of a weekly budget per finished cloud task, per kind the
   middle, the half around it and how many tasks were counted. The numbers themselves stay on
   the operator's computer, see answer 8.

## Decisions of the operator by card (2026-12-27)

Decision 9fa5894700d872be, as the coordinator, an agent, passed it on: every option of the card
was picked.

1. **Plan with it**: how many tasks still fit into the week; the date of a release, always as a
   range, and "not enough measured releases yet" as long as that is true; the operator's own
   next clicks.
2. **Show it**: on the board at each task, beside the use of each account, on each card, and as
   a plan of the day in the hub.
3. **Warn**: an account runs empty before its refill, a release moves out of its old range, a
   task takes longer than 9 of 10 of its kind, work waits only for a click of the operator. One
   note per cause, no question.
4. **Look ahead** to the end of the week of the account.

## Answers of the owner (as the task of 28 December 2026 passes them on)

The task names no decision number, so none stands here.

1. **The numbers to start with count only when the input names them**, for the budget they were
   measured on.
2. **How many tasks start before the goal**: the middle count, as long as it goes above the upper
   end of the goal in at most 5 of 100 cases, else fewer. The answer names this count beside the
   range. "One task fewer" is read as: fewer until it holds.
3. **It warns, it holds no start**, at least until 100 errors are stored. The brake of
   [480](480-the-board-steers-all-work.md) keeps to the read value.
4. **When other use has to stop**, the lines on the laptop get one message an hour before, and the
   operator decides.
5. **After a change of the model** the tasks of the old one count for a kind until five of the new
   one have finished.
6. **Four kinds**: build, join, read, small.
7. **The program stays in the skill**, beside `estimate.py`.
8. **Shares of single people stay on their own computer.** The repository holds no measured share.
   The numbers to start with stand in the input, which never leaves the computer; tests and
   examples use made-up ones.

## Decisions of the agent (not confirmed)

1. **It extends `kvb-org-queue-estimate`**: `forecast.py` stands beside `estimate.py`, as both
   say what open work will take. Rejected: a skill of its own, since the list of skills has no
   word left (`scripts/budget.py`: 1500 of 1500).
2. **One program calculates, the hub displays.** The use of each account
   ([484](484-the-hub-reads-the-use-of-each-account.md)), the planning page
   ([495](495-one-planning-page-with-clear-charts.md)), the marker of
   [069](069-account-usage-bar.md) decision 5 and the forecast and brake of
   [480](480-the-board-steers-all-work.md) decisions 10 and 11 take it from here. Rejected: a
   second calculation in the page. Source: the coordinator, an agent, on 27 December.
3. **The wait in the queue of the laptop is not calculated again**: `queue.py list` of
   `kvb-org-queue` says it already. This program knows places, not free memory.
4. **What counts as a case**: the kind in the same repository, else the kind, else the wider
   kind (`build.role` goes to `build`), else all kinds; the first step with five cases wins. On
   each step own cases go before the numbers to start with, and the two are never mixed.
5. **How the range is made**: from 19 cases on it goes from rank 5 to rank 95 of 100. Below
   that the outer cases cannot hold 90 of 100, and Student's t gives the range.
6. **Percent of a task**: from the tokens of the tasks and the rises between two readings the
   program finds percent per token and the other use per hour (least squares, from five
   stretches between readings on). Rejected: a percentage per task typed in by hand.
7. **Two errors are shared by a whole list**: how well the cases tell the middle of a kind, and
   how well the readings tell both rates. In a trial with 120 made-up lists the ranges of end,
   cost and budget at the end held 82 to 96 of 100 results, the end after 25 known tasks least;
   without the two errors only 68 to 85. The level now held 62 to 78, for a reading is a whole
   point and its range leaves that out.
8. **Every number names its cases**: how many finished tasks, which ones, and the newest with
   its date, so that nobody wonders why an answer changed. Source: the coordinator.
9. **The numbers to start with stand in the input** as `budget.start`, with their name and date, so
   whoever writes the input keeps them. Rejected: a second file on the computer, which the program
   would have to find.
10. **The start of a task costs more than its rest**: in its first 25 minutes it reads the
    repository. The program learns the share of the start from the
    readings and takes an even use as long as they cannot tell the two apart.
11. **The date of a release** is the end of its last planned task and, behind it, the time the
    measured releases took from there until they came out. Five measured releases are enough.
12. **The old range of a release** is the one on record in the input. It stays there until the
    forecast has left it; `learn` then writes the new one.
13. **A budget is a note when the middle forecast is used up before the refill.** Rejected: a note
    for a chance of 5 in 100, which would come nearly every week.
14. **A task that starts behind the refill does not fit into this week**, whatever room the next
    one has. **A task that works already** counts in the level in any case; only waiting ones are
    asked whether they fit.
15. **It is a script of the skill, no command of `pkgmgr`**, although `AGENTS.md` sends logic an
    operator can run without an agent there. Confirmed by answer 7.
16. **What the program cannot know it says**: `forecast.md` of the skill has the list. The
    largest: a list that uses up its budget has to wait for the refill, and the end it names
    leaves that wait out.

## How the range follows from the error

1. When a task has finished, the program makes the forecast again that stood when the task
   started, from nothing newer. The same for each reading, from the reading before, once every
   task that ran until then has ended.
2. The **score** is how far the result lay from the middle, divided by how far the range
   reached on that side. At 1 the result lay on the edge, above 1 outside. A reading is a whole
   number, so a miss within one point is none. A miss of a range without width has no score.
3. The **factor** is the score that 90 of 100 of the last 100 errors do not exceed, the next
   one counted as a miss. Nine errors are the fewest that can say so; until then it is 1. It
   never falls below 1.
4. Both sides of the next range grow by the factor. Example: nine errors, the largest with a
   score of 2, make the next range twice as wide. When it has left the last 100, the range is
   narrow again.
5. Minutes, tokens and the level of the budget each have a factor of their own.

## Where the forecast shows

| Place | What it shows | Question |
| ----- | ------------- | -------- |
| Task on the board, card that waits | start, end and percent of the budget, each with its range | list |
| Task on the board, card that runs | when it ends, with its range, and its measured start | list |
| Card that is done | the result beside the forecast that stood at its start | stored error |
| Account | the read value with its time; beside it, marked "estimated", the level now, when it is used up, and the level at the refill | list |
| Head of the column Remote | the next 24 hours: how many tasks are done, how full the budget is then, when the list ends | list |
| Plan of the day in the hub | the tasks in the order of their starts, the releases with their dates, and the operator's next clicks, the open ones first | list |
| Field "goal" at the account | how many waiting tasks fit until the goal, and when other use has to stop | goal |
| Notes in the hub | one per cause, see below | list |

1. **A number never stands alone**: range, age and the word measured or estimated are part of
   it. A click opens the finished tasks it comes from.
2. **"Not enough data" is an answer** and shows as these words, never as 0 and never as an
   empty place.
3. **The board draws it by itself**: the hub writes the input from the state it has and runs
   the program after every start, every end and every change of a package, without a session and
   without a click. A timer does the same when an event got lost.
4. **A note is shown once per cause.** The program names a cause with the same words as long as
   it lasts; the hub shows a cause it has not shown yet and takes the note away when the cause is
   gone. A note never asks a question.
5. **The hub gives a label, never an account**: which label belongs to which account stays in
   `accounts.json` ([028](028-resources-accounts.md) decision 1).

| Note | When it comes |
| ---- | ------------- |
| Budget | the middle forecast reaches 100 percent before the refill |
| Release | the middle date has left the range on record |
| Task | it has run longer than 90 of 100 finished tasks of its kind |
| Click | work waits only for a click of the operator |

Charts of the plan are not part of this requirement.

## Approach

```mermaid
flowchart TD
    subgraph S["📚 0 · What is measured"]
        S1["🏁 Finished tasks: kind, repository, minutes, tokens"]
        S2["🔋 Readings of the budget: time, percent, refill"]
        S3["🗂️ Plan: kinds, order, places, releases, clicks"]
    end
    S1 --> A1
    S2 --> A1
    S3 --> A1
    subgraph A["🧮 A · The program"]
        A1["🔎 Check the input"] --> A2["📏 Cases of the kind, wider when few"]
        A2 --> A3["🎲 2001 courses with a fixed seed"]
        A3 --> A4{"🧪 Results by hand and the past right?"}
        A4 -- "🔴 no: fix" --> A2
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["📓 B · Learning"]
        B1["🎯 Compare each result with its forecast"] --> B2["↔️ Widen the next range by the factor"] --> B3["📌 Put the range of a release on record"]
    end
    B3 --> C1
    subgraph C["🖥️ C · The hub"]
        C1["🔔 Start, end or change of a package, else the timer"] --> C2["🧾 Card, account, plan of the day, notes"]
        C2 --> C3{"🧪 Browser green at three widths?"}
        C3 -- "🔴 no: fix" --> C1
    end
    C3 -- "🟢 yes" --> D1["🔀 Review of the pull request"]
```

## Acceptance Criteria

The names are tests of `tests/test_forecast*.py`; its lists are made up and their results worked
out by hand.

### One task

- [x] 19 tasks of 1 to 19 minutes give 10 minutes and the range 1 to 19
      (`test_nineteen_cases_reach_from_the_first_to_the_last`); five tasks get the range of
      Student's t (`test_five_cases_reach_as_far_as_students_t`).
- [x] A task costs 2 percent when an hour with one raises the budget by 3 percent and an hour
      without one by 1 (`test_a_task_costs_what_the_readings_leave_after_the_other_use`).
- [x] A kind with four cases takes all kinds and names both numbers
      (`test_a_kind_with_four_cases_takes_all_kinds_and_says_so`).
- [x] Four cases in all give "not enough data" (`test_four_cases_in_all_are_not_enough`).
- [x] Four tasks of a new model count beside the old ones of their kind, five replace them
      (`test_five_tasks_of_the_new_model_replace_the_old_ones_of_their_kind`).
- [x] The numbers to start with come from the input alone, and one that breaks a rule is refused
      by its place
      (`test_start_numbers_keep_their_middle_and_quarters_and_carry_their_name_and_age`,
      `test_an_input_that_breaks_a_rule_is_refused_by_its_place`).
- [x] A new finished task that moves a number shows in the list of its cases
      (`test_a_new_task_that_moves_the_number_shows_in_its_basis`).

### A list

- [x] Six tasks of an hour on two places end after three hours, and the budget goes from 40 to
      55 percent (`test_six_tasks_on_two_places_end_after_three_hours`).
- [x] At 94 percent and 5 percent an hour the budget is used up after 72 minutes
      (`test_the_budget_is_used_up_after_six_percent_at_five_an_hour`).
- [x] Behind a refill the count starts at zero
      (`test_behind_the_refill_the_count_starts_at_zero`).
- [x] Ten new tasks of 0.7 percent use 4 of their 7 percent in 25 minutes when the finished ones
      did so (`test_ten_new_tasks_use_four_of_their_seven_percent_in_25_minutes`), and an even
      use stays even (`test_the_same_tasks_with_an_even_use_have_no_start`).
- [x] The level at the refill counts all other use until then
      (`test_until_the_refill_all_other_use_counts`).

### Releases, clicks and notes

- [x] A release comes out as long after its last task as the measured ones
      (`test_a_release_comes_out_as_long_after_its_last_task_as_the_others`); four measured ones
      are not enough (`test_four_measured_releases_are_not_enough`).
- [x] The next clicks are the open ones, then the ends of the tasks that need one, in their order
      (`test_the_next_clicks_are_the_open_ones_and_then_the_ends_in_their_order`).
- [x] Each of the four causes makes one note, and a calm plan none (`TestNotes`); the cause keeps
      its words ten minutes later
      (`test_a_budget_that_ends_before_its_refill_is_one_note_with_the_same_cause_later`).
- [x] A release is never forecast to come out before now
      (`test_a_ready_release_that_takes_longer_than_all_others_comes_out_from_now_on`), and a cause
      keeps its words when more tasks are known
      (`test_a_cause_keeps_its_words_when_more_is_known`).
- [x] A release that leaves its range is a note until `learn` has put the new range on record
      (`test_learn_puts_the_range_of_a_release_on_record_until_it_leaves_it`).

### Backwards

- [x] From 80 percent six of seven tasks fit below 96, five below 94 and seven below 98
      (`test_six_of_seven_tasks_fit_beside_the_other_use`).
- [x] All seven fit when the other use stops after two hours
      (`test_the_other_use_stops_after_two_hours_so_that_seven_fit`).
- [x] A task that starts behind the refill does not fit
      (`test_a_task_that_starts_behind_the_refill_does_not_fit`), and one that works already
      counts in the level (`test_running_tasks_that_pass_the_goal_show_in_the_level_behind_them`).
- [x] As many tasks start as leave at most 5 of 100 cases above the upper end of the goal
      (`test_as_many_start_as_leave_five_of_100_cases_above_the_goal`).
- [x] When not all of them fit even without other use, the answer says so and names no time
      (`test_tasks_that_do_not_fit_even_alone_give_no_time_to_stop`).

### Learning

- [x] The first half of a made-up list of 105 tasks foretells the second: at least 80 percent
      of its results lie in their ranges (`test_the_first_half_foretells_the_second`), and so
      do the end and the budget at the end
      (`test_the_first_half_foretells_the_end_and_the_budget`).
- [x] An error knows nothing newer than its forecast
      (`test_every_error_knows_only_what_came_before_it`,
      `test_a_level_waits_until_the_tasks_behind_it_are_known`).
- [x] `learn` stores nothing over a file somebody else has changed meanwhile
      (`test_learn_keeps_what_somebody_else_wrote_meanwhile`).
- [x] Nine errors with a largest score of 2 make the range twice as wide, eight change nothing
      (`test_nine_errors_widen_the_range_by_the_largest`).
- [x] A second `learn` stores nothing twice
      (`test_learn_stores_each_error_once_and_keeps_the_mode_of_the_file`).

### Honest

- [x] The same input gives the same bytes, also with its tasks and readings in another order
      (`test_the_same_input_gives_the_same_bytes_in_any_order`).
- [x] Every number of the three answers says measured or estimated, and its age
      (`test_every_number_says_what_it_is_and_how_old`).
- [x] An input with a mail address is refused by its place, without the value
      (`test_an_input_that_breaks_a_rule_is_refused_by_its_place`).

### On the board

- [ ] With the hub running, no session and no click, a package that changes to done changes the
      forecast on an open board; the test writes the package and reads the page.
- [ ] The same after the start of a task and after a new reading.
- [ ] With the event left out, the timer brings the page to the same answer.
- [ ] Two boards open at once show the same numbers, and the program ran once per change.
- [ ] A waiting card shows minutes and percent with their ranges, a running one its end, a done
      one its result beside its forecast.
- [ ] The head of the column Remote shows the next 24 hours: tasks done, budget, end of the
      list.
- [ ] The plan of the day shows the tasks in the order of their starts, each release with a range
      or "not enough measured releases yet", and the next clicks.
- [ ] Each of the four causes shows as one note without a question; the same cause does not show
      a second time after a reload, and its note goes when the cause is gone.
- [ ] An hour before other use has to stop each line on the laptop gets one message, and none a
      second time for the same goal.
- [ ] An account shows the read value with its time and the estimate with the word "estimated",
      each as a text of its own.
- [ ] "Not enough data" shows as these words on card, account and head.
- [ ] No page, input or output of the forecast holds a mail address, proven with an account that
      has one.
- [ ] No file of the hub calculates a forecast of the budget by itself, the marker of 069
      included.

### Tests

- Unit:
  - [x] `tests/test_forecast.py`, `tests/test_forecast_items.py`: the three answers, releases,
        clicks and notes by hand, few cases, the numbers to start with, the start of a task, the
        factor.
- Integration:
  - [x] `tests/test_forecast.py`: the past against the forecast.
  - [x] `tests/test_forecast_command.py`: the command with a JSON file, refusals, `learn` on a
        file of its own.
  - [ ] The hub writes the input from packages, readings and register, and serves the answer.
- E2E:
  - [ ] Card, account, next 24 hours, plan of the day, notes and goal in Chromium at 1920, 1366
        and 390 pixels, with the keyboard alone.
