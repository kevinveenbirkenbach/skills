# 506 - An Agent Signs Off for Good

## User Story

As the operator, I want one skill that ends an agent for good, so that its work, its orders and its clones reach a successor and nothing keeps running or costing tokens unseen.

## Decisions (operator-confirmed 2026-12-29; do not re-litigate)

All six from answer `46605f559784bb55`.

1. **Only the operator starts it**: an agent may propose it when its work is done, never start it.
2. **No end without a successor**: every point gets a named new owner or the word closed. Without one the sign-off stops.
3. **One question before deleting**: one card lists every folder with the proof that nothing is lost; nothing is deleted before its yes.
4. **The operator closes the session**: the skill only says that it can be closed.
5. **The name leaves the hub at once**: the binding ends with the sign-off instead of running out.
6. **Security call first, newsletter last**: the call tells everybody that the agent leaves; the newsletter at the end wakes nobody and saves tokens.

## Decisions of the agent (not confirmed)

1. **Working name** "Agent Destructor" (operator's word, not asked again); the skill's name follows the house names: `kvb-agent-signoff`.
2. **A script writes the list**, never the agent by hand: cards, rows, queue jobs, helpers, loops, watch entries, clones, work copies, branches, pull requests, cloud packages, offices, tasks, pinned files.
3. **It calls the neighbours** and repeats nothing: `kvb-agent-suspend` for the handover, `kvb-cleanup` for space, `kvb-org-rasci` for tasks.
4. **What a script cannot read** (loops and background waits of the session, promises, orders given only in a chat) is asked of the agent as fixed questions; an empty answer has to be written out.
5. **Private points** are handed over by path only, to the agent that holds the office for security, else to the successor. The page of the successors says only that there are some.
6. **The order is a decision card** that recommends nothing, so no stored rule answers it; it takes the passkey.
7. **This skill deletes nothing** (2027-01-02): deleting clones moves to package-manager, because a tool that acts belongs there and because a reading found cases where the last copy could have gone. Until then each clone goes to its new owner with its marks; `kvb-cleanup` frees space by the operator's pick, linked work copies stay with `kvb-git-worktree-cleanup`.
8. **Pushed means held by a remote with a network address** (https, ssh, git or `user@host:path`) at the last fetch. A remote on this disk, or a remote branch of no remote the clone names, proves nothing.
9. **No mark is no proof**: nobody looks for a commit only the reflog holds, for files people keep inside `.git`, or for a borrower that lies neither beside the clone nor in the register.
10. **An order counts once, for one session.** The session that started does every step up to the newsletter. A later agent of the same name needs its own order, also when the earlier session died halfway; its record takes the place of the earlier one. While the earlier session still runs and its newsletter is not out, a new order is refused and that session is named.
11. **Linux only**: `start` and `finish` reach the hub over the door of the session, and only `/proc` leads there. On another system `propose` already refuses, and the refusal says so and names what to do.
12. **The hub says what is an order.** The page lists as a standing order what the hub confirms as signed, by id, text and agent; every message the hub denies stands apart as not confirmed. Where the hub gives no verdict, `finish` stops and writes no page; an agent that gave its name back takes it again first.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Start"]
        P1["🙋 Operator starts it"] --> P2["📢 Security call: this agent signs off"]
    end
    P2 --> A1
    subgraph A["📋 A · List and hand over"]
        A1["🔎 Script reads everything the agent holds"] --> A2["👥 New owner or closed for each line"]
        A2 --> A3{"✅ Successor confirmed every line?"}
        A3 -- "🔴 no: stop and say what is open" --> A2
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🛑 B · End"]
        B1["🛑 End loops, waits, watch entries"] --> B2["📁 Clones go to the successor with their marks"]
    end
    B2 --> C1
    subgraph C["🏁 C · Leave"]
        C1["🔎 Script reads again: nothing left"] --> C2["🔑 Name leaves the hub"]
        C2 --> C3["📰 Newsletter: signed off"]
        C3 --> C4["🙋 Operator closes the session"]
    end
```

## Acceptance Criteria

### Start

- [x] Without the operator's signed order the skill refuses and names what is missing.
  Proof: `signoff.py start` takes only the answer the operator signed with the passkey, read over the session's own door; an answer for another successor, *Not now*, one a rule gave or one nobody spent starts nothing. Where that door is out of reach the refusal says so and asks for no second card. `tests/test_signoff_steps.py`, `TestStart`. A later agent of the name cannot use an old order, whether the earlier one only started, finished or sent its newsletter: `tests/test_signoff_sessions.py`, `test_a_later_agent_of_the_name_signs_off_on_an_order_of_its_own_only`. No other session hands over, answers, finishes or says farewell for the agent: `test_only_the_session_that_began_goes_on`.
- [x] The first message sent is one security call that names the agent and its successor.
  Proof: `test_the_first_message_is_one_security_call_with_both_names`.

### List

- [x] One command prints every card, row, queue job, clone, work copy, watch entry, office and task of the agent, read at that moment.
  Proof: `signoff.py list`; it also names helpers, packages and pull requests. `tests/test_signoff_list.py`, `test_every_source_gives_what_the_agent_holds_and_nothing_of_another`.
- [x] A clone with staged, unstaged, ignored or unpushed work is marked, and so is a clone that lends objects to another.
  Proof: `TestClones` and `tests/test_signoff_clones.py`. git reads a clone with settings made for that look, never with the clone's own: they start no program, hide no file and ask no remote. A clone with such settings, with filled submodules, with a repository inside a tracked folder or with large files kept apart shows as unknown. What "pushed" means: `test_only_a_remote_with_a_network_address_proves_a_commit_pushed`. A borrower is found beside the clone and in the register, no further.
- [x] What others wrote (file names, titles, branches, task keys) is printed escaped on one line, and the text of a wake holds none of it. A pull request from a fork is listed and counts for nothing.
  Proof: `TestForeignText` for the list, the check, the page and the window; `test_a_pull_request_from_a_fork_is_listed_and_counts_for_nothing`.
- [x] A file pinned by a waiting row is named with the row.
  Proof: `test_a_file_a_waiting_row_pins_is_named_with_the_row`.
- [x] A cloud package that no branch holds is marked as not joined.
  Proof: the package of the list test carries `not joined`, the joined one is left out.
- [x] A source that cannot be read shows as unknown, never as empty.
  Proof: `test_a_source_that_cannot_be_read_is_unknown_and_never_empty` breaks each file once, `test_a_file_the_timers_never_wrote_is_unknown_and_not_empty` takes the files of GitHub and the cloud away, `test_a_hub_that_gives_no_answer_makes_the_cards_unknown` the hub. An unknown line stops the sign-off until a successor looked and confirmed it: `test_a_source_nobody_can_read_stops_it`, `test_a_clone_git_cannot_read_goes_to_a_successor_like_any_other`.

### Refusals

- [x] The sign-off stops while a clicked row of the agent runs.
  Proof: `test_a_clicked_row_that_runs_stops_it_until_its_outcome`.
- [x] It stops while a line has neither an owner nor the word closed.
  Proof: `test_a_line_without_an_owner_stops_it_and_so_does_a_closed_one_that_is_still_there`.
- [x] It stops while the successor has not confirmed.
  Proof: `test_a_successor_who_has_not_confirmed_stops_it_and_nobody_confirms_for_another`. A clone that changed since has to be confirmed again. A successor whose runtime gives it no name confirms with `--as`, once it holds an office.
- [x] Each stop names the open lines and the next step.
  Proof: for each kind of stop one test of `TestStops` compares both.

### Cleaning

Open: deleting clones moves to package-manager, as decision 7 of the agent says; this skill deletes nothing.

- [ ] One card lists the folders with size and proof; nothing is deleted before its verified yes.
- [ ] A folder that changed after the card was drawn is not deleted.
- [ ] A folder that lends objects, is pinned or belongs to somebody else never stands on the card.
- [ ] Evidence of a security matter never stands on the card.

### Leaving

- [x] After the sign-off the list is empty and the hub no longer knows a binding for the name.
  Proof: `tests/test_signoff_end.py` for the list; the hub tool `caller_leave` ends the binding, and the proxy of the session asks for no name again: `tests/test_hub_leaving.py`.
- [x] The successor's page holds every standing order with its message id.
  Proof: `test_the_page_holds_every_standing_order_with_its_message_id`, the archive of the radio and an order that came during the sign-off included. The hub confirms each one, however old; a row it does not confirm stands under a heading that says so: `test_a_row_the_hub_does_not_confirm_is_no_order`. Without a verdict of the hub there is no page: `test_an_order_nobody_can_check_now_stops_the_finish_and_is_written_nowhere`, and after the name was given back `test_an_order_that_came_after_it_left_is_checked_once_it_has_its_name_again`.
- [x] The last message is one newsletter; it wakes no session.
  Proof: `test_the_last_message_is_one_newsletter_that_wakes_no_session`.
- [x] The operator reads that the session can be closed; the skill closes nothing.
  Proof: `signoff.py farewell` prints it, and no step ends a session, a window or a process.
- [x] Once the newsletter is out the record no longer says where private things lie.
  Proof: `test_the_record_forgets_where_a_private_place_lies_with_the_newsletter`.
- [ ] The record and the page of a sign-off go after a fixed time. Open: the radio archive, which holds the same messages, has no end either, so both need one rule.

### Tests

- Unit:
  - [x] Each source of the list with one entry, with none, and unreadable.
    Proof: `tests/test_signoff_list.py`.
  - [x] Every refusal, each with its counter-check.
    Proof: `tests/test_signoff_steps.py`.
- Integration:
  - [x] A made-up agent with a card, a row, a queue job, two clones and an office signs off; afterwards the list is empty and the successor holds each line.
    Proof: `test_an_agent_with_one_of_each_signs_off_and_the_successor_holds_every_line`, against a real hub and a signed session.
  - [ ] The same with a changed folder after the card: that folder stays. Open with the boxes on cleaning.
- E2E:
  - [x] n/a: no page of its own; the card is an ordinary decision card.
