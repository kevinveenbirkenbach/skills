# 453 - Large Packages of the Agents Stand in OpenProject

## User Story

The agents keep their tasks in a register with roles (RASCI) and measurable
results. On 2026-12-23 it held 725 tasks, 612 of them open and 553 of those
without anybody who answers for them. OpenProject, where people plan their work,
knew nothing of any of them.

As the operator, I want every task to name its roles and every large package of
an agent to stand in OpenProject, so that I see the work of people and agents in
one place and can plan with it.

## Decisions (operator-confirmed 2026-12-23; do not re-litigate)

1. **The register is filled**: every task names who does it and the one party
   that answers for it.
2. **Agents put their work packages into OpenProject**, as far as they are large
   enough for it.
3. **Yes, and the rules steer it**, so that it can be whitelisted or not (answer
   `b9311c05a31406ed`). This replaces the signature for each package of
   decision 6 of [415](415-strategy-database-and-openproject-mapping.md) where
   a rule allows it.

The first two stand in the chat, the third is a signed answer.

## Decisions of the agent (not confirmed)

1. **The register fills the two letters itself.** Whoever is set as worker gets
   R and A where nobody holds them, the A moves instead of standing twice, and
   `set` names every gap at once. Before, only a claim filled them, and a task
   entered by `set` stayed empty.
2. **Large is what the estimate says**: complexity 8 or more on the scale the
   register already has (1, 2, 3, 5, 8, 13, 21), or kind `requirement` or
   `release`. The number is a setting of the hub. A single repair, a test run
   and a helper's step stay in the register. Rejected: every task, because 600
   rows would bury the plan of the people.
3. **The board comes from the circle** of
   [375](375-openproject-boards-per-circle.md): the circle an agent belongs to
   names the instance and the project. Without one nothing is written.
4. **The fields OpenProject has are used, none is added**:

   | Register | OpenProject |
   | --- | --- |
   | R, does it | Assignee |
   | A, answers for it | Accountable |
   | S, helps; C, is asked; I, is informed | Watchers, with the letter in the description |
   | Objective and key results | Description, results as a checklist |
   | Start, end, `--after` | Dates and "follows" |
   | Complexity | Story points where the project has them, else the description |
   | Status | Status by the table of [145](145-openproject-source.md) |

5. **One way in, one way back**: the register leads. Status and progress go to
   OpenProject; a comment, a date or a priority that a person changes there
   comes back as a message to the agent, by the rules of
   [415](415-strategy-database-and-openproject-mapping.md). Words a person
   writes into the title or the description stay, and the agent hears of them;
   only a new text of the agent itself takes the place of its own old one.
6. **An agent never holds the token.** The hub's host client writes, with an own
   user for the agents, so that OpenProject shows what came from an agent.
7. **Nothing private leaves**: the leak check reads title and text before they
   are written. Paths of the laptop, findings on unprotected systems and names
   of private repositories stay in the register, and the package says that
   something was left out.
8. **Closing deletes nothing**: a finished task closes its package, a stopped
   one is set to rejected with the reason.

9. **The rule is one more right in the hub's rule list**, beside those of
   [450](450-one-list-says-what-a-cloud-agent-may-do.md): create and change a
   package, for all or per agent and per project, each allow, ask or never. A
   project that is on no line starts as ask, which is a card.

## Where the setting stands

Controls › Circles, "Tasks in OpenProject": off until the operator turns it on,
from which size a task is large, the project of each circle, and the lines of
decision 9. The list of
[450](450-one-list-says-what-a-cloud-agent-may-do.md) and the default project
of [375](375-openproject-boards-per-circle.md) are not built yet; once they are,
these lines move there. The client is `orchestrator/client/workpackages.py`; it
runs after the reading of [145](145-openproject-source.md) every five minutes
and asks for the token of the agents' own user by the command it prints.

## Approach

```mermaid
flowchart TD
    subgraph R["🧾 A · Register"]
        R1["🤖 Agent enters a task"] --> R2["👥 R and A filled, gaps named"]
        R2 --> R3{"📏 Large enough?"}
        R3 -- "no" --> R4["📌 Stays in the register"]
    end
    R3 -- "yes" --> R5{"📜 Rule: allow?"}
    R5 -- "ask" --> R6["🃏 Card"]
    R6 -- "signed" --> O1
    R5 -- "allow" --> O1
    subgraph O["🗂️ B · OpenProject"]
        O1["⭕ Circle names the board"] --> O2["🔐 Leak check"]
        O2 --> O3["✍️ Host client creates the package"]
        O3 --> O4{"🧪 Tests against a stub green?"}
        O4 -- "🔴 no: fix" --> O1
    end
    O4 -- "🟢 yes" --> B1
    subgraph B["🔄 C · Way back"]
        B1["💬 Comment, date or priority of a person"] --> B2["📨 Message to the agent"]
        B2 --> B3{"💬 Operator feedback with screenshots?"}
        B3 -- "✏️ changes" --> O1
    end
    B3 -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Register

- [x] `set --worker` gives R and A to the agent the worker stands for where
      nobody holds the letter.
- [x] A party that gets the A takes it from the one that held it.
- [x] `set` prints every gap of the task it changed.
- [x] The hub shows the number of open tasks with a gap per agent.
      Proof: `tests/test_hub_task_boards.py` (`test_the_open_tasks_with_a_gap_are_counted_for_each_agent`); `tests/e2e/test_task_boards_e2e.py` (`test_a_task_shows_the_link_to_its_package_and_the_list_who_has_tasks_with_a_gap`).
- [ ] Every agent has closed or filled its open tasks; `show --gaps` names none
      changed in the last seven days.

### Package

- [x] A task of complexity 8 appears as one work package in the project of its
      agent's circle, a task of complexity 5 does not.
      Proof: `tests/test_work_packages.py` (`test_a_task_of_complexity_eight_and_every_requirement_or_release_stands_there_and_a_smaller_one_does_not`).
- [x] A task of kind `requirement` or `release` appears whatever its complexity.
      Proof: `tests/test_work_packages.py` (`test_a_task_of_complexity_eight_and_every_requirement_or_release_stands_there_and_a_smaller_one_does_not`).
- [x] Assignee, accountable and watchers are the parties of the register.
      Proof: `tests/test_work_packages.py` (`test_the_fields_are_those_of_the_register`).
- [x] A second run changes nothing and creates no second package.
      Proof: `tests/test_work_packages.py` (`test_a_second_run_writes_nothing_and_a_run_that_ended_in_the_middle_makes_no_second_package`, `test_a_book_that_is_gone_makes_no_second_package_and_writes_over_no_text`).
- [x] Who writes into which project, and whether anybody does, changes only with
      the passkey.
      Proof: `tests/test_hub_task_boards.py` (`test_who_writes_into_openproject_changes_only_with_the_passkey`).
- [x] In a project the rules allow, no card comes; in one they do not name, a
      card comes and nothing is written before its signature; on never nothing
      is written at all.
      Proof: `tests/test_work_packages.py` (`test_a_project_no_rule_names_gives_one_card_and_nothing_is_written_before_the_click`, `test_a_plan_somebody_changed_is_not_written`, `test_never_writes_nothing_and_the_line_of_an_agent_wins_over_the_one_for_all`).
- [x] An agent without a circle, or a circle without a board, writes nothing and
      the hub says why.
      Proof: `tests/test_work_packages.py` (`test_an_agent_without_a_circle_and_a_circle_without_a_project_write_nothing_and_say_why`); `tests/test_hub_task_boards.py` (`test_a_task_shows_its_work_package_what_a_person_changed_there_and_why_none_stands`).
- [x] A title with a path of the laptop or a secret is not written; the task
      shows the reason.
      Proof: `tests/test_work_packages.py` (`test_what_must_stay_on_the_laptop_is_not_written`).
- [x] A finished task closes its package; a stopped one is rejected with its
      reason; none is deleted.
      Proof: `tests/test_work_packages.py` (`test_a_finished_task_closes_its_package_a_stopped_one_is_rejected_with_its_reason_and_none_is_deleted`).

### Way back

- [x] A comment of a person reaches the agent as a message that names its
      author, and counts as no order and no approval.
      Proof: `tests/test_work_packages.py` (`test_a_comment_of_a_person_reaches_the_agent_once_with_its_author_and_is_no_order`, `test_what_a_person_says_between_a_look_and_a_write_is_not_lost`, `test_words_a_person_wrote_into_the_package_reach_the_agent_and_stay`).
- [x] A changed date or priority shows on the task in the hub.
      Proof: `tests/test_work_packages.py` (`test_a_date_and_a_priority_a_person_changed_reach_the_agent_and_stand_on_the_task`); `tests/e2e/test_task_boards_e2e.py` (`test_a_task_shows_the_link_to_its_package_and_the_list_who_has_tasks_with_a_gap`).

### Tests

- Unit: `tests/test_rasci_roles.py`; the size rule, the field table, the leak
  check, a repeated run.
- Integration: a stub of the OpenProject API: create, update, close, comment;
  negative control: a circle without a board records no request.
- E2E: the task page of the hub shows the link to its package; screenshots at
  1920 and 390.
