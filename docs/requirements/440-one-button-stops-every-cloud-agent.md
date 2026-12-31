# 440 - One Button Stops Every Cloud Agent

## User Story

If fifteen agents do something wrong at the same time, nobody opens fifteen
windows fast enough. After this change one button stops them all: GitHub takes
no more changes from them at once, and each agent reads the order to put its
work down. The page shows who has really stopped, and one click lets them go
on.

As the operator, I want to stop all cloud agents with one signature, so that a
mistake costs minutes and not a night.

## Decisions (operator-confirmed 2026-12-23, answer `7f7d76f226e66fd7` checked by the coordinator; do not re-litigate)

1. **An emergency stop belongs to the first version.**

## Decisions of this document (operator-confirmed 2026-12-23, answer `c00f9b982be2fa6a`; do not re-litigate)

1. **Two layers**: a rule on GitHub that stands ready in every repository of
   the list (436) and is switched on in one step closes every branch, whose
   name no longer tells an agent, for everybody but the operator. Beside
   it each agent gets the order to stop as a message (435). The first works at
   once and against an agent that does not listen, the second ends the work.
2. **It loses nothing**: branches, pull requests and sessions stay. Rejected:
   taking the write right from the GitHub user, which has to be given again in
   every repository.
3. **Signed, without a second question**: one passkey signature stops and one
   lets go on.
4. **Honest about its reach**: the button does not end a session on claude.ai,
   because no documented way does that from outside. The page says so and
   links the place where a project is paused.
5. **Stop beats everything**: a stopped agent answers no message but the one
   that lets it go on, and no round starts while the stop is on.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛑 A · Stop"]
        A1["🔏 One signature"] --> A2["🔒 GitHub closes the agents' branches"]
        A1 --> A3["📨 Stop order to every agent"]
        A2 --> A4["👁️ Page: closed repositories, stopped agents"]
        A3 --> A4
        A4 --> A5{"🧪 Tests green?"}
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> B1
    subgraph B["▶️ B · Go on"]
        B1["🔏 One signature"] --> B2["🔓 Branches open, order to go on"]
    end
    B2 --> C1["🧑‍🚀 Test agent stops and goes on"]
    C1 --> CF{"💬 Operator feedback?"}
    CF -- "✏️ changes" --> A1
    CF -- "👍 fits" --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### Stop

- [x] One signature switches the rule on in every repository of the list and
      sends one stop order per open agent; a repository that does not answer
      is named and tried again.
      Evidence: tests/test_cloud_orders.py,
      test_a_stop_closes_the_branches_tells_every_agent_and_go_opens_them and
      test_a_repository_that_does_not_answer_is_named_and_tried_again_and_keeps_no_message_back;
      tests/test_cloud_rules.py, test_stop_and_go_switch_every_repository.
- [ ] A push to a branch of an agent is refused by GitHub while the stop is on, and
      a push of the operator is not.
- [x] `cloud-agent` ends the work of its agent at the next call and writes
      `stopped` into its status.
- [x] `cloud_round.py` starts nothing while the stop is on.
- [x] The page names stopped agents, those that have not read the order yet,
      and the link to pause a project.
      Evidence: tests/test_cloud_orders_page.py; tests/e2e/test_cloud_orders_e2e.py,
      test_chromium_the_box_of_a_stop_fits_at_each_width_light_and_dark.

### Go on

- [x] One signature opens every branch again, and the agents read the order to
      go on.
- [x] A stop pressed twice, or in the middle of going on, ends in the state of
      the last signature.

### Tests

- Unit:
  - [x] Switching over all repositories with one that does not answer, twice,
        and in both directions; the tool under a stop order.
- Integration:
  - [x] Hub and host on a stand-in for GitHub: stop, state, go on.
        Evidence: tests/test_cloud_whole_way.py,
        test_a_stop_ends_the_work_shows_on_the_hub_and_go_on_lets_the_agent_work_again.
- E2E:
  - [x] The button in Chromium at three widths with the keyboard alone.
        Evidence: tests/e2e/test_cloud_orders_e2e.py,
        test_chromium_the_keyboard_alone_stops_every_agent_and_lets_them_go_on_at_each_width.
  - [ ] The test agent of 442 under a real stop.
