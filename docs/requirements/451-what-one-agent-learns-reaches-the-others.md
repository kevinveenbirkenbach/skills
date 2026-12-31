# 451 - What One Agent Learns Reaches the Others

## User Story

All agents on the laptop share one folder of notes. It holds more than 1700 of
them, and at the start an agent sees only the table of contents. What another
agent learned an hour ago it finds only when it searches for the right word. An
agent in the cloud gets none, because the pack for it takes only notes with a
label, and not one note has a label.

As the operator, I want what an agent learns to climb to the level where it
helps, with my release for the upper levels, so that agents know what the
others know and nobody pays twice for the same lesson.

## Decisions (operator-confirmed 2026-12-23; do not re-litigate)

1. **Four levels**: agent, circle, repository, all (answer `533134718b45e644`).
2. **The operator releases the climb to repository and to all.** Inside a circle
   agents share at once (same answer).
3. **The circles are those of [373](373-circles-and-channels.md)** (answer
   `316b4b2598388365`). No second kind of circle.
4. **Scripts climb the same way as notes** (chat, 2026-12-23).
5. **Built as described below** (answer `3b0457e655910e27`), with the circles and
   members of 373 as its first part.

## Decisions of the agent (shown on that card)

1. **Notes stay files.** Four fields join the head of a note: its level, the
   circle or repository, the files it is about (`applies:` of
   [349](349-context-packs-and-hand-backs.md)) and where it comes from: who,
   when, which evidence. Rejected: a server for agent memory such as Hexis,
   Memoria or Loom. The hub already has cards, the passkey and people, and each
   of these would bring a database and a second place for releases.
2. **The right note at the right time**: when an agent takes up a task or
   touches a file, it gets the three to five notes that fit best, found by a
   full text search over the levels it may see. Rejected: more notes at the
   start; the makers of Claude Code say that long instructions are followed
   less.
3. **One card a day for the climb.** The hub proposes a note when agents of two
   circles used it or two agents wrote down the same thing. The card shows the
   text, the origin, the evidence and what the leak check says. A tick
   releases, no tick leaves it where it is.
4. **A lesson gets harder as it climbs**: a note becomes a rule, a rule becomes
   a check or a script where that is possible. A script reaches a repository
   only as a pull request with a test.
5. **A page per circle**: who works on what, the newest lessons, the scripts
   with purpose and owner. An agent gets ten lines of it at its start and after
   its context was summarised. The sources are the register, the claims and
   the handovers that exist.
6. **A note never allows anything.** It is a hint of a named agent, not an order
   and not an approval. Rights come only from the operator
   ([450](450-one-list-says-what-a-cloud-agent-may-do.md)).
7. **A note can grow old**: when a file it is about changes, it is handed out
   as "to be checked" until an agent confirms or corrects it.
8. **To the cloud goes only what the operator released** for a repository or for
   all, after the leak check. Notes of a circle can name private things.
9. **The old notes stay visible to all agents on the laptop**, as today, and
   get their fields when somebody uses them. Rejected: one pass over all.
10. **The first circles**: core and tests, store and interface, skills and hub,
    security and quality, robot and storage, media and marketing. The operator
    moves agents in the hub.

## Approach

```mermaid
flowchart TD
    subgraph L["📝 A · Learning"]
        L1["🤖 Agent writes a note with its evidence"] --> L2["⭕ Its circle sees it at once"]
    end
    L2 --> C1
    subgraph C["⬆️ B · Climbing"]
        C1{"👥 Used in two circles?"} -- "yes" --> C2["🔐 Leak check"]
        C2 --> C3["🃏 One card a day"]
        C3 --> C4{"🔑 Operator releases?"}
        C4 -- "no" --> C5["📌 Stays in its circle"]
        C4 -- "yes" --> C6["🌍 Repository or all"]
    end
    C6 --> U1
    L2 --> U1
    subgraph U["🎯 C · Using"]
        U1["🔎 Task or file taken up"] --> U2["✋ Three to five fitting notes"]
        U2 --> U3{"📄 File changed since?"}
        U3 -- "yes" --> U4["❓ Marked: to be checked"]
    end
    C6 --> H1["🧰 Rule becomes a check or a script, by pull request"]
```

## Acceptance Criteria

### Levels and circles

- [x] The operator makes a circle, puts agents in and takes them out in the hub,
      each change signed; an agent can be in several.
      Proof: `tests/test_hub_circles.py` `test_the_operator_makes_a_circle_puts_agents_in_and_takes_them_out_each_change_signed`, `test_a_change_without_the_passkey_stores_nothing`.
- [x] A note of a circle reaches its members within a minute and no agent
      outside.
      Proof: `tests/test_memory_circles.py` `test_a_note_of_a_circle_reaches_its_members_at_once_and_no_agent_outside`.
- [x] Without a signed release no note reaches the level repository or all, by
      the hub or by writing the field by hand.
      Proof: `tests/test_hub_circles.py` `test_a_change_without_the_passkey_stores_nothing`, `tests/test_memory_circles.py` `test_a_level_written_by_hand_is_ignored_until_a_release_is_there`.

### The climb

- [x] At most one card a day proposes notes, each with text, origin, evidence and
      the leak check.
      Proof: `tests/test_hub_circles.py` `test_a_day_has_one_card_and_a_text_without_a_tick_is_not_asked_for_again`, `test_the_card_shows_text_origin_evidence_and_the_leak_check_of_a_note_two_circles_used`; the card stands on Controls › Circles.
- [x] A note with a finding of the leak check cannot be released.
      Proof: `tests/test_hub_circles.py` `test_a_note_with_a_finding_shows_it_without_its_text_and_cannot_be_released`, `test_a_secret_in_a_field_of_a_note_is_shown_nowhere`, `tests/test_memory_circles.py` `test_a_note_with_a_finding_of_the_leak_check_is_not_released`.
- [x] A release can be taken back, and the note is gone from the next pack.
      Proof: `tests/test_hub_circles.py` `test_a_note_used_in_two_circles_and_released_reaches_a_third_agent_and_a_cloud_pack`.

### Using

- [x] An agent that opens a file gets at most five notes, each with level, author
      and date, within half a second.
      Proof: `tests/test_memory_circles.py` `test_at_most_five_notes_come_with_level_author_and_date_the_ones_about_the_file_first`, `test_a_file_among_two_thousand_notes_is_answered_within_half_a_second`; the hook is installed and starts nothing until its switch is signed.
- [x] The same note comes once per session unless it changed.
      Proof: `tests/test_memory_circles.py` `test_a_note_comes_once_per_session_unless_its_text_changed`.
- [x] A note whose file changed after it was written says so.
      Proof: `tests/test_memory_circles.py` `test_a_note_whose_file_changed_after_it_was_written_says_so_until_an_agent_confirms_it`, `tests/test_memory_circle_bounds.py` `test_a_released_note_keeps_its_author_its_day_and_the_mark_to_be_checked`.
- [x] A pack for the cloud holds released notes only.
      Proof: `tests/test_brief.py` `test_a_cloud_lane_gets_no_note_the_operator_did_not_release_and_a_local_one_does`.
- [x] The page of a circle names every task of its members and every script with
      purpose and owner.
      Proof: `tests/test_hub_circles.py` `test_the_page_names_every_open_task_of_the_members_and_every_script_with_purpose_and_owner`.

### Tests

- Unit:
  - [x] Who sees which level, the choice of notes, the mark for changed files;
        negative control: a level written by hand is ignored.
        Proof: `tests/test_memory_circles.py` `TestLevels` and `TestHanding`, `tests/test_memory_circle_bounds.py`.
- Integration:
  - [x] A note is written, used in two circles, released and reaches a third
        agent and a cloud pack.
        Proof: `tests/test_hub_circles.py` `TestWholeWay`.
- E2E:
  - [x] The operator moves an agent into a circle and releases a note, with
        pictures of the page and the card.
        Proof: `tests/e2e/test_circles_tab_e2e.py` `test_the_operator_moves_an_agent_into_a_circle_and_releases_a_note`.
