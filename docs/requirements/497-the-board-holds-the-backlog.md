# 497 - The Board Holds the Backlog

## User Story

The board of [480](480-the-board-steers-all-work.md) shows work that somebody
has already put into a task. Issues, requirement documents and packages that
could become a task stand in other places, so nobody sees how much is still
to come or what is next.

As the operator, I want everything that could become a task to stand on the
board in one queue, so that I see what is waiting and can start a round from
it.

## Orders of the operator through the coordinator (chat 2026-12-27, not signed)

1. **Everything that could become a task stands on the board**, in the order
   of a queue, for a better overview.
2. **The backlog is the first column of the board**, left of the waiting tasks.

## Decisions of the agent (not confirmed)

1. **The next eight points stand open in their order**; below them the rest is
   folded into five groups, in the order of the queue: packages that need a second reader, open issues no package or brief names,
   requirement documents with at least 80 percent of their boxes ticked,
   documents begun, documents without a tick.
2. **Notices of scanners and failed runs are counted only.** They have their
   place on the page "Open points" of
   [481](481-the-observer-tells-every-owner.md).
3. **A program looks every half hour**, without a model, with the login and the
   share of the hourly limit of GitHub that 481 sets.
4. **A point leaves by itself** as soon as a brief or a package names it.
5. **Dragging changes the order**, and the order the operator set stays after
   the next look. A point moved to the front stands in the same column of
   the Priority lane (480).
6. **Private repositories are marked**: their work stays on the laptop.
7. **A round from the backlog is the round of**
   [496](496-the-board-knows-every-account.md): one card shows cost and
   probable end before the click. Small issues of one repository become one
   task in it.
8. **The local page of the coordinator** goes on showing the backlog until this
   column shows the same.

## Approach

```mermaid
flowchart TD
    subgraph A["🔎 A · Look"]
        A1["⏱️ Every half hour"] --> A2{"🌐 GitHub answers?"}
        A2 -- "🟢 yes" --> A3["🧾 New list of points"]
        A2 -- "🔴 no" --> A4["🕰️ Last list stays, its age is shown"]
    end
    A3 --> B1
    A4 --> B1
    subgraph B["🖥️ B · First column"]
        B1["🗂️ Next eight points, the rest in five groups"] --> B2["↕️ Operator drags a point forward"]
        B2 --> B3["☑️ Operator ticks several points"]
        B3 --> B4["🃏 One card: cost, probable end"]
    end
    B4 -- "👍 click" --> C1["🚀 Round starts, its points leave the backlog"]
    B4 -- "✏️ no" --> B2
```

## Acceptance Criteria

### Column

- [ ] The backlog is the first column, left of the waiting tasks.
- [ ] It shows the next eight points open and every other one in its folded
      group, whose head says how many it holds.
- [ ] With eight points or fewer no empty group is shown.
- [ ] A point shows its place in the queue, area, repository and number, a
      link, and for a document how many of its boxes are ticked.
- [ ] A point of a private repository carries a mark that can be read without
      colour, and it cannot be ticked for a round of remote agents.
- [ ] Notices of scanners and failed runs appear as numbers only.

### Look

- [ ] An issue named in a new brief is gone from the backlog at the next look.
- [ ] An answer of GitHub that fails changes nothing but the age of the list.
- [ ] A look runs without an open session and without a model.

### Order and round

- [ ] A point dragged to the front stands there after the next look and after
      a restart of the hub, in the first column of the Priority lane.
- [ ] Every point can be moved and ticked with the keyboard alone.
- [ ] Several ticked points become one round, whose card shows cost and
      probable end before the click.
- [ ] Two small issues of one repository, ticked together, become one task.

### Tests

- Unit:
  - [ ] the group of a point, for each of the five and for a document at
        exactly 80 percent.
  - [ ] a point named in a brief, and one named in a package.
- Integration:
  - [ ] a look with a failing answer of GitHub keeps the list and its order.
- E2E:
  - [ ] drag a point forward, tick two and open the card of the round.
