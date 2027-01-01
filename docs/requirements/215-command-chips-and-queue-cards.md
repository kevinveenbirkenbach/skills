# 215 - Command Chips and Queue Cards

## User Story

As the operator, I want every command in the hub shown as one short
code-formatted line that reveals the whole command on hover and on click, and
queue cards that show their agent's avatar and open in detail, so that long
commands never cover a card and I reach the agent and the job in one click.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **One-line command chip, hub-wide design rule**: every command anywhere
   in the hub renders through one component: one line, monospace, cut with
   an ellipsis at the width its place gives it, never wrapping. Hover shows
   the whole command (the full-text tooltip of 158); a click opens a
   highlight with the whole command, wrapped, selectable, with Copy. The
   rule is written down in [`docs/design-rules.md`](../design-rules.md), the hub's single place
   for design rules, together with the earlier "symbols over text" rule.
2. **Queue cards show the agent's avatar**: the face of the agent that
   queued the job sits on the card; a click on it opens that agent.
3. **A click on a queue card opens its detail view**: the whole job (title,
   full command, kind, agent, task, workdir, need, waited, ETA, reason with
   its raw form, log path) in the hub's detail sheet; Start now stays on the
   card and in the sheet.
4. **Refactor, not a second component**: the existing command renderings
   (Match command block, queue cards, operator rows, rule and schedule
   rows) move onto the chip; a static check keeps new code on it.
5. **Approval shows whole** (operator pick 2026-12-04, card
   69dfabb3323100fd): a command waiting for the operator's approval (grant
   confirm, ask rows, operator rows) renders whole, wrapped and monospace,
   so a dangerous tail never hides behind the ellipsis. Rejected: one line
   with a cut marker, one line everywhere.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧩 A · Command chip"]
        A1["⌨️ commandChip: one line, hover full text, click highlight"] --> A2["♻️ Every command rendering onto it, static check"]
        A2 --> A3{"🧪 Unit green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🃏 B · Queue cards"]
        B1["🙂 Agent avatar opens the agent"] --> B2["🔍 Card click opens the detail sheet"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Command chip

- [x] One function renders a command: a single line in monospace, cut with
      an ellipsis, never wrapped, never wider than its container
      (`page-dom.js` commandChip, `style-ui.css` code.cmd-chip).
- [x] Hovering or focusing the chip shows the whole command in the
      full-text tooltip of 158 (`page-dom.js` commandChip data-full,
      `fulltext.js` fullOf).
- [x] A click or Enter on the chip opens a highlight with the whole command,
      wrapped and selectable, with Copy; Esc closes it (`cmdchip.js`
      CommandChip, booted in `page-boot.js`).
- [x] The Match command block, the queue cards, the operator rows and the
      rule and schedule rows render their commands through the chip
      (`page-match.js` matchCard, `page-queue.js` queueCard, `page-inbox.js`,
      `page-stream.js` streamCode, `page-rules.js` hubRuleRow,
      `page-firewall.js` ruleRow, `page-schedules.js` scheduleLine; also
      `page-tasks.js`, `page-tasks-prio.js`, `page-resources.js`,
      `page-allow.js`, `page-github.js`, `page-openproject.js`,
      `page-passkey.js`).
- [x] A command waiting for approval (grant confirm, ask rows, operator
      rows, Match ask and command cards) renders whole and wrapped through
      the chip's approval form (`page-dom.js` CHIP_APPROVE, `style-ui.css`
      code.cmd-chip.approve, `page-inbox.js`, `page-match.js` matchCard;
      `tests/test_hub_command_chips.py` with a negative control).
- [x] A static check finds no command rendered outside the chip, with a
      negative control (`tests/test_hub_command_chips.py` TestStaticCheck).
- [x] [`docs/design-rules.md`](../design-rules.md) holds the rule and the
      "symbols over text" rule; the requirements that cite a design rule
      link it (182, 184, 185, 189, 193, 197, 216).

### Queue cards

- [x] Each queue card shows the face of its agent; a click on the face opens
      that agent and does not open the card (`page-queue.js` queueCard,
      `page-dom.js` agentFace).
- [x] A click on the card opens a detail sheet with title, full command,
      kind, agent, task, workdir, need, waited, ETA, reason and raw reason,
      and the log path when the job names one (`page-queue.js` queueSheet,
      `queuetab.js` details; workdir, need_gb and log from `queue.py` listed
      through `queuelist/rows.py` queue_job).
- [x] Start now works on the card and in the sheet; clicking it opens no
      sheet (`page-queue.js` startNow, queueSheet).
- [x] At 1920, 1366 and 390 no card grows past its row because of its
      command (`style-firewall.css` .queue-card; runs after the install).

### Tests

- Unit:
  - [x] the chip's text, its tooltip source and the highlight content; the
        static check with a negative control
        (`tests/test_hub_command_chips.py` TestChip, TestHighlight,
        TestStaticCheck).
  - [x] the queue card's face, its detail fields and the click routing
        (face, Start now, card) (`tests/test_hub_command_chips.py`
        TestQueueCard).
- Integration:
  - n/a: page only; the queue rows already reach the page through the
    snapshot.
- E2E:
  - [x] Chromium: a queue card with a 600-character command keeps one line,
        hover shows the whole command, a click on the chip shows the
        highlight, a click on the face opens the agent, a click on the card
        opens the sheet, at 1366 and 390
        (`tests/e2e/test_command_chips_e2e.py`; runs after the install).
