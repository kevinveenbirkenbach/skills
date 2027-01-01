# 439 - A Handover Before the Account Is Full

## User Story

When an account has used up its week, all its agents stop in the middle of a
sentence, and what they knew is gone. After this change the hub asks them at
80 percent to pack their things: what is done, what is missing, what is
private. When a green tick stands at every name, the next account goes on
where the last one stopped.

As the operator, I want every cloud agent to hand over before its account is
full, so that no work is done twice.

## Decisions (operator-confirmed 2026-12-23, answer `7f7d76f226e66fd7` checked by the coordinator; do not re-litigate)

1. **By button and by itself**: the operator asks one agent, an account or all
   of them; at 80 percent of the week the hub asks the account by itself.
2. **A green tick per agent** shows that its handover has arrived.
3. **Files go to Nextcloud** (answer `f1378ef45569addd`).

## Decisions of this document (operator-confirmed 2026-12-23, answer `c00f9b982be2fa6a`; do not re-litigate)

1. **One package, four parts**, the form the agents of 2026-12-22 already
   used: `HANDOVER.md` (done, missing, next step, commands), `PRIVATE.md`
   (open security points), `changes.patch` (what is not pushed) and `notes/`.
2. **A folder that only takes**: the agents drop their package into a share of
   the operator's Nextcloud that shows nothing to them, so no agent reads the
   package of another one.
3. **The password never enters a session**: it is a network secret of the
   cloud environment, which its proxy adds to requests for this one host.
   Rejected: the password in the task text, where every log keeps it.
4. **Green means checked**: the laptop fetched the package, its checksum is
   the one in the agent's status comment, all four parts are there, and the
   named commit stands on GitHub. Until then the page says what is missing.
5. **The share counts as measured** (438). An account without a measurement
   is never asked by itself, and the page says so.
6. **Asked once a week per account**; an agent that comes later is asked on
   its own.
7. **`PRIVATE.md` stays on the laptop**: it never goes to GitHub, into a card,
   a commit or the radio. The agent on the laptop reads the package, repairs
   what is private, and puts the rest into the task of the next cloud agent.
8. **Packages are foreign data**: only the four parts are unpacked, no links,
   no paths outside, at most 100 MB, and nothing from them is run.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📦 A · Pack"]
        A1["🔋 80 percent, or the button"] --> A2["📨 Handover message to each agent"]
        A2 --> A3["🧳 cloud-agent handover: pack, push, upload"]
    end
    A3 --> B1
    subgraph B["🖥️ B · Check"]
        B1["📥 Laptop fetches the package"] --> B2{"🧾 Checksum, parts, commit?"}
        B2 -- "🔴 no: name what is missing" --> A2
        B2 -- "🟢 yes" --> B3["✅ Green tick"]
    end
    B3 --> C1["🧑‍💻 Agent on the laptop writes the next task"]
    C1 --> C2{"🧪 Tests green, test agent handed over?"}
    C2 -- "🔴 no: fix" --> A1
    C2 -- "🟢 yes" --> CF{"💬 Operator feedback?"}
    CF -- "✏️ changes" --> A1
    CF -- "👍 fits" --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### Pack

- [x] `cloud-agent handover` refuses a package without one of the four parts
      and names it.
- [ ] The upload works while the session itself holds no password: neither
      environment, files nor output show one.
- [x] The status comment names size and checksum of the package, and no text
      from it.
      Evidence: tests/test_cloud_whole_way.py,
      test_a_package_of_the_tool_goes_over_the_share_and_turns_green_on_the_laptop.

### Check

- [x] The tick turns green only when checksum, parts and commit fit; each
      other case shows its reason.
      Evidence: tests/test_cloud_packages.py, test_what_the_status_says_must_fit_the_file,
      test_a_package_that_is_not_exactly_the_four_parts_is_refused and
      test_a_commit_that_is_not_on_github_is_refused_unloaded_until_it_is_there.
- [x] A package with a link, a path outside, a foreign file or more than
      100 MB leaves nothing outside its folder.
- [x] The folder of the packages is readable for the owner alone.

### By itself

- [x] An account measured at 80 percent is asked once in its week, and an
      agent that starts later is asked on its own (unit,
      `tests/test_cloud_full.py`).
- [x] An account without a measurement is not asked, and the page says why.
      Evidence: tests/test_cloud_full.py,
      test_an_account_without_a_measurement_of_this_week_is_named_and_not_asked;
      tests/test_cloud_board.py,
      test_a_share_shows_with_its_age_and_reset_and_a_missing_or_outdated_one_never_as_a_number.

### Tests

- Unit:
  - [x] Packing, checksum, every refusal of the reader, the 80 percent rule at
        79, 80 and without a measurement, the second request of a week
        (`tests/test_cloud_agent.py`
        `test_a_handover_holds_exactly_the_agreed_files`,
        `tests/test_cloud_packages.py` and `tests/test_cloud_full.py`).
- Integration:
  - [x] Tool, stand-in share and reader: a package goes around and turns
        green.
        Evidence: tests/test_cloud_whole_way.py,
        test_a_package_of_the_tool_goes_over_the_share_and_turns_green_on_the_laptop.
- E2E:
  - [ ] The test agent of 442 hands over and gets its tick.
