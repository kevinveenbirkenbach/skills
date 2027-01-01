# 468 - A Cloud Agent Checks Before It Hands In

## User Story

As the operator, I want every cloud agent to work in the same five steps and to prove its own work before it hands in a package, so that a line gets packages of one quality and my laptop is spared.

## Decisions

Operator, 24 December 2026, message 538bb33fa417c9b1:

1. **Five steps in one order:** requirement document, implementation, static and quality tests, package with a word that it is built, end to end tests.
2. **Every static gate of its repository** runs before a package is handed in.
3. **Skills and lenses.** Where it can, the agent takes the skills of this repository and runs the lenses: architecture, design, security and the others, MEDUSA, and everything the `quality` program checks.
4. **End to end tests under one hour** are run by the agent as well. Longer ones are run by the line.
5. **The line still reviews.** Its own readers go over every package.
6. ~~**15 places, and more while agents only test.** The start is with 15 agents. Each agent that has reached its end to end tests opens one more place, because it hardly uses the model then. There are never fewer than 15 places.~~ Superseded by [480](480-the-board-steers-all-work.md), which allows 25 remote agents at once.
7. **The one who orders the work writes the test requirements:** the line manager, or whoever starts the agent.
8. **It holds from the sign-in to the new account on.** EOC coordinates.
9. **A skill keeps the procedure,** so that it is followed every time.

## Approach

```mermaid
flowchart TD
    subgraph L["👥 Line"]
        O["📋 Order with Requirement, Static, E2E, Minutes"]
        R["🔎 Own readers, join, long end to end tests"]
    end
    subgraph A["☁️ Cloud agent"]
        S1["📝 1 Requirement"] --> S2["🧩 2 Build"] --> S3{"🧪 3 Static, quality, MEDUSA, lenses"}
        S3 -- "🔴 repair" --> S2
        S3 -- "🟢 or named as open" --> S4["📦 4 Package, e2e running"]
        S4 --> S5{"🎭 5 Under one hour and possible here?"}
        S5 -- "yes" --> T["▶️ Run, repair, next version"]
    end
    O --> S1
    S4 --> F["➕ One more place"]
    S5 -- "no" --> R
    T --> R
```

- The five steps stand once, in `procedure.md` beside `package.md` of `kvb-org-parallel`. The start text of an order points to that page at a fixed commit.
- `package.json` gets `checks`, with `static`, `quality`, `medusa` and `lenses`, each `passed`, `failed` or `not run`, and `e2e`: `not run`, `running`, `passed`, `failed`, `line` or `none`. `package_duty.py` holds these rules, `package_norm.py` asks it.
- `package_norm.py order` takes the four lines of the order and refuses one that lacks them.
- The first change brings the procedure, the order and the package. The places and the security check follow in one of their own: the hub does not read packages yet, so nothing tells it which agent tests, and a new range of the security check gets a reader for security alone.

## Known Limits

- `checks` and `e2e` are the word of the agent. They sort packages and open places, they prove nothing. The proof is the review of the line and the run on GitHub.
- The security check for cloud sessions takes its range from an open pull request, so that no agent picks a smaller one. An agent that hands in a package has none. Its range is therefore the `base` of the order, which the line has written, never one the agent names, and with it everything since the work left the default branch: an order can widen the range, never narrow it.
- An agent without Docker cannot run every end to end test. It says so, and the line runs them.
- The place of a finding is known by the name of the file and the line, `door.py:41`. One that is told in other words is not seen. Without `PRIVATE.md` in the folder nothing can be compared, and the check says so.

## Acceptance Criteria

### Procedure

- [x] `procedure.md` holds the five steps, and `package.md`, `rounds.md`, `cloud.md` and the start text of an order point to it.
- [x] The start text of an order names the page at a full commit id and stays within 6144 bytes together with its task.
- [x] The skills come from that commit only, and the package names it.

### Order

- [x] An order without one of the lines `Requirement`, `Static`, `E2E` and `Minutes` is refused, and the missing line is named. `none` with a reason is a valid value.
- [x] `Minutes` is one whole number of minutes or `unknown`; `about` may stand before it and a remark behind it. Hours, a range and a line that stands there twice are refused. From 60 on, and with `unknown`, the start text tells the agent that the line runs the end to end tests.

### Package

- [x] A package is broken without `checks` or `e2e` or with an unknown word in them, and in the state `ready` also with `not run` and no reason in `EVIDENCE.md`.
- [x] A `ready` package with a `failed` check or failed end to end tests is broken; the agent hands it in as `working` or `proposal` instead.
- [x] `e2e` is `line` or `none` only with a reason in `EVIDENCE.md`, and `tests` counts the skipped ones.
- [x] A `ready` package with more failed tests than before the change, or with nothing but skipped ones, is broken.
- [x] The base and the commit of the skills in the package are those of the order.
- [x] The security check takes the `base` of the order when the order asks for a package, says so in its output, and takes no base from the agent. Without an order it asks for the pull request as today.
      Evidence: tests/test_security_cloud_range.py,
      test_the_base_of_an_order_bounds_the_range_without_a_pull_request,
      test_a_base_of_an_order_only_widens_the_range_so_one_after_the_work_hides_nothing,
      test_no_words_of_the_agent_name_a_base and
      test_a_base_of_an_order_nobody_can_fetch_leaves_the_result_open.
- [x] Findings of MEDUSA and of the security lens stand in `PRIVATE.md` only; a place of one in another file makes the package broken.

### Places

- ~~The number of places is 15 plus the agents whose newest package says `e2e` is `running`, and never below 15.~~ Superseded by [480](480-the-board-steers-all-work.md), which allows 25 remote agents at once.
- ~~An agent counts as testing for at most 60 minutes per version. After that its extra place is closed again.~~ Superseded by [480](480-the-board-steers-all-work.md), which allows 25 remote agents at once.
- [x] The operator's stop closes all places at once.
      Evidence: tests/test_cloud_waiting.py,
      test_the_emergency_stop_and_a_missing_or_broken_source_start_nothing;
      tests/test_cloud_round.py,
      test_nothing_starts_while_the_stop_is_on_or_cannot_be_read.

### Tests

- [x] Unit: one broken order and one broken package per rule above, each with a counter-check.
- ~~Unit: the places with none, one and many testing agents, with one past its hour, and with the stop.~~ Superseded by [480](480-the-board-steers-all-work.md), which allows 25 remote agents at once.
- [x] Integration: an order built by `package_norm.py order` leads to a start text that names the page, the commit and the four lines.
- [ ] E2E: one real cloud agent goes through all five steps on a small task, and its package passes the check.
