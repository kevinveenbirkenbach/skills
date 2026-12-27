# 205 - Short Run Feedback

## User Story

As the operator, I want an agent to get only a short exit code when its
command ran, failures at once and successes without waking it, with my
note sent only when I choose, so that agents react fast without reading
long messages or burning tokens.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Short line**: `✅ <slug> exit 0`, `❌ <slug> exit <n>`, `🚫 <slug>
   cancelled exit 130`; never the command text. Details on demand:
   `operator.py show <slug>` (command, exit, where the output stays, the
   operator's note).
2. **Channel by outcome**, defaults: success post (no wake), failure and
   cancel call (at once). Rejected: every outcome as a call (wakes agents
   for nothing); no message at all (an agent may miss its result).
   Narrowed (card 49dde1bf97e342bf, 2026-12-05, after an agent sat idle
   2.7 h on a green row): a success is a call when `add` stored the
   requester's session, since that agent waits on the row; a row without
   one stays a post. Rejected: every success as a call, keeping the post
   and fixing only `run.md`.
3. **Agents may wait**: `operator.py wait <slug> [--timeout <s>]` blocks
   until the row closes and exits with its code, 75 on timeout.
4. **Note or send**: the comment and cancel fields on a command card get a
   toggle 📝 note only / 📨 send to the agent, preset from the settings; a
   note stays on the row (`show`), a send appends it to the short line.
   Cancel always sends its code. This lifts decision 5 of 140 for command
   cards. Rejected: two separate buttons.
5. **Settings**: Controls → Queue, section "Agent feedback": per outcome
   (success, failure, cancel) the channel (call, post, off) and the
   content (code, code and note, full); off still records the code on the
   row. Rejected: a feedback tab among the rules tabs.
6. **Signed as today**: every line stays a passkey-signed radio message.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📨 A · operator.py"]
        A1["✂️ Short lines, channel per outcome, show and wait"] --> A2{"🧪 Unit green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🎛️ B · Hub"]
        B1["⚙️ Agent feedback settings, note or send toggle"] --> B2{"🧪 Integration and E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### operator.py

- [x] A success sends `✅ <slug> exit 0` as a call to a stored session,
      else as a post; a failure `❌ <slug> exit <n>` and a cancel
      `🚫 <slug> cancelled exit 130` as calls.
- [x] No message holds the command text unless the content is "full".
- [x] `show <slug>` prints command, exit, output place and note.
- [x] `wait <slug>` exits with the row's code, 75 after `--timeout`.

### Hub

- [x] Controls → Queue holds the "Agent feedback" section with six
      selects; a change persists and the next run follows it.
- [x] Comment and cancel on a command card show the 📝/📨 toggle with the
      saved preset.

### Tests

- Unit:
  - [x] `tests/test_operator.py`: the line per outcome and setting, no
        command text, `show`, `wait` with a timeout; negative controls.
- Integration:
  - [x] `tests/test_hub_settings.py`: the feedback settings round-trip and
        reach operator.py.
- E2E:
  - [x] `test_agent_feedback_e2e.py`: the settings section, the toggle on a
        command card, a note stays on the row, a send reaches the radio.
