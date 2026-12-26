# 467 - The Hub Is Made of Modules

## User Story

As the operator, I want to switch parts of the hub and of the skills on and off and to
load a profile with one pick, so that the same hub runs in full on my laptop and small on
a Raspberry Pi.

Evidence: on 2026-12-23 the hub imports every part at its start, the install enables 14
timers of the host, and the image always holds the speech programs and 35 MB of 3D models
and maps. Nothing of it can be left out.

## Decisions (operator-confirmed 2026-12-23; do not re-litigate)

1. **Everything is a module** (card c95d0e09dc78adbb, message 1d33404b4b35c0b7): each part
   can be switched on and off.
2. **Three profiles** (same message): power, default and light. The Raspberry Pi takes
   light.
3. **Always there**: cards, tasks, rules, skills, schedule, messages to the agent,
   settings and the emergency stop.
4. **Light adds** (card 1983e0e15272e948, message 03f44d5d8c64bb81): pull requests and
   checks of GitHub, usage and limits of the AI, load of the machine, the queue, and
   looking at changes and approving them.
5. **Default leaves out three things**: the 3D worlds, speech, and music, sounds and
   games. Cloud agents, OpenProject and Matrix, radio and roles, the branch tree of all
   projects and the queue are on (card 86973cb3284d3d80, message 0d271f96faebd869, read
   the right way round by card beb0a18e3158e23a, message 6a02da11f1d44335).
6. **Power has everything on**, as the question of decision 5 said.
7. **The skills are split into packages in the same step** (card 92cdc7c42bb4f199, message
   38b4f158bbc93e59): a profile switches the hub and the skills together. Rejected: the
   hub first and the skills later.
8. **Small pull requests, measured on GitHub first** (answer 93b642bc0ed8f566 to the line
   Walle Support): each module comes on its own, performance above all.
9. **Cloud agents build it beside the other work** (card 11441d45d7b8cfa4, message
   a6922ca047d13d2d). Rejected: starting right after the install of the hub, or only
   after the four open points.

## Decisions of the agent

Accepted with this document: "build it so", card d2bfd837dc655901, message
fad1e56f8ba27981.

1. **One list**: `orchestrator/modules.json` names per module its title, its server part,
   its routes, its page files, its host units, its share of the image, its package of
   skills and the modules it needs. Hub, install, image and page read this list; none of
   them has a list of its own.
2. **Off means gone**: the server does not import the part, its routes answer 404, its
   timers are not installed, its files are not in the page and it asks for nothing in the
   background. A hidden button is not off.
3. **What a module needs comes along**: switching it on names what else goes on, and a
   module another one needs cannot go off alone.
4. **A profile is a start, not a cage**: the operator changes single modules afterwards;
   the settings show the difference to the profile and one button goes back to it.
5. **The switch is signed** with the passkey, like every setting that changes what runs.
   The hub restarts by itself; no install is needed as long as the image holds the module.
6. **Two images**: one with speech and 3D, one without. The install takes the small one
   when neither is on, and says so when a switch needs the large one.
7. **Data stays**: switching a module off deletes nothing it stored.
8. **Packages of skills** stand in the metadata of each `SKILL.md`: thinking, code,
   checks, git, release, organise and coach. A skill that calls another one names its
   package as needed. The install writes only the packages that are on.
9. **An agent is a module too**: where the hub asks what an agent is doing, Claude Code,
   Codex and Hermes each answer through the same small interface.
10. **The numbers for light** under "Small and fast" are a goal nobody has measured yet;
    the first run on GitHub shows how far away they are.
11. **The operator's laptop takes power**, so nothing changes there.

## Wishes nobody has decided yet

The line Walle Support asked for them on 2026-12-23, after the document was accepted:

- The name a passkey is bound to becomes a setting and is no longer fixed to localhost,
  because the hub on the Raspberry Pi is opened from a phone. It changes what a signature
  is worth, so it needs a design read by the line Security 2.0 and a card of its own;
  until then light on another machine shows things and signs nothing there.
- Light writes to the disk seldom and in few pieces; the measuring job counts it.
- Memory and processor of the hub have a limit that the role installing it can set.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm, picked by cards"] --> P2["📋 Requirement"]
    end
    P2 --> A1
    subgraph A["🧩 A · The frame"]
        A1["📃 modules.json and its loader"] --> A2["🔊 First module: speech"]
        A2 --> A3["📏 Measuring job on GitHub, ARM, 512 MB, one core"]
        A3 --> A4{"🧪 All off, all on, each one off: green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["☁️ B · One module, one pull request"]
        B1["🔀 Next module"] --> B2{"📉 Not slower, not larger?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> B3{"📦 All modules done?"}
        B3 -- "no" --> B1
    end
    B3 -- "yes" --> C1
    subgraph C["🎚️ C · The profiles"]
        C1["🎚️ Settings page and skill packages"] --> C2["🍓 Light on the Raspberry Pi"]
        C2 --> CF{"💬 Feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install card"]
```

## Acceptance Criteria

### The list

- [ ] Every server part, route, page file, host unit and skill belongs to exactly one
      module or to the core; a test names each one that belongs to none.
- [ ] A module that needs another one says so; a test finds an import of a module that is
      not named as needed.

### Off means gone

- [ ] With a module off its server part is not in `sys.modules`, its routes answer 404,
      its units are not installed and its files are not in the page.
- [ ] The hub starts, shows Match and answers a card with every optional module off, with
      all on, and with each one off alone.
- [ ] Switching a module off and on again keeps what it had stored.

### The profiles

- [ ] Settings shows the three profiles, what each one holds and the difference to it;
      a change needs the passkey and holds after a restart.
- [ ] `make install PROFILE=light` installs hub and skills of light in one run, and a
      second run with another profile removes what is no longer on.
- [ ] On the operator's laptop the profile is power, and no page, route or timer is
      missing compared with the version before.
- [ ] Light holds exactly the modules of decisions 3 and 4, default those of decision 5.

### Small and fast

- [ ] A job on GitHub starts light on an ARM machine with 512 MB and one core, 200 tasks
      and 100 skills, and writes into the pull request: memory after ten minutes, share of
      the processor while nobody looks, time and size of the first view, size of the image.
- [ ] Light stays below 256 MB, below 1 % of one core while nobody looks, below two
      seconds and 500 KB for the first view, and below 250 MB of image.
- [ ] A pull request that makes one number worse by more than a tenth is red.

### Tests

- Unit: the list is complete and free of circles; a profile resolves to its modules with
  what they need; an unknown module or profile is refused by name.
- Integration: the hub with all off, all on and each one off; the install of each profile
  into an empty home, and from one profile to another.
- E2E: pick light in the settings, sign, reload: the tabs of the other modules are gone;
  back to power: they are there again with their data, at 1920 and 390 with screenshots.
