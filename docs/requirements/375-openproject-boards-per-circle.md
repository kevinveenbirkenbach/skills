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

- [ ] The host config lists two stubbed instances, `private` and
      `business`; one timer run brings the ticked projects of both onto
      the board, each row naming its instance.
- [ ] A single-instance host file of today is moved once into the list as
      `default` and renamed with `.imported`; its rows keep showing.
- [ ] A token of one instance is never sent to the other (the stub of
      `business` records no `Authorization` of `private`).
- [ ] The same work package id on two instances gives two distinct rows.

### Default per circle

- [ ] The circle editor shows a default instance and project per circle;
      saving it without the passkey proof is refused with 400.
- [ ] A task for a person raised in the WG circle creates a work package
      in the WG circle's project and no other (stub request log).
- [ ] A subcircle without a default creates in its parent's project.
- [ ] A circle without a default, own or inherited, refuses the create and
      names the circle; no stub records a request.
- [ ] A task raised from a channel message with two circles holding the
      assignee lands in the narrower one.

### Override

- [ ] A task with an override creates in the override's instance and
      project, not the circle's default.
- [ ] The assignee is the person's `openproject` identity on the target
      instance; without one the work package is unassigned and the card
      says so.

### Tests

- Unit:
  - [ ] `tests/test_hub_circle_boards.py`: target resolution (own,
        inherited, override, narrowest circle, tie by order, none);
        negative control: a fallback to the first instance fails.
  - [ ] Host config migration and source ids with the instance; negative
        control: an id without the instance collides and fails.
- Integration:
  - [ ] Two stubbed OpenProject APIs through `client/openproject.py`: read
        both, create one signed work package on the right one, the other
        stub records nothing.
- E2E:
  - [ ] `tests/e2e/test_circle_boards_e2e.py` (`make e2e`): set circle
        defaults, raise a task in two circles and one with an override,
        see each on its board; screenshots at 1920 and 390.
