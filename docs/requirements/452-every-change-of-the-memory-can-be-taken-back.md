# 452 - Every Change of the Memory Can Be Taken Back

## User Story

The notes of the agents lie in a folder without a history. An agent that
overwrites a note destroys the old one, and nobody sees it. The backup to the
USB stick copies the whole home folder, but only while the stick is plugged in.

As the operator, I want every change of the memory kept and any earlier state
brought back from the hub, so that a wrong note or a broken disk costs
nothing.

## Decisions (operator-confirmed 2026-12-23; do not re-litigate)

1. **Backups of the learning** are wanted, and tools that exist are looked at
   first (chat and answer `934d229b586a649c`).
2. **History on the laptop and an encrypted copy outside it, incremental and
   configurable, into a target folder** (answer `3b0457e655910e27`).

## Decisions of the agent (the first five shown on that card)

1. **Git keeps the history.** A job looks every five minutes and commits what
   changed, one commit per agent that wrote. The history lies outside the
   folder, so no agent reads or changes it by accident.
2. **restic makes the copy**, encrypted before it leaves the laptop. After the
   first run it writes only the parts that changed. The key stays in the keyring
   of the laptop and in the operator's password safe.
3. **What is kept**: the memory folders of all projects, the handovers, the
   circles and the releases of
   [451](451-what-one-agent-learns-reaches-the-others.md).
4. **Bringing back is a change like any other**: the old text becomes the newest
   version, so nothing is lost by it either. It needs the passkey.
5. **A backup counts only after a restore**: once a week the job brings one note
   back from the target and compares it.
6. **What can be set in the hub**: the target folder, how often, how many states
   stay, and a pause. The target is a folder of the laptop, of a mounted disk or
   of the operator's server over SSH. Several targets are possible. Start values:
   once a day, seven days, four weeks, twelve months. Until a target is set, only
   the history runs, and the page says so.
7. **A target that is away is no fault**: a disk that is not plugged in is tried
   again at the next run, and the page shows the age of the newest copy.

What exists and why it was not taken, read on 2026-12-23:

| Tool | What it does | Why not |
| --- | --- | --- |
| enclaude | Encrypted history of `~/.claude`, brings back the whole folder | 21 stars, no release, no single note |
| clync | Encrypted copy to git, a folder or S3 | 1 star, no way back described |
| Memoria | Snapshots, branches and rollback of a memory | Needs its own database, notes are no files any more |
| Letta | Memory as files in git | Works only with its own agents |

git and restic are old, widely used and installed on the laptop already.

## Approach

```mermaid
flowchart TD
    subgraph N["📝 A · On the laptop"]
        N1["🤖 Agent changes a note"] --> N2["⏱️ Every five minutes: commit"]
        N2 --> N3["🕰️ History outside the folder"]
    end
    N3 --> S1
    N3 --> R1
    subgraph S["🔐 B · Outside the laptop"]
        S1["📦 As often as set: only what changed, encrypted"] --> S2["🎯 Target folder: disk or own server"]
        S2 --> S3{"🧪 Weekly: one note brought back, equal?"}
        S3 -- "no" --> S4["🚨 Card"]
    end
    subgraph R["↩️ C · Bringing back"]
        R1["🔎 Hub shows the versions of a note"] --> R2["🔑 Passkey"]
        R2 --> R3["📝 Old text becomes the newest version"]
    end
```

## Acceptance Criteria

### History

- [x] A changed, a new and a deleted note stand in the history at most five
      minutes later, with the agent that wrote it.
      Proof: `tests/test_memory_history.py` `test_a_changed_a_new_and_a_deleted_note_stand_in_one_commit_per_agent_that_wrote`; `kvb-memory-history.timer` looks every four minutes.
- [x] A run without a change makes no commit.
      Proof: `test_a_round_without_a_change_makes_no_commit`.
- [x] A note with a finding of the leak check is kept on the laptop, is not
      copied outside, and the hub names it without its text.
      Proof: `tests/test_memory_copy.py` `test_a_note_with_a_secret_or_one_the_check_cannot_read_never_reaches_the_copy_even_once_it_was_there`, `tests/test_hub_notes.py` `test_a_secret_in_a_note_is_named_and_never_shown`.

### Copy outside

- [x] What arrives in the target cannot be read there: neither text nor file
      names.
      Proof: `tests/test_memory_copy.py` `test_the_copy_holds_neither_text_nor_names_in_the_clear_and_the_key_brings_the_note_back`, with the real restic.
- [x] A second run after one changed note writes less than a tenth of the first.
      Proof: `test_a_copy_after_one_changed_note_writes_less_than_a_tenth_of_the_first`.
- [x] Target folder, interval and number of kept states are set in the hub with the
      passkey and hold for the next run; a folder that cannot be written is
      refused with the reason.
      Proof: `tests/test_hub_notes.py` `test_signed_settings_reach_the_copies_and_a_refused_target_fails_the_job_with_its_reason`, `tests/test_memory_copy.py` `TestSetting`.
- [x] A copy older than twice the interval or a failed weekly restore becomes a
      card.
      Proof: `tests/test_hub_notes.py` `TestCards`.
- [x] Without a target the history on the laptop goes on.
      Proof: `test_without_a_target_the_history_goes_on_and_nothing_is_copied`.

### Bringing back

- [x] The hub lists the versions of a note with time and agent and shows what
      changed.
      Proof: `tests/test_hub_notes.py` `test_every_version_of_a_note_is_listed_with_its_agent_and_what_it_changed` and `TestPage`.
- [x] One note, or the whole memory of a point in time, comes back with one
      passkey, and the state before it stays in the history.
      Proof: `tests/test_hub_notes.py` `test_a_signed_version_comes_back_through_the_runner_and_the_wrong_text_stays_in_the_history`, `tests/test_memory_history.py` `test_the_whole_memory_of_a_point_in_time_comes_back`.

### Tests

- Unit:
  - [x] New, changed, deleted, unchanged, and two agents in one round.
        Proof: `tests/test_memory_history.py`.
- Integration:
  - [x] History, encrypted copy and restore run once with a folder as the server;
        a flipped byte in the copy is found.
        Proof: `test_a_flipped_byte_in_the_copy_is_found_and_said_until_the_copy_is_whole_again` and `TestBringingBack` in `tests/test_memory_history.py`.
- E2E:
  - [ ] The operator brings a note back in the hub, with pictures.
