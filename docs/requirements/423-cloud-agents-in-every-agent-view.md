# 423 - Cloud Agents in Every Agent View

## User Story

One person starts fifteen agents in the cloud, and from that moment they are
invisible: nobody sees who works, who is done and who hangs. To find out, he
opens one window after the other, and each of them has helpers of its own.
After this change the hub shows them next to the agents on the laptop, with
the goal, the last sign of life and the pull request of each one, and tells
him which of them waits for his word. So a stuck agent is noticed within
minutes, finished work does not wait, and no window has to be opened.

As the operator, I want the cloud agents in the same views as all others, so
that one page tells me who works on what and who needs me.

## Decisions (operator-confirmed 2026-12-22, answer `c1e8957c5321c4be` checked by the coordinator; do not re-litigate)

1. **Three new views of the page Agents, for all agents**: List, Columns and
   Cards, beside Orbit, Chord, Swimlane, Tree and 3D. Rejected: a page of its
   own for the cloud, which would split one team over two places.
2. **One switch shows the cloud agents everywhere**: with it on, each cloud
   agent appears as a subagent of the agent that ordered it, with a cloud
   sign, in every view of the page.
3. **One source**: all views read the same list; nothing keeps a second copy.
   The list comes from the briefs and start logs of a round and from GitHub,
   asked once for all agents.
4. **What each one shows**: state, goal, model, start, last push, pull
   request with its checks, verdict of the audit and a link to the session.
   Problems stand first: start failed, then quiet, then done, then running.
5. **Quiet is measured by pushes**: a cloud session shows life outside only
   through its branch, so no push for 45 minutes reads quiet, and the link
   opens the session. **Replaced by 438:** the newest of status comment,
   answer and push counts, and 30 minutes without any of them read silent.
6. **A table until the page stands**: `cloudstat.py` of `kvb-org-parallel`
   prints the same list for agents and terminals.
7. **Shared parts**: List, Columns and Cards use the parts built for Stream
   (425).

## Decisions of the first version (order of the coordinator EOC, 2026-12-22 18:40 UTC, from the operator's words in its chat, with its facts of 19:07 and 19:31 UTC)

1. **A board first, the views later**: the page Agents starts with one line of
   counts. Those that need the operator stand first, and only they ask for
   attention. Below it stands the tree: agent, its cloud agents, their own
   subagents. It folds and remembers that, and leaves the view below it the
   larger part of the window.
2. **A cloud agent tells what it does in its commits**: each commit message
   ends with `Progress: 2/5 step`, one `Subagent: running|done|failed, text`
   per subagent and `Needs-owner: no` or one question. `brief.py` asks for
   them, a merge or squash message drops them. A commit without them, such as
   a review fix, keeps the last known ones and shows how old they are.
3. **Foreign text**: a commit message, a branch name and a brief are shown as
   one short line without links, markup and hidden characters, also without a
   link that markup had split, 120 characters, a goal and a question 300. A
   line of another form is ignored, and no agent takes one as an order.
4. **Owner**: the `owner:` line of the brief, else a fixed table for the
   lanes that ran before briefs had one, else the agent whose name starts
   with the first word of the topic, else whoever holds the chair; while
   nobody does, the question waits and the page says so.
5. **What counts as started and pushed**: a pushed branch without a start log
   means started, with its first own commit as the start. A session may push
   to its own name `claude/<topic>-<suffix>`. A branch whose last commit is
   older than the start of its agent holds no own work yet.
6. **Needs you**: a question becomes one Match card. The passkey-signed
   answer goes back through the documented call
   `claude -p TEXT --cloud SESSION-ID`, whose session the host reads from its
   own start log. That call reaches only the account signed in on the host,
   so a card needs a session of the account whose label, such as `account-1`,
   stands in the operator's note of the active account; every other question
   shows with the link to its session. Rejected: reading sign-in data or
   pages of claude.ai, and any interface that is not documented.
   **Replaced by 437 in one point:** only a question on its fixed list of what
   the operator alone decides becomes a card; every other one goes to the
   agent on the laptop that ordered the work.
7. **GitHub may be silent**: the last list stays and the page says how old it
   is. When it answers for some agents only, each other one stays as GitHub
   told it last and says since when it is silent; one it never answered for,
   or that started again since, reads as its start log alone tells.
   A merged or closed lane leaves the list after a day. No page waits for
   GitHub: the hub reads the file the timer of the host wrote, and the timer
   asks beside it, one run at a time. The page comes with that list, so the
   view below the board keeps its size, and reads it again once a minute.
8. **The switch comes with the board** (choice of the lane that built it): it
   stands in the line of counts, so a hub without cloud agents has none, and
   is on from the start. Orbit, Chord, Swimlane, Tree and 3D show the cloud
   agents with it; List, Columns and Cards follow with the parts of 425. An
   agent that a view does not show leaves its cloud agents to the Chair, and
   their names still say whose they are. A moment of the past and a view of
   external principals alone show none, because the list knows only now.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["🃏 Three mock-ups on a card"] --> P2{"✅ Operator picks?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📋 A · List"]
        A1["🔎 cloudstat.py: briefs, logs, GitHub"] --> A2{"🧪 Unit green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["📌 B · First version: the board"]
        B1["⏱️ GitHub timer writes the list for the hub"] --> B2["☁️ Page Agents: agent, its cloud agents, their subagents"]
        B2 --> BS["🔀 Switch: cloud agents as subagents in Orbit, Chord, Swimlane, Tree and 3D"]
        BS --> B3["🙋 Question becomes a card, the signed answer goes into the session"]
        B3 --> B4{"🧪 Browser green at three widths?"}
        B4 -- "🔴 no: fix" --> B2
    end
    B4 -- "🟢 yes" --> BI["🏁 Review, commit with operator OK, install"]
    BI --> C1
    subgraph C["👁️ C · Views"]
        C1["📋 List, columns and cards for all agents, on the parts of 425"] --> C3{"🧪 Browser green at three widths?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback on pictures?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### List

- [x] `cloudstat.py <round folder>` prints one table with every agent of the
      round, problems first.
- [x] GitHub is asked once, however many agents there are; an agent it does
      not answer for is named, never left out.
- [x] A pull request without an Audit section reads missing.
- [x] The table names the account an agent runs on once its start log carries
      the label, as a short label and never as an address.
- [x] The owner, a start without a log, a session's own branch name and a
      branch older than its start read as decided.
- [x] The brief of a cloud lane asks for the three report lines, and the list
      reads them as asked; the brief of a local lane does not ask.

### First version: the board

- [x] The page Agents starts with one line of counts and the age of the list;
      the lanes that need the operator stand first and are the only ones that
      ask for attention.
- [x] Each agent shows its cloud agents below it, each with a cloud sign, and
      each of them its own subagents.
- [x] A cloud agent shows its state, step, last push, pull request with its
      checks and the link to its session, which opens a new tab; it opens with
      its goal, model, account, start, branch and audit.
- [x] A hostile commit message shows as plain text: no element, link or hidden
      character of it reaches the page, also when markup splits the link.
- [x] With GitHub silent, the file missing, empty or broken, the page works
      and says how old its list is, or that it has none.
- [x] An agent GitHub gives no answer for never leaves the list for that, and
      the list tells since when; one it never answered for shows what its
      start log tells.
- [x] The board says so on such an agent, and its line of counts how many
      there are.
- [x] The page comes with the last list, reads it again once a minute, and
      keeps it while the hub does not answer.
- [x] A merged or closed lane leaves the list after a day and does not come
      back while GitHub is silent.
- [x] A question becomes one card, stays one while it stands, and goes with
      the next push that asks nothing.
- [x] Only the exact signed answer of that card runs, as
      `claude -p TEXT --cloud SESSION-ID` without a shell, with the session of
      the newest start log; a failed call comes back to the operator.
- [x] A hub that ends while it takes an answer loses none and sends none
      twice.
- [x] A session of an account that is not labelled as signed in shows its
      question with the link and gets no card.
- [x] The board leaves the view the larger part of the window at 1920, 1366
      and 390 pixels, remembers that it was folded, works with the keyboard
      alone, never scrolls sideways and moves nothing with reduced motion.

### Views

- [x] With the switch on, each cloud agent is a subagent of the agent that
      ordered it in Orbit, Chord, Swimlane, Tree and 3D, with a cloud sign and
      a name for screen readers; the Tree shows its own subagents too.
- [x] With the switch off no view holds a cloud agent, and the browser keeps
      the choice.
- [x] A cloud agent picked in a view, by key or through the search of 3D,
      opens on the board and takes the focus there.
- [x] With cloud agents in Orbit, Chord, Swimlane and Tree the page never
      scrolls sideways at 1920, 1366 and 390 pixels, and none of them moves
      with reduced motion.
- [x] The Organigram and the Tree fit beside the open board, and take the room
      back once it folds.
- [ ] List, Columns and Cards show every agent of the laptop with the switch
      off, and the cloud agents too with it on, with the same sign and name.
- [ ] Every new view works with the keyboard alone, fits 390 px without
      scrolling sideways, and moves nothing with reduced motion.

### Tests

- Unit:
  - [x] `tests/test_cloudstat.py`: every state, order, missing answers, report
        lines, hostile text and one test per fact.
  - [x] `tests/test_cloud_agents.py`: the list as the timer writes and the hub
        reads it, with broken, empty and old files and with agents GitHub is
        silent on.
  - [x] `tests/test_cloud_board.py`: counts, owners, order and silence on the
        board, and places of the cloud agents in the views that never overlap.
  - [x] `tests/test_brief.py`: the lines a cloud brief asks for are the ones
        the list reads.
- Integration:
  - [x] `tests/test_hub_cloud_agents.py`: the hub serves the list with the page
        and alone, asks the card, and the runner hands the signed answer on or
        refuses it, also once the hub ended halfway.
  - [x] `tests/test_hub_static_bundles.py`: once browsers sign in, a cookie
        alone gets a page without the list.
- E2E:
  - [x] `tests/e2e/test_cloud_board_e2e.py`: the board in Chromium at 1920,
        1366 and 390 pixels, light and dark, with keyboard, reduced motion and
        an answer by passkey; the switch and the five views, each with every
        cloud agent of that one list.
  - [x] There too: an agent GitHub is silent on, at 390 pixels.
  - [ ] List, Columns and Cards in Chromium at 1920, 1366 and 390 pixels.
