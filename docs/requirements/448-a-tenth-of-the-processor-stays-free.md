# 448 - A Tenth of the Processor Stays Free

## User Story

The laptop ran at its limit for hours, and every click of the operator waited
behind the agents. The queue tried to hold back, but most of the work never
passes the queue: the sessions themselves, their searches, their small tests.
After this change the agents together get what the rest of the machine leaves,
so a tenth of the processor is always free and the desktop answers at once.

As the operator, I want the load to settle with a reserve of at least ten
percent, so that I can work while many agents work.

## Decisions (from the task, 2026-12-23)

The operator asked for a better way to manage the load, with at least 10
percent in reserve; the coordinator turned it into these four:

1. **Every start**: the agents always start under such a limit, also after the
   editor was restarted.
2. **A regulator**: a small program moves the limit so that the whole machine
   stays at or below 90 percent.
3. **Everything counts**: work outside the queue counts too, so the queue
   stops granting on the measured total.
4. **One value**: the reserve is one value in the Controls of the hub.

## Decisions of the agent (not confirmed)

1. **The value exists already**: the reserve is what lies above the level
   "upper" of the processor in the Controls
   ([083](083-self-tuning-queue.md)). The queue follows the same level. Rejected: a
   value of its own, which could contradict the first one.
2. **No guessing**: every ten seconds the regulator measures what the machine
   and the agents used. The agents get the level less what the rest used.
   Rejected: small steps up and down, which need minutes after each change.
3. **A floor**: the agents keep a quarter of the cores also when the rest
   needs more. The machine can then exceed the level, but no agent stands
   still. Rejected: no floor, since a large container would stop all sessions.
4. **Containers count as the rest**: the queue decides about them before they
   start. Rejected: limiting them too, which needs root.
5. **The editor shares the limit**: sessions started inside the editor cannot
   be told apart from it. Sessions of `claude-scope`
   ([328](328-agents-outside-the-editor.md)) have their own group.
6. **It gives back**: when the regulator ends, the limits go. Rejected:
   leaving the last one, which nobody would adjust any more.
7. **The queue stays as it is**: it already measures the whole machine, not
   its own jobs.
8. **Two groups, one share each at least**: a group gets what the other leaves
   and never less than an equal part. When an idle one wakes up, both together
   exceed the level for one round of ten seconds. Rejected: a share by past use,
   under which a group that was idle stayed small for good.
9. **It replaces a limit set by hand** on the same groups, and none is left when
   it ends.

## Approach

```mermaid
flowchart TD
    subgraph A["📏 A · Measure, every 10 seconds"]
        A1["🖥️ Whole machine"] --> A3["🧮 Rest = machine less agents"]
        A2["🤖 Agents"] --> A3
    end
    A3 --> B1
    subgraph B["🎚️ B · Set"]
        B1["📉 Agents get: upper level less rest"] --> B2{"🧱 Below a quarter of the cores?"}
        B2 -- "yes" --> B3["🛟 A quarter"]
        B2 -- "no" --> B4{"↔️ Less, or half a core more?"}
        B3 --> B4
        B4 -- "yes" --> B5["⚙️ systemd sets the quota"]
        B4 -- "no" --> A1
        B5 --> A1
    end
    B5 --> D1["🏁 At least the reserve stays free"]
```

## Acceptance Criteria

### The limit

- [x] With a level of 90 on 20 cores and 6 cores used by the rest, the agents
      get 12 cores; with 13 and with 19 they get 5.
- [x] A busy group gets what an idle one leaves; when that one wakes up, both
      have an equal part within four rounds.
- [x] A scope that starts later gets its quota in the next round.
- [x] A change of the level in the Controls holds in the next round, without a
      restart.

### Around it

- [x] `make install` enables the service and starts it with the new code.
- [x] When the service ends, no quota is left on the agents
      (`tests/test_cpureserve.py`,
      `test_no_quota_is_left_once_the_service_ended_whatever_ended_it`).
- [x] `cpureserve.py show` measures once and changes nothing.
- [ ] On the operator's machine the processor stays at or below the level for
      an hour of normal work, apart from peaks of less than a minute.

### Tests

- Unit:
  - [x] `tests/test_cpureserve.py` is green.
- Integration:
  - [x] `tests/test_claude_scope.py` installs the service into a temporary
        home and shows the calls to systemd.
- E2E:
  - [ ] One hour of measured load on the operator's machine after the
        install.
