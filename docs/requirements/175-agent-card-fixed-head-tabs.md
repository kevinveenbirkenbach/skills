# 175 - Agent Card: Fixed Head, Tasks and History

## User Story

As the operator, I want the agent card to show a calm head with status and
outputs as two chips and a body that switches between Tasks and History, so
that I see the state at a glance and open the details only when I need them.

## Decisions (operator-confirmed 2026-12-02; do not re-litigate)

1. **Status chip**: one chip in the head shows the live state (♥ Alive ·
   Day, or Draining / Suspended); its caret opens Drain, Suspend and Resume,
   the current one ticked, each with its one-line effect and the passkey
   signature as today. Rejected: a segmented switch; an avatar menu.
2. **Output chip**: one chip shows the active outputs as icons (🔔 Sound,
   🗣 Read aloud, 💬 Bubbles; struck through when off); its caret opens
   labelled switches and the MAYDAY note. The "Live" mark of the request is
   the ♥ Alive presence, which the status chip of 1 shows. Rejected: inline
   icon toggles; a mute-all slider.
3. **Fixed head**: name, avatar, the two chips and the Offices line stay
   fixed; only the body below switches.
4. **Two tabs**: Tasks | History. Tasks lists the tasks, then Claims and
   Subagents as folded sections with counts. Each pane fills at most the
   card's height and scrolls inline; History scrolls to the newest entry and
   keeps following it while the operator is at its bottom. Rejected: four
   tabs; subagents inside History.
5. **Composer** stays pinned at the card's foot.
6. **Order**: implemented right after 172, before 173 and 174.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎛️ A · Head chips"]
        A1["🧩 status chip and output chip with their menus"] --> A2{"🧪 Unit green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["📑 B · Tabs and scroll"]
        B1["🧩 Tasks | History panes, inline scroll, auto-scroll"] --> B2{"🧪 Unit and E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Head

- [x] The head holds exactly two chips; Drain, Suspend, Resume and Sound,
      Read aloud, Bubbles are reachable only through their menus.
- [x] The status chip names the session's night state and Alive; a pick
      signs as before.

### Body

- [x] Tabs Tasks and History switch by click and keyboard; the choice
      persists per browser.
- [x] The pane scrolls inside the card; head and composer never scroll away.
- [x] History follows its newest entry unless the operator scrolled up.

### Tests

- Unit:
  - [x] Page tests for both chips, their menus and the tabs.
- Integration:
  - n/a: no route changes.
- E2E:
  - [x] `test_agent_card_e2e.py` at 1920 and 390 px: head and composer stay
        in view while the pane scrolls; screenshots for the operator.
