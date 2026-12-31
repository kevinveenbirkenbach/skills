# 285 - Absolute and Flexible Queue Priority

## User Story

As the operator, I want to give agents, job kinds, subkinds and single jobs
either an absolute or a flexible queue priority, so that the jobs I care
about go first while the machine still stays busy inside the 80-90 % band
whenever their priority leaves room.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Two modes**: `absolute` and `flexible`; `normal` means no priority.
   - **Absolute**: the job enters as an override, and every
     non-priority, non-light job waits behind it for its whole runtime.
     Light kinds may still run beside it. This replaces the 300 s ramp hold
     of the 2026-12-07 hotfix for absolute jobs.
   - **Flexible**: the job leads the order and reserves its learned CPU and
     RAM share (the existing head reservation). Every other job backfills
     while the 80-90 % band has room.
   - Rejected: weighted CPU shares per agent (too much to tune); pausing
     running jobs for an absolute one (running jobs are never cut short);
     flexible as rank only (big priority jobs could be overtaken
     indefinitely).
2. **Scopes**: a rule matches any of agent, kind and subkind
   (`<kind>/<sub>`, requirement 270). A single job takes a mode of its own
   from the Start now button or `queue.py override`. Rejected: one global
   switch for all priority agents.
3. **Precedence**: a job's own mode beats every rule. Among the rules
   matching a job, the most specific decides: the one naming more of agent,
   kind and subkind, where a subkind counts as kind plus subkind. Among
   equally specific rules, the strictest wins (absolute over flexible over
   normal). The queue names the deciding rule. Rejected: an ordered
   first-match list (more to maintain).
4. **Several absolute jobs** run beside each other while the band has room;
   every non-priority, non-light job waits behind all of them. Rejected:
   one absolute job at a time.
5. **Start now** becomes a split button. The main part starts the job
   flexible, the default; the arrow on its right switches to absolute.
   `queue.py override ID` gets `--mode absolute|flexible`, default flexible.
6. **Configuration**: `priority_rules` in the queue config, a list of
   `{agent?, kind?, subkind?, mode}`. Today's `priority_agents` list
   migrates into it once. Skills becomes `flexible` (operator pick); any
   other listed name stays `absolute`. `priority_agents` exists only in the
   installed queue.py (hotfix 2026-12-07 11:22) and is ported into the
   repository with this change.
7. **UI in three places**, all writing the same rules:
   - the agent priority order (requirement 251): a three-state switch per
     agent row, Absolute / Flexible / Normal;
   - the queue tab settings: a "Priority" section listing every rule, with
     agent, kind and subkind pickers and the mode switch; kind and subkind
     rules are set only here;
   - the agent face context menu: Priority > Absolute / Flexible / Normal.

   Every queue job card shows a badge: 🔒 absolute, 🔀 flexible, none for
   normal. Its tooltip names the deciding rule. A waiting job's reason
   names the absolute job and rule it waits behind. The queue header's band
   gauge shows the room flexible priority leaves to other jobs.
8. **Order**: queue line, after 284.
9. **Priority profiles** (operator-confirmed 2026-12-10, card c7410147):
   - A profile is a named mode in `priority_profiles` of the queue config:
     `{name, lead, admit, others, ring}`. `lead`: the job leads the order
     or keeps its rank. `admit`: `override` (past band, slots and
     reservations; the hard guards still apply), `reserve` (reserves its
     learned footprint as a head) or `queue` (no reservation). `others`:
     `wait` (every non-light job without a profile waits behind it for its
     runtime) or `backfill` (others start while the band has room).
     `ring`: colour and line style for 305.
   - Presets: Absolute = lead, override, wait, gold solid; Flexible = lead,
     reserve, backfill, blue dashed. Normal stays "no profile". Presets are
     editable, not deletable; a reset restores them.
   - The operator adds, renames and removes own profiles, for example
     "Background" (no lead, queue, backfill, grey dotted). Rules, Start now
     and the agent cycle pick any profile by name; decisions 1, 5 and 7
     read "profile" where they say "mode".
   - Precedence (decision 3) ranks strictness `override` over `reserve`
     over `queue`, then `wait` over `backfill`; equal strictness falls back
     to the rule's specificity.
   - The profile editor sits in Controls › Queue, the one queue control
     point (card d12297dc), beside the strategy picker; one passkey save.
10. **Absolute = first, not alone** (operator-confirmed 2026-12-11, card
    b349d7f7): an absolute job still starts first, past the band, slots and
    reservations, and its footprint counts against the band like any active
    job's; every other job starts beside it while the band has room. Only
    `exclusive_kinds` run alone. This replaces the "every non-priority job
    waits" rule of decision 1 and the Absolute preset's `others: wait` of
    decision 9. Cause: with `agent=Stage 2.0` absolute, one Keycloak rerun
    held 19 jobs for its runtime while 32 GB RAM stayed free. Rejected: a
    flexible rule only (the next absolute rule stalls again), expiring
    absolute rules (the stall still lasts until expiry).
11. **Profile editor in Rules › Queue** (operator-confirmed 2026-12-11,
    cards 488a080b, c58b3c0f, da4296d6, b329848b; amends decision 9):
    - **Knobs**: every profile has four behaviour knobs and a look, each
      knob with a one-line plain meaning beside it:
      - *Order*: `leads` the queue or `keeps rank`.
      - *Admission*: `past band` (past band, slots and reservations; the
        safety guards still hold), `reserve` (reserves its learned
        footprint as a head) or `queue` (no reservation).
      - *Others*: `beside` (others start beside it within the band) or
        `alone` (every job without a profile waits for its runtime; the
        machine is its alone).
      - *Look*: ring colour, line style `solid`, `dashed` or `dotted`, and
        width 1 to 4 px, drawn by requirement 305.
    - **Sentence**: each profile shows a generated sentence of what it
      does, from its knobs, e.g. "Leads the queue, starts past band and
      slots; others start beside it within the band."
    - **Presets stay the default**: Absolute (leads, past band, beside,
      gold solid 2 px; decision 10), Flexible (leads, reserve, beside, blue
      dashed 2 px). Presets are editable and resettable, not deletable.
    - **Own profiles**: the operator adds, renames and removes own
      profiles beside the presets, for example "Background" (keeps rank,
      queue, beside, grey dotted 1 px) or "Machine alone" (leads, past
      band, alone, red solid 3 px). Rules, Start now and the agent cycle
      pick any profile by name.
    - **Layout**: Rules › Queue (`#rules/queue`, the one queue control
      point of card d12297dc) shows one card per profile with its ring
      preview and its sentence, plus a "+ New" card. Clicking a card opens
      a drawer with the four knobs, a live ring and sentence preview, and
      one passkey save. The priority ladder of requirement 335 sits below
      the cards.
    - **Build**: queue lane a253cea6 builds it after requirement 334,
      serially on the hub line (card da4296d6).
    - Rejected: a profile with its own slot, RAM or CPU caps or an expiry
      (more to understand; `queue.py overrides` already caps per kind and
      job); one table of all profiles (dense, hard to read); a wizard
      (slow to tweak).
12. **Profiles on their own Controls page** (decision 26110afb, operator
    pick "Page the sections" 2026-12-11; amends the layout of decision
    11): Tasks › Queue › Controls pages one section group per page (334
    decision 14); the profile cards with their rings, the drawer and the
    Priority section share the Profiles page, and the priority ladder of
    335 takes the next page instead of sitting below the cards.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the brainstorm picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⚙️ A · Rules and scheduling"]
        A1["🧾 priority_rules schema, migration of priority_agents"] --> A2["🎯 Resolve mode per job: job > specificity > strictness"]
        A2 --> A3["🔒 Absolute holds non-light jobs for its runtime; 🔀 flexible = head + backfill"]
        A3 --> A4{"🧪 Unit + integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🖥️ B · Hub"]
        B1["🎚️ Switch in agent order, queue settings, face menu"] --> B2["🏷️ Badges, deciding rule, Start now split button, band gauge"]
        B2 --> B3{"🧪 Unit + E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (queue tab screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Rules

- [x] `queue.py priority set [--agent A] [--kind K] [--subkind S] --mode
      absolute|flexible|normal` writes `priority_rules`; `queue.py priority
      list` prints every rule; a rule without any matcher exits 2.
- [x] The first run with a config that still holds `priority_agents`
      writes `priority_rules` (Skills flexible, every other name absolute)
      and drops `priority_agents`.
- [x] `queue.py list --json` gives each entry `priority: {mode, rule}`,
      where rule is the deciding rule or `job`.

### Scheduling

- [x] Beside an active absolute job, a waiting non-priority job starts
      while the band has room for both footprints and waits on the band
      otherwise (decision 10).
- [x] Two absolute jobs start beside each other when the band has room for
      both.
- [x] A flexible job leads the order. A later job that fits the band
      beside the flexible job's reservation starts; one that does not waits
      `reserved for <id>`.
- [x] Precedence: with `agent=Skills: flexible` and `kind=test/e2e:
      absolute`, a Skills e2e job is absolute. With `agent=Skills: flexible`
      and `kind=test: absolute`, a Skills test job is absolute (tie,
      strictest). A job's own mode beats both.
- [x] `queue.py override ID` without `--mode` starts the job flexible.

### Hub

- [x] The agent priority order shows a three-state switch per agent; a
      change there shows up in the queue tab Priority section and in the
      face menu without a reload.
- [x] The queue tab settings have a Priority section with agent, kind and
      subkind rules.
- [x] Every queue job card carries 🔒 or 🔀 for its mode, and its tooltip
      names the deciding rule.
- [x] Start now is a split button: the main part starts flexible, the arrow
      offers "Start now, absolute".
- [x] The queue header band gauge shows the CPU and RAM room flexible
      priority leaves.

### Priority profiles (decision 9)

- [x] `queue.py priority profile set` (amended 2026-12-11 to the decision 11
      schema, one path instead of a `config set priority_profiles` JSON
      value) accepts `{name, order, admit, others, ring}` entries and the
      config check refuses an unknown `admit` or `others` value, a duplicate
      name; removing a preset exits 2.
- [x] With the presets unchanged, evaluate() grants exactly as before for
      every case of the existing absolute and flexible tests.
- [x] A rule, Start now and the agent cycle take any profile name; an own
      profile "Background" (no lead, queue, backfill) starts only in band
      room and never holds another job. (The agent cycle walks every listed
      profile, then Normal: `QueueTab.profileCycle()`.)
- [x] Controls › Queue lists every profile with its four settings and a
      reset of the presets; one passkey assertion signs the batch.

### Profile editor (decision 11)

- [x] `priority_profiles` in the queue config holds `{name, order, admit,
      others, ring: {colour, style, width}}` per profile; Absolute and
      Flexible are present after a reset, with the values of decision 11.
- [x] `queue.py priority profile set|rm|reset` writes the list; removing a
      preset exits 2 with "presets reset, never go".
- [x] A job under a profile with `others: alone` holds every job without a
      profile for its runtime (`waits behind <profile> <id> (<rule>)`); a
      job under `others: beside` holds none (decision 10).
- [x] A job under `admit: queue` reserves nothing and starts only within
      the band; under `order: keeps rank` its place follows rank, agent
      order and order rule.
- [x] Rules › Queue shows one card per profile with a ring preview in its
      colour, style and width and the generated sentence; the drawer's
      preview changes on every knob before the save.
- [x] One passkey save writes the profile; an unsigned save is refused by
      the hub with the page's signature error.
      Proof: `tests/test_hub_queue_strategy.py`,
      `test_a_profile_is_saved_by_one_signature_and_an_unsigned_or_foreign_save_writes_nothing`,
      and `tests/test_hub_queue_controls.py`,
      `test_the_runner_writes_a_profile_by_one_signed_argv_and_none_when_the_proof_is_gone`.
- [ ] Decision 12 (26110afb): the profile cards and the Priority section
      fill the Profiles page of Tasks › Queue › Controls and the ladder its
      own page, each reached by its named pager dot without an inner scroll.

### Tests

- Unit:
  - [x] mode resolution over every precedence case, including ties and the
        job's own mode;
  - [x] migration of `priority_agents`;
  - [x] evaluate(): an absolute job goes first, others start beside it in
        the band and wait on the band when it is full (decision 10), two
        absolutes share the band, flexible backfill;
  - [x] negative control: with every rule `normal`, the order is the plain
        rank order;
  - [x] profile resolution, sentence generation and presets reset
        (decision 11; tests/test_queue_profiles.py).
- Integration:
  - [x] fake queue with an absolute Skills job, a flexible Main job and two
        normal jobs: grants land in the expected order and in parallel;
  - [x] `queue.py priority profile` round trip; `alone` and `queue`
        scheduling (decision 11; tests/test_queue_profiles.py).
- E2E:
  - [x] Chromium: switch an agent to absolute in the agent order; the
        queue card badge turns 🔒. Start now's arrow starts a job absolute.
        The Priority section lists a kind rule.
  - [ ] Chromium: create "Background", see its grey dotted ring on a
        queued job, delete it (decision 11).
