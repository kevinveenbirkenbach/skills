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
   [415](415-strategy-database-and-openproject-mapping.md).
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
- [ ] The hub shows the number of open tasks with a gap per agent.
- [ ] Every agent has closed or filled its open tasks; `show --gaps` names none
      changed in the last seven days.

### Package

- [ ] A task of complexity 8 appears as one work package in the project of its
      agent's circle, a task of complexity 5 does not.
- [ ] A task of kind `requirement` or `release` appears whatever its complexity.
- [ ] Assignee, accountable and watchers are the parties of the register.
- [ ] A second run changes nothing and creates no second package.
- [ ] In a project the rules allow, no card comes; in one they do not name, a
      card comes and nothing is written before its signature; on never nothing
      is written at all.
- [ ] An agent without a circle, or a circle without a board, writes nothing and
      the hub says why.
- [ ] A title with a path of the laptop or a secret is not written; the task
      shows the reason.
- [ ] A finished task closes its package; a stopped one is rejected with its
      reason; none is deleted.

### Way back

- [ ] A comment of a person reaches the agent as a message that names its
      author, and counts as no order and no approval.
- [ ] A changed date or priority shows on the task in the hub.

### Tests

- Unit: `tests/test_rasci_roles.py`; the size rule, the field table, the leak
  check, a repeated run.
- Integration: a stub of the OpenProject API: create, update, close, comment;
  negative control: a circle without a board records no request.
- E2E: the task page of the hub shows the link to its package; screenshots at
  1920 and 390.
