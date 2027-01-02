# 552 - A Card Says a Window Can Close

## User Story

As the operator, I want a card each time the window of an agent can be closed, so that fewer
windows stay open and I never close one that still holds work.

Evidence: from outside nobody sees that an agent is finished. Today this is a rule by hand: the
agent tells the president, who lays the card.

## Decisions (operator order of 2026-12-31, 18:57 UTC; do not re-litigate)

1. **One card per window**, each time one can be closed. This is the exception to the rule that no
   card only informs: closing the window is his act.
2. **Two answers**: closed, or it stays open.
3. **The president lays it** after looking, never the agent itself.

## Norms

- **WCAG 2.2 level AA**, as for every card.

## Decisions of the agent (not confirmed)

1. **It is the last step of the sign-off** ([506](506-an-agent-signs-off-for-good.md), phase C).
   506 ends the agent, this page builds the card.
2. **A program looks, not a reader**: no card, row, queue job, helper, loop, claim, branch or clone
   with work that is not saved, and a hand-over named for each. It costs no tokens.
3. **One open point, no card.** The program tells the agent how many points of each kind are open and where to read them; only the chair's own output names them. A card that waits already is named, and the chair takes it back with the printed call.
4. **The card says three things**: which window, by its title; what went to whom; since when it is
   quiet. The full hand-over is the document of the card.
5. **"Closed" ends the name in the hub**, where the sign-off did not do so before. When the session
   is still alive ten minutes later, the card says so once more and nothing is ended by force: only
   the operator closes a window.
6. **"Stays open" is remembered.** The card comes again only after the agent worked and finished
   anew, never by the clock. An agent that gave its name back can send no card until it asks for its
   name anew and the operator signs that; the answer on the card says so.
7. **A session that is gone needs no card.** Its open points go to the president as a task.
8. **The office, not a name**: who holds the chair gets the proposal.
9. **The newsletter of the sign-off is the proposal**: it names the command for the chair and wakes nobody.
10. **A look counts for two minutes**: the hub takes no older one, and none while the session works.
11. **Another answer typed on the card** counts like "stays open".
12. **The hub trusts the order and the chair, not the shared folder**: it makes a card only while the order that began this very sign-off, signed by the operator, stands for the agent, and only from the look whose checksum the chair's own call names.
13. **No window is guessed**: for an agent whose runtime tells no program which sessions run there is no card.
14. **The card means one session**, the one that signed off: "Closed" ends its session keys of before the order, and neither the card nor its reminder touches an agent that took the name later.
15. **What a successor took with open work is its own.** A clone it took with nothing to save and that changed since is asked about again, and the successor is asked, not the agent that left.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Finished"]
        P1["🏁 Agent signs off"] --> P2["🔎 Program looks for open work"]
        P2 --> P3{"📭 Nothing open?"}
        P3 -- "🔴 no: names the point" --> P1
    end
    P3 -- "🟢 yes" --> A1
    subgraph A["🙋 A · Card"]
        A1["👔 President looks and sends it"] --> A2["📇 Card: this window can close"]
        A2 --> A3{"💬 Operator"}
    end
    A3 -- "✅ closed" --> B1["🔑 Name leaves the hub"]
    A3 -- "⏸️ stays open" --> B2["📝 Remembered, no new card"]
```

## Acceptance Criteria

### Look

- [x] An agent with one waiting row gets no card, and the answer names the row.
  Proof: `signoff.py window`, run by the chair, names the point, tells the agent and prints no call: `tests/test_signoff_window.py`, `test_each_kind_of_open_work_gives_no_card_and_is_named`. A card that waited before is taken back: `test_open_work_takes_a_waiting_card_back`.
- [x] The same holds for each of: card, queue job, helper, loop, claim, branch that is not pushed,
      clone with changes.
  Proof: the same test, and `test_a_clean_clone_is_no_open_work_and_a_loop_is` for the loop. No program sees a loop inside a session, so the written answer of the agent counts.
- [x] The look runs without a model and writes down what it read.
  Proof: `test_with_nothing_open_the_call_of_the_card_is_printed_and_what_was_read_is_written_down`: per source how many lines it gave, and -1 for one nobody could read.

### Card

- [x] The card names the window by its title and lists what went to whom.
  Proof: `tests/test_hub_windows.py`, `test_the_card_names_the_window_what_went_to_whom_and_since_when_it_is_quiet`; the hand-over is its document.
- [x] Only the holder of the chair can send it; another agent is refused.
  Proof: `test_only_the_holder_of_the_chair_sends_it`, against a chair the operator signed for. `TestOrder`: without the operator's signed order there is no card either, and `test_only_the_look_the_chair_made_itself_counts`.
- [x] A second proposal for the same window makes no second card while the first is open.
  Proof: `test_a_second_proposal_gives_the_card_that_waits`.

### Answer

- [x] "Closed" ends the binding of the name.
  Proof: `test_closed_ends_the_binding_of_the_name_and_nothing_else`, and its proxy asks for no name again. A session that took the name after the card keeps it: `test_closed_leaves_a_session_alone_that_took_the_name_after_the_card`, `test_closed_ends_no_key_bound_after_the_order`, `test_an_agent_that_came_later_gets_no_card_for_the_one_that_signed_off`.
- [x] A session that is alive ten minutes after "closed" is named once and not ended.
  Proof: `test_a_session_alive_ten_minutes_after_closed_is_named_once_and_not_ended` and `test_the_reminder_ends_only_what_the_first_card_meant`.
- [x] "Stays open" brings no new card until the agent has worked and finished anew.
  Proof: `test_it_stays_open_ends_nothing_and_is_remembered_until_the_agent_finished_anew`, and in the order of the skill, with the name given back first, `test_in_the_order_of_the_skill_the_card_says_that_the_name_is_gone_already`.

### Tests

- [x] **Unit**: the look with each kind of open work, and with none.
  Proof: `tests/test_signoff_window.py`, `TestLook`.
- [x] **Integration**: proposal, card, both answers, refused sender.
  Proof: `test_from_the_sign_off_to_both_answers_of_the_operator`, from the signed order to the second card.
- [x] **E2E**: answer the card by mouse and by keyboard, wide and narrow.
  Proof: `tests/e2e/test_window_card_e2e.py`, 390 and 1920 pixels, each by mouse and by keyboard.
