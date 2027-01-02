# 375 - OpenProject Boards per Circle

## User Story

As the operator, I want each circle to name its OpenProject instance and
project, so that a task for a person raised in my private, WG or business
circle lands on that circle's board without me picking a board every
time, while I can still send a single task elsewhere.

## Decisions (operator-confirmed 2026-12-15; do not re-litigate)

1. **Several instances, several boards**: the hub works with several
   OpenProject instances and several boards or projects on each, for
   example private, WG and business.
2. **A default per circle**: each circle of 373 names a default instance
   and project.
3. **The raising circle decides**: a task for a person goes to the board of
   the circle it is raised in.
4. **Per-task override**: a single task may name another instance and
   project. Rejected: a board per channel; a picker every time.
5. **Instances in the host config** (proposal, operator confirms with this
   card): today `client/openproject_sources.py` holds one instance
   (`HOST_DEFAULTS` `url`, `projects`, `boards`). It becomes a list of
   named instances, each with `name`, `url`, `projects` and `boards`; the
   token stays per URL in the keyring (`lookup_argv` already keys by URL).
   An existing single-instance file moves once into the list as `default`
   and is renamed with `.imported`, like `humans.json` in 192. Source ids
   gain the instance: `<instance>:project:<id>` and `<instance>:board:<id>`
   (`SOURCE_ID` in `kvb_orchestrator/openproject.py`). Rejected: one host
   file per instance (one timer and one discovery menu per instance).
6. **Which circle a task is raised in** (proposal, operator confirms with
   this card): the circle view it is created in; for a task raised from a
   channel message (373), the narrowest circle of that channel holding the
   assignee, and on a tie the channel's first circle in its signed order.
7. **Inherited default** (proposal, operator confirms with this card): a
   subcircle without its own default uses its nearest parent's.
8. **No default, no write** (proposal, operator confirms with this card):
   when neither the circle nor a parent names a default and the task has
   no override, creating it is refused with a message naming the circle;
   the hub never falls back to another board.
9. **Write as a signed job** (proposal, operator confirms with this card):
   creating the work package is a signed job like a Save of 151 and a drop
   of 152, run by `client/openproject.py` on the named instance; the
   assignee is the person's `openproject` identity on that instance (192),
   and its value names the instance (`<user id>@<instance>`). A person
   without an identity on that instance gets the task unassigned, with a
   note on the card.
10. **External agents and humans use it too**: proposals of external
    colleagues such as walle (372 decision 6) land on the board of the
    circle they are raised in, by the same rule.
11. **Files** (proposal, operator confirms with this card):
    `client/openproject.py`, `client/openproject_sources.py`,
    `kvb_orchestrator/openproject.py`, `kvb_orchestrator/circles.py` (of
    373), `people.py`, `sourceediting.py`, `tasking.py`, `view.py`,
    `templates/openproject.js`, `templates/page-openproject.js`.

## Proposed, not confirmed yet

- **12. The default instance keeps its ids.** It stays
    in `openproject.json` until the operator names the first further one
    with `pick --name`; only then the list `openproject-instances.json`
    exists. Its ids stay `project:1` and `OP#123`, so no kept tick, filter
    or mapping breaks; those of a further one carry its name:
    `op:business:project:1`, `OP@business#123`.
- **13. Cards of a further instance are read-only.**
    The hub raises tasks there and shows them; a change of an existing one
    happens in that OpenProject, which the card opens. Large tasks of the
    agents (453) stay on the default instance, and its settings say so.
- **14. The rule lives in the form.** The form works
    out the target from the circle and shows it before the passkey; the
    passkey signs the concrete instance and project. Hub and host refuse
    every project of that instance that is neither ticked nor holds a card
    the hub shows, by the rule every new work package follows today.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
        P2 -- "🤖 yes" --> P3{"⭕ 373 circles on master?"}
        P3 -- "⏳ not yet" --> P4["⏸️ Wait for 373"]
        P4 --> P3
    end
    P3 -- "🟢 yes" --> A1
    subgraph A["🏢 A · Several instances"]
        A1["📂 Named instances in the host config, one-time move"]
        A2["🆔 Source ids with the instance"]
        A1 --> A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on the discovery menu?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["⭕ B · Default per circle"]
        B1["🎯 Circle default, inherited by subcircles"]
        B2["📝 Signed create on the raising circle's board"]
        B3["🔀 Per-task override"]
        B1 --> B2 --> B3 --> B4{"🧪 E2E green, negative controls red?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Several instances

- [x] The host config lists two stubbed instances, `private` and
      `business`; one timer run brings the ticked projects of both onto
      the board, each row naming its instance.
      Evidence:
      `test_one_run_reads_both_and_each_token_reaches_its_own_instance_only`;
      the card says OP and the name of its instance,
      `test_the_board_shows_both_instances` in the browser.
- [x] A single-instance host file of today is moved once into the list as
      `default` and renamed with `.imported`; its rows keep showing.
      Evidence:
      `test_the_first_further_instance_moves_the_file_of_today_into_the_list`.
      The move happens when the first further instance is named, see
      decision 12.
- [x] A token of one instance is never sent to the other (the stub of
      `business` records no `Authorization` of `private`).
      Evidence: the same run of
      `test_one_run_reads_both_and_each_token_reaches_its_own_instance_only`
      reads what each stub was sent;
      `test_two_instances_never_share_an_address_and_so_never_a_token`.
- [x] The same work package id on two instances gives two distinct rows.
      Evidence:
      `test_the_same_id_on_two_instances_is_two_cards_and_only_the_first_one_can_be_written_from_its_card`.

### Default per circle

- [x] The circle editor shows a default instance and project per circle;
      saving it without the passkey proof is refused with 400.
      Evidence:
      `test_the_operator_gives_a_circle_its_project_on_a_further_instance`
      by mouse and by keyboard;
      `test_the_project_of_a_circle_is_kept_only_with_the_passkey` holds
      the refusal without a proof.
- [x] A task for a person raised in the WG circle creates a work package
      in the WG circle's project and no other (stub request log).
      Evidence:
      `test_a_signed_task_lands_on_the_instance_and_project_it_names_and_on_no_other`;
      the browser test reads the signed target.
- [x] A subcircle without a default creates in its parent's project.
      Evidence:
      `test_a_circle_names_its_project_and_one_without_takes_the_one_around_it`;
      the concrete target is what the passkey signs.
- [x] A circle without a default, own or inherited, refuses the create and
      names the circle; no stub records a request.
      Evidence:
      `test_without_a_project_it_goes_nowhere_and_the_circle_is_named`; in
      the browser the button stays off and no job is made.
- [x] A task raised from a channel message with two circles holding the
      assignee lands in the narrower one.
      Evidence:
      `test_a_channel_message_raises_it_in_the_narrowest_circle_that_holds_the_person`
      and `test_a_channel_message_becomes_a_task_of_the_narrower_circle` in
      the browser; for somebody in the circle through a mirrored group
      `test_a_person_who_is_in_a_circle_through_a_mirrored_group_counts_there`.

### Override

- [x] A task with an override creates in the override's instance and
      project, not the circle's default.
      Evidence:
      `test_the_project_of_one_task_wins_over_the_one_of_its_circle`, and
      the browser test shows the line of the override.
- [x] The assignee is the person's `openproject` identity on the target
      instance; without one the work package is unassigned and the card
      says so.
      Evidence:
      `test_a_person_is_the_user_of_that_instance_and_of_no_other`; the
      signed task carries the assignee, and the form says before the passkey
      when nobody is assigned. The card of the work package itself does not
      say why.

### Tests

- Unit:
  - [x] `tests/test_hub_circle_boards.py`: target resolution (own,
        inherited, override, narrowest circle, tie by order, none);
        negative control: a fallback to the first instance fails.
        Evidence: class `TestWhereATaskGoes`; each negative control was
        broken once and seen red.
  - [x] Host config migration and source ids with the instance; negative
        control: an id without the instance collides and fails.
        Evidence: classes `TestHostList` and `TestTwoInstances`, the id
        without its instance seen red.
- Integration:
  - [x] Two stubbed OpenProject APIs through `client/openproject.py`: read
        both, create one signed work package on the right one, the other
        stub records nothing.
        Evidence: class `TestSignedTask`.
- E2E:
  - [x] `tests/e2e/test_circle_boards_e2e.py` (`make e2e`): set circle
        defaults, raise a task in two circles and one with an override,
        see each on its board; screenshots at 1920 and 390.
        Evidence: every test by mouse and by keyboard at 390 and 1920 px;
        the instances are made up.
