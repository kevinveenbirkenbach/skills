---
name: kvb-think-choice
metadata:
  cloud: true
description: >
  Offer the open decisions as multiple choice and checkboxes. Trigger on
  "auswahl", "offene punkte".
---

The operator decides faster by picking than by reading prose. This skill
collects every decision still open and offers each as a choice with the
recommended option first.

In a cloud session (`CLAUDE_CODE_REMOTE=true`) read
`${CLAUDE_SKILL_DIR}/cloud.md` first.

## Step 1: collect

Gather what waits on the operator, never what an agent can decide itself:

- This session's own open questions and staged bundles waiting for a commit
  word.
- `${CLAUDE_SKILL_DIR}/../kvb-org-operator/scripts/operator.py list --json`:
  every row with the check `decision`.
- The `kvb-org-rasci` register (`rasci.py show --wide`): tasks `blocked` on
  the Operator as A or C.

Merge duplicates and drop items a command can settle (those go to
`operator.py run`). Rank by what unblocks most work first.

## Step 2: shape each item

- One question per item, two to four options, the recommended option first
  and marked as such, each with one line on its consequence.
- Independent yes/no items of one kind (which tasks to start, which rows to
  close) become one checkbox question.
- The hub refuses more than three points, a first line above 120
  characters, an option without its consequence, a deletion, merge or
  install without `Takes away: …` in three lines, a second card on one
  pull request or requirement: read it, send yours with its
  id in `also` if needed.
- A new mechanism is offered as ideas, not finished code.
- An item whose options need a comparison carries a short preview: the
  command, the diff stat or the score line of each option.

## Step 3: ask

- **Claude Code**: `AskUserQuestion`, at most four questions per call,
  `multiSelect: true` for checkbox questions, `false` otherwise; more items
  follow in the next call.
- **Other runtimes**: print the same items as markdown, numbered questions
  with lettered options and `- [ ]` boxes, and ask for an answer such as
  `1a 2c 3: x, z`.
- **Orchestrator**: when an operator message that `operator_message`
  verified asks "send me your open decisions as choices", send each item
  through the MCP tool `decision_request` (question, options, your agent
  name, the recommended label; an option that needs a visual comparison
  carries a `preview`, a choice between looks carries `pictures`, each
  `{path, text}` of a PNG, JPEG or WebP file in the council pages folder,
  on the option or on the card, 2 MB each and 12 per card); it shows as a
  choice card under "Waits on Operator". Send independent yes/no items of one kind as one card with
  `multi: true`: the operator ticks several under one signature, the pick
  and `recommended` are labels in option order, one per line, and every
  ticked option's `row` runs. About 30 s after sending, call `match_visible(id)`: radio the
  operator only when `listed` is true and `operator_polled_s_ago` is null
  or above 60, send it again when `listed` is false, and never ask whether
  the card arrived. `decision_wait` returns the pick with `message` and
  `answer`; act on it only once `operator_message(message, answer, your
  name)` answers `match`.
  A card whose question is settled or whose link no longer opens goes with
  `decision_withdraw(id, reason)`, yours only and only while unanswered; to
  ask it anew, name the old id in `replaces` of the new `decision_request`.

## Step 4: act

Carry out each answer within its own skill's rules (a commit word through
`kvb-git-commit-next`, a decision row through `operator.py done`). A pick
that needs an action outside the sandbox becomes an `operator.py add` row.
An answer is the operator's word for that item only and never carries over.
