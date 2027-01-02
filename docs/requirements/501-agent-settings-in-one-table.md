# 501 - Agent Settings in One Table

Proposal until the operator confirms the decisions of the agent below.

## User Story

As the operator, I want one table that shows and sets model, effort and the size at which a
session compacts, for every agent, every type of helper and the cloud agents, and a page that
measures each agent per day, so that I tune one expensive agent without a terminal and see
the next day whether it helped.

It extends what is there: the agent dialog of [053](053-agent-settings-on-faces.md), the
models of [213](213-models-tab.md) and [479](479-one-table-of-models.md), the profile of
[332](332-routing-settings.md), the measuring program of
[482](482-agents-spend-fewer-tokens.md). The pinned home planet of
[402](402-hero-agents.md) stays a setting of its own.

## Decisions (operator-confirmed 2026-12-29, in the order for this work; do not re-litigate)

1. **One table**: a line per agent with model, effort and the size at which the session
   compacts. The same for each type of helper an agent starts, and for cloud agents.
2. **The same in the detail view of an agent**: a slider for the size, selectors for model
   and effort. Beside them the value in force, the default, the measured cost and pause, a
   way back to the default, and one clear word on when a change takes effect: at once or at
   the next start. Keyboard and screen reader work.
3. **The hub writes nothing by itself**: a change is signed like the other settings, and the
   runner applies it. From outside can be set: model and effort at the start of a session,
   the size by the variable `CLAUDE_CODE_AUTO_COMPACT_WINDOW`. That variable in the user's
   settings beats a line per agent, so the page says when it stands there and names the file.
4. **A page with the daily measurement per agent**: pauses, standstill, tokens, failures,
   finished work, from the measuring program of 482, no second one.
5. **One table of models stays one**: the lines choose from it and hold no list of their own.

## Decisions of the agent (not confirmed)

1. **One file, one writer**: the lines stand in `agent-settings.json` of the folder only the
   host writes. Only the runner writes it, from the arguments the passkey signed. The hub sees
   the folder without the right to write, and no agent in a sandbox can write it.
2. **A line names a model of the one table**: the page offers what the routing matrix and
   Controls › Models name for Claude Code. Anything else is refused before the passkey asks.
3. **A type of helper is a work class of the routing matrix.** Its model and effort are the
   cells of Rules › Routing. The table edits those cells through the same signed save, so no
   second place holds them.
4. **A helper has no size of its own here.** A helper compacts at the size of its session.
   Only a definition file of a subagent can lower it, and this repository starts its helpers
   without one. The table says so in place of a slider.
5. **A cloud agent takes model and effort from its line where its lane names none.** Its size
   is a variable of the cloud environment, which only the operator can set on claude.ai. The
   table says where.
6. **Agents started from the hub** (324) share one line, as each has a new name. A line with
   the exact name counts first.
7. **A session started in a terminal** takes its line through one command the page shows. It
   starts Claude Code with the line and changes no settings.
8. **The value in force is measured, never guessed**: model and effort are those of the last
   answer in the transcript, the size is the one of the file that wins. Where nothing names a
   size the page says that Claude Code chooses it.
9. **What the daily measurement counts**, per day in UTC and session with its subagents:
   - pause: the time from the last line before a compaction to its end;
   - standstill: the time an open question to the operator waited, and of any other tool
     call what lies beyond ten minutes, the longest a command may run in the foreground;
   - failures: tool calls that ended with an error, and answers the API refused;
   - finished work: the tasks of the register that the agent ended on that day.
10. **An effort variable in a settings file is named too**, as it also beats a line.

## Sources

The documentation of Claude Code, read on 30 December 2026:

| What | Source |
| --- | --- |
| `--model` and `--effort` set a session at its start | [CLI reference](https://code.claude.com/docs/en/cli-reference) |
| Levels of effort: low, medium, high, xhigh, max | [Model configuration](https://code.claude.com/docs/en/model-config#adjust-effort-level) |
| `CLAUDE_CODE_AUTO_COMPACT_WINDOW`: tokens from 100000 on, before `/autocompact`, `--autocompact` and `autoCompactWindow` | [Set the auto-compact window](https://code.claude.com/docs/en/model-config#set-the-auto-compact-window) |
| A variable in a settings file replaces the one of the shell; the shell's is read at the start | [Environment variables, precedence](https://code.claude.com/docs/en/env-vars#precedence) |
| `CLAUDE_CODE_EFFORT_LEVEL` beats `--effort`; `--model` beats `ANTHROPIC_MODEL` | [Environment variables, precedence](https://code.claude.com/docs/en/env-vars#precedence) |
| Managed, project local, project, user: the order of the settings files | [Settings precedence](https://code.claude.com/docs/en/settings#settings-precedence) |
| A subagent compacts at the lowest of its own size, the model's window and the variable | [Size for one subagent](https://code.claude.com/docs/en/sub-agents#subagent-auto-compact-window) |
| The size of a cloud session is a variable of its environment | [Cloud environments](https://code.claude.com/docs/en/cloud-environments#set-environment-variables) |

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["✍️ A · Lines"]
        A1["🔏 Signed line"] --> A2["🏃 Runner writes and applies it"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["📏 B · Measurement"]
        B1["🧮 Program of 482 per day and session"] --> B2{"🧪 Unit green?"}
        B2 -- "🔴 no: fix" --> B1
    end
    B2 -- "🟢 yes" --> C1
    subgraph C["🎛️ C · Pages"]
        C1["📋 Table, agent dialog, daily page"] --> C2{"🧪 E2E green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback with screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Lines

- [x] A signed line with model, effort and size stands in `agent-settings.json` after the
      runner ran it, and a signed way back removes it.
      Proof: `tests/test_hub_agent_lines.py` `test_a_signed_line_reaches_the_file_through_the_runner_alone_and_the_way_back_removes_it`.
- [x] Without the passkey, or with one changed character, nothing is written.
      Proof: `tests/test_hub_agent_lines.py` `test_without_the_passkey_or_with_one_changed_sign_nothing_is_queued`, `test_the_runner_writes_nothing_for_a_line_changed_after_the_signature`.
- [x] A model the one table does not name, an effort Claude Code does not know and a size
      below 100000 or above 1000000 are refused before the passkey asks.
      Proof: `tests/test_hub_agent_lines.py` `test_a_model_no_table_names_and_values_claude_code_refuses_are_refused_before_the_passkey_asks`; `tests/test_agent_lines.py` `test_a_size_outside_what_claude_code_takes_is_refused`.
- [x] The hub writes no byte of the file.
      Proof: `tests/test_hub_agent_lines.py` `test_a_signed_line_reaches_the_file_through_the_runner_alone_and_the_way_back_removes_it`: no file before the runner ran, and the hub mounts the folder read only.

### Taking effect

- [x] A session started from the hub gets model and effort as options and the size as
      `CLAUDE_CODE_AUTO_COMPACT_WINDOW`; without a line it starts as before.
      Proof: `tests/test_agent_lines.py` `test_a_hub_start_takes_model_and_effort_as_options_and_the_size_as_a_variable_inside_the_box`, `test_without_a_line_it_starts_as_before`.
- [x] The command for a terminal starts Claude Code with the line of the named agent.
      Proof: `tests/test_agent_lines.py` `test_the_command_for_a_terminal_starts_claude_code_with_the_line_of_the_agent`; `tests/test_hub_agent_lines_page.py` `test_the_command_of_the_tab_hands_the_name_over_whole`.
- [x] A lane of a cloud round without model and effort starts with those of the cloud line; a
      lane without both and without a line is refused.
      Proof: `tests/test_cloud_round.py` `test_a_lane_takes_from_the_signed_line_of_the_cloud_agents_only_what_it_leaves_out`, `test_a_lane_without_model_starts_nothing_while_no_line_names_one_or_the_file_is_broken`.
- [x] A file that cannot be read stops the start with a sentence.
      Proof: `tests/test_agent_lines.py` `test_a_file_that_cannot_be_read_starts_nothing_and_says_why`.

### Table and detail view

- [x] Controls › Agents holds one table with every agent, the agents started from the hub,
      every type of helper and the cloud agents.
      Proof: `tests/test_hub_agent_lines_page.py` `test_every_agent_the_hub_the_cloud_and_each_type_of_helper_has_one_line_with_the_value_in_force`.
- [x] The agent dialog holds the same three settings with the value in force, the default,
      the measured cost and pause, the way back and the word when it takes effect.
      Proof: `tests/test_hub_agent_lines_page.py` `test_the_tab_of_an_agent_shows_force_default_cost_and_when_a_change_takes_effect`,
      `test_the_tab_signs_the_line_of_its_agent_alone`.
- [x] A variable for size or effort in a settings file is named with its file, on the table
      and in the dialog.
      Proof: `tests/test_hub_agent_lines_page.py` `test_a_file_that_beats_every_line_is_named_once_and_one_of_a_folder_at_its_agent`; `tests/test_daily.py` `test_the_file_that_wins_is_named_with_its_value_for_size_and_effort_each`.
- [x] Slider, selectors and buttons work by keyboard alone, and each has a name, its value
      and its unit for a screen reader.
      Proof: `tests/test_hub_agent_lines_page.py` `test_the_controls_show_the_signed_line_and_a_screen_reader_hears_the_agent_and_the_size`, `test_a_drawn_again_table_keeps_the_keyboard_on_its_control`; with real keys `tests/e2e/test_agent_lines_e2e.py`.
- [x] A changed model or effort of a helper type is a changed cell of Rules › Routing.
      Proof: `tests/test_hub_agent_lines_page.py` `test_a_type_of_helper_moves_its_class_through_the_one_save_of_the_settings`, `test_the_way_back_of_a_helper_lets_its_class_follow_the_matrix`.

### Daily measurement

- [x] `context.py --daily` gives per day and session steps, tokens, cost, pauses, standstill
      and failures; no word of a conversation is in it.
      Proof: `tests/test_daily.py` `test_the_one_command_reports_the_day_and_no_word_of_the_conversation`.
- [x] Resources › Per agent shows them per agent and day with the finished work.
      Proof: `tests/test_hub_agent_lines.py` `test_the_sessions_of_one_agent_on_one_day_are_one_row_with_its_finished_work`; `tests/test_hub_agent_lines_page.py` `test_the_daily_page_shows_measured_unmeasured_and_finished_work_apart`.
- [x] A day without a measurement says so and shows no zero.
      Proof: `tests/test_hub_agent_lines.py` `test_a_day_no_measurement_reached_says_nothing_instead_of_zero`; `tests/test_hub_agent_lines_page.py` `test_the_daily_page_shows_measured_unmeasured_and_finished_work_apart`.

### Tests

- Unit:
  - [x] The shape of a line, the order of the files, the measurement over a made-up record.
        Proof: `tests/test_agent_lines.py`, `tests/test_daily.py`.
- Integration:
  - [x] A signed line through hub and runner into the file, and from the file into a start.
        Proof: `tests/test_hub_agent_lines.py`, `tests/test_agent_lines.py`.
- E2E:
  - [ ] In CI: set a size by keyboard in the dialog, find it in the table, go back to the
        default; the daily page at 390 and 1440 pixels, light and dark.
        Open until the job `🎭 E2E` ran `tests/e2e/test_agent_lines_e2e.py` on GitHub; outside of it the test is green in Chromium.
