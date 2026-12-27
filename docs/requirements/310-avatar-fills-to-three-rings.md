# 310 - Avatar Fills to Its Rings, Three Rings

## User Story

As the operator, I want every face to fill its whole disc and three flush
rings around it, priority inside, isolation in the middle and the belt
outside, so that I read how urgent a principal is, how isolated it works
and how experienced it is from its avatar alone, for agents, humans and
external principals alike.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Face fills the disc**: the face art covers the whole circle with no
   gap to the first ring, either through a view box trimmed to the art or
   through cover scaling. Today the art fills only about 26 to 30 of the
   40 view box units (`faces.js:3` `SIZE = 40`, view box at
   `page-dom.js:134`), so a band of `--sunken` background shows inside
   the border (`style-base.css:326`).
2. **Rings flush**: the three rings touch each other and the face; no gap
   anywhere. Today the inner ring sits at inset -9 % and the outer at
   -22 % (`style-agentmode.css:14-15`), which leaves a gap from 0.59 w to
   0.63 w.
3. **Ring 1, innermost, priority**: Normal a solid WHITE ring, Absolute a
   solid gold ring, Flexible a dashed blue ring. Normal gets a ring now
   (305 drew none), so every avatar carries three rings.
4. **Ring 2, middle, isolation**: red = no isolation, orange = sandbox
   (bubblewrap), yellow = own VM or container (agentbox, Incus, Proxmox),
   green = external (outside this host). It replaces today's mode colours
   (`style-agentmode.css:16-18`, `agentmode.py:13` `TONES`, where guarded
   was green).
5. **Partly guarded is red**: the `partly guarded` mode of 283 (one free
   path reaches the host) shows red, the gap named in the tooltip.
   Rejected: orange, since one free path is no isolation.
6. **Unknown is grey**: a principal whose isolation is not yet reported
   (`agentmode.py:10` `UNKNOWN`) shows a grey ring until the probe answers.
   Rejected: red for unknown.
7. **Ring 3, outermost, belt**: the colour of the principal's belt of 311.
8. **Every principal**: humans and external principals (226,
   `humans.py:76-77`) get the same three rings as agents. The operator
   (owner) always shows all three rings plus the badge `0` "General"
   (level 1, number 0, `rank.js:97`).
9. **Operator rings** (proposal, operator may revise): the operator's ring
   1 is Absolute (gold) and ring 2 the isolation the host reports for the
   operator's own sessions.
10. **External dashed border goes** (proposal, operator may revise): the
    dashed border of external principals (`style-humans.css:214`,
    `humanagents.js:10`) repeats the green ring and is removed.
11. **No verdict dot on the deck strip** (operator, supersedes the earlier
    dot proposal): a token's place already shows its verdict, decided to the
    left of the centre, open to the right of it. The token carries no dot;
    its label and tooltip still name Accepted or Rejected.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🖼️ A · Face fills the disc"]
        A1["✂️ Trim view box or cover-scale the art"] --> A2["📐 Rings flush at every size"]
        A2 --> A3{"🧪 Geometry probes green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots 20, 26, 52, 72 px?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🛡️ B · Isolation source"]
        B1["🔎 agent_mode.py reports none, sandbox, vm"] --> B2["🌍 External principals report external"]
        B2 --> B3["📡 Hub state carries isolation per principal"]
        B3 --> B4{"🧪 Unit + integration green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on the isolation table?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["💍 C · Three rings everywhere"]
        C1["🎨 Ring 1 priority, ring 2 isolation, ring 3 belt"] --> C2["👥 Humans, external principals, operator"]
        C2 --> C3["🔁 Every call site through ringedFace()"]
        C3 --> C4{"🧪 Unit + E2E + 306 check green?"}
        C4 -- "🔴 no: fix" --> C1
        C4 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Face

- [x] The face SVG of `face()` (`page-dom.js:130`) either has a view box
      equal to the art's bounding box or `preserveAspectRatio="xMidYMid
      slice"`; a node probe asserts one of the two.
- [x] In an E2E screenshot at 26, 52 and 72 px, no pixel of the
      `--sunken` background colour lies between the face and ring 1.

### Rings

- [x] One helper draws all three rings (`ringsOf()`, `page-dom.js:233`);
      `grep -rn "data-inner=\"guarded\"" orchestrator/templates` finds
      nothing.
- [x] Node probe with computed geometry at 52 px: ring 1 starts at the
      face edge, ring 2 at ring 1's outer edge, ring 3 at ring 2's outer
      edge, each within 0.5 px.
- [x] Ring 1: Normal renders solid white, Absolute solid `#d4a017`,
      Flexible a dashed blue (computed style in a node probe).
- [x] Ring 2: `data-isolation` none, sandbox, vm and external render red,
      orange, yellow and green; partly guarded renders red; unknown renders
      grey.
- [x] Ring 3: the colour equals the 311 belt colour of the principal.
- [x] At 20 px (`style-ui.css:270`) all three rings stay visible, each at
      least 1 px wide.
- [x] The quiet tooltip and `aria-label` name all three, such as
      `Priority: absolute · Isolation: sandbox (bubblewrap) · Belt: Blue`.

### Isolation source

- [x] `agent_mode.py observe` (`skills/kvb-org-organize/scripts/agent_mode.py`)
      writes `isolation`: `none` without bubblewrap, `sandbox` with it,
      `vm` when a container or VM marker is present (fixture: a
      `/.dockerenv` or `/run/.containerenv` file, or a stubbed
      `systemd-detect-virt` answer); the hook passes it through
      (`permission_hook.py:407-424`).
- [x] A principal with scope `external` (`humans.py:76-77`) shows
      `external` without any report.

### Principals

- [x] Human and external principal avatars (`page-humans.js`,
      `page-bubbles.js`) render through `ringedFace()` with three rings.
- [x] The operator avatar shows three rings and the badge label `0` with
      the title "General".

### Tests

- Unit: node probes for face fill (trimmed view box or slice), flush ring
  geometry at 20, 26, 52 and 72 px, ring 1 three states, ring 2 six states
  (none, sandbox, vm, external, partly guarded, unknown), ring 3 from a
  belt fixture, tooltip words; `agent_mode.py` isolation for none, sandbox
  and vm; each with a negative control (gap re-added fails, old guarded
  colour fails).
- Integration: an `agent_mode.py observe` result with `isolation: vm`
  reaches the hub state (`agentmode.py` `reported()`) and the avatar's
  `data-isolation`.
- E2E: `tests/e2e/test_avatar_three_rings_e2e.py` (CDP/BiDi driver,
  `make e2e`) at 900 and 1440 px: an agent, a human, an external principal
  and the operator each show three rings with no background gap
  (screenshot pixel probe); the 306 design check stays green.
