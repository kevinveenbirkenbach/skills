# 495 - One Planning Page With Clear Charts

## User Story

The hub has a Gantt chart, a board and a burn chart (requirement
[001](001-agent-orchestrator.md), decisions 44 to 47 and 55). Each stands in
a view of its own, draws every task alike and gives one date where only a
range is honest. The operator has to put the answer together by hand: when
is it done, what holds it up, and does it wait on me?

As the operator, I want one page that says in a sentence when a goal is done
and shows the reason in three charts that belong together, so that I can plan
my day without reading every task.

## Decisions (operator-confirmed 2026-12-27, decision `8f1ff0f353584c0e`, answer `9f7a6fcd39782869`; do not re-litigate)

1. **One sentence on top**: for example "Release 18 is probably done tomorrow
   at noon; three things are missing, one of them is you."
2. **Everything on one page**: Gantt, board and burndown stand together. A
   click on a task marks it in all three, and one filter holds for all.
3. **Gantt by goals**: one row for each release or project; a click opens the
   tasks below it.
4. **Gantt shows what holds up**: only the tasks that really move the end
   light up. What waits on the operator has a colour of its own.
5. **Gantt with a range**: each bar fades out at its end, from the earliest
   to the latest probable end.
6. **Board with age, rest and cost**: each card shows how long it lies there,
   how long it still needs and what it costs. Cards that are too old change
   their colour.
7. **Burndown keeps new work apart**: it shows whether the work is slow or
   whether new work keeps coming.
8. **Burndown with a choice of unit**: number of tasks, hours, tokens or the
   operator's clicks.
9. **Saved views**: every chart is set on its own, a setting is saved under a
   name, and the views "Simple" and "Exact" are there from the start.
10. **Not picked: three sizes of cards** on the board.

The operator asked in the same line of answers for charts that "show
everything I need" and are adjustable in great detail (decision
`9fa5894700d872be`, answer `7a541f1dcc0a22f4`).

## Decisions of the agent (not confirmed)

1. **No second chart of a kind.** The page uses the Gantt, the board and the
   burn chart that exist and extends them; their own views stay as they are
   reached today and show the same drawing.
2. **All numbers come from the forecast (494, which follows in a later
   change)** and the flow records
   ([333](333-flow-time.md)). No chart computes a duration, a cost or a range
   of its own.
3. **What holds up is computed** from the arrows of the Gantt: the longest
   chain of open tasks to the end of the goal, by their probable length. A
   change of the arrows changes the chain at the next drawing.
4. **The range is the one of the forecast**: 90 of 100 tasks of that kind end
   inside it. Too few measured tasks of a kind: the bar says "not measured
   yet" and has no end.
5. **Too old** means older than 90 of 100 tasks of the same kind in the same
   column. The mark is a word and a colour, never a colour alone.
6. **"Simple" is the first view**: the sentence, the goals, and what waits on
   the operator. "Exact" shows every setting.
7. **A saved view belongs to the hub**, not to one browser, and holds only
   settings, never tasks.
8. **The sentence is built by a program** from the same numbers, without a
   model. Without enough numbers it says what is missing instead of a date.

## Approach

```mermaid
flowchart TD
    subgraph A["🧮 A · One source"]
        A1["🗂️ Tasks, goals, arrows"] --> A3["📋 One list with range, cost, age"]
        A2["🔮 Forecast 494 and flow records 333"] --> A3
    end
    A3 --> B1
    subgraph B["🖼️ B · Pictures first"]
        B1["✏️ Pictures of Simple and Exact"] --> B2{"💬 Operator fits?"}
        B2 -- "✏️ changes" --> B1
    end
    B2 -- "👍 yes" --> C1
    subgraph C["🖥️ C · The page"]
        C1["💡 Sentence on top"] --> C2["📊 Gantt, board, burndown with one filter"]
        C2 --> C3["💾 Saved views"]
        C3 --> C4{"🧪 Tests green?"}
        C4 -- "🔴 no: fix" --> C2
    end
    C4 -- "🟢 yes" --> D1["🏁 Operator feedback, commit with OK"]
```

## Acceptance Criteria

### Page and sentence

- [ ] The page shows the sentence, the Gantt, the board and the burn chart at
      1920 and at 390 pixels width without a sideways scroll of the page.
- [ ] A click on a task marks it in all three charts; a second click takes
      the mark away.
- [ ] One filter changes all three charts and the sentence.
- [ ] The sentence names the goal, its probable end, the number of open
      tasks and how many wait on the operator; without enough measured tasks
      it names what is missing and gives no date.

### Gantt

- [ ] Each goal is one row, closed at first; a click shows its tasks.
- [ ] A task without influence on the end of its goal is drawn pale; making
      it one hour longer does not move the end.
- [ ] A task that waits on the operator has its own colour and the word
      "you".
- [ ] A bar of an open task ends between the earliest and the latest
      probable end of the forecast, and its tooltip names both.

### Board

- [ ] Each card shows its age, its probable rest and its cost, each with its
      unit, or "not measured yet".
- [ ] A card older than 90 of 100 of its kind in that column carries the word
      "old" and a colour.

### Burn chart

- [ ] Work that joined after the start is drawn apart from the work that was
      there, and both sums are readable.
- [ ] Tasks, hours, tokens and clicks can be chosen as the unit; the choice
      changes the axis and its name.

### Saved views

- [ ] "Simple" and "Exact" exist after an installation and cannot be deleted.
- [ ] A view that was saved under a name shows the same settings after a
      reload, after a restart of the hub and in another browser.

### Tests

- Unit:
  - [ ] the chain that holds up a goal, also with two chains of the same
        length and with a circle in the arrows.
  - [ ] age, range and cost of a card with many, few and no measured tasks.
  - [ ] the sentence for a goal that is done, open, and not measured.
- Integration:
  - [ ] the three charts read the same list: one changed task changes all.
- E2E:
  - [ ] click on a task, filter, choice of the unit, saving and loading a
        view, with a keyboard alone too.
