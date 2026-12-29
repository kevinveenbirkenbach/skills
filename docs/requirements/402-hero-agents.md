# 402 - Hero Agents

## User Story

As the operator, I want my named agent sessions to live in the galaxy as heroes I recognise at once, each with its own face, rank plate, home planet and speciality, their subagents around them as a crew with a trade icon, and the model behind each shown as a craftsman's tier, as real figures when I stand next to them and as paper cut-outs from afar, so that I know who is who, who is strong at what and how much each costs without reading a name.

The world is 394. Heroes are met from above in 395 and on foot in 398, spoken to in 403, hired and assigned through the cards of 399 and 401.

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **Heroes**: every named session (Skills, Walle Integrator, Store, Stage 2.0, LIM, Security 2.0, Quality and whoever joins) is a hero. A hero carries its rank plate (342, 358), a home planet and a speciality. Today a session is a worker without either (`build()` in `orchestrator/templates/harbour/scene/model.js` yields `workers` with shift, place and repository only).
2. **Crew**: a hero's subagents stand near it as its crew, each with the icon of the trade it works (the six trades of 401 decision 6). Today they are the worker's apprentices (`apprentices` of the same `build()`), drawn without a trade.
3. **Tier by model**: the model behind a figure sets its tier: Fable is an architect, Opus a master, Sonnet a journeyman, Haiku an apprentice. The tier shows as the figure's headgear and tool and stands on its plate; since 28 December 2026 [500](500-a-figure-tells-who-it-is.md) decides the headgear. A figure whose model the hub does not know is a travelling hand without a tier, never a guessed one.
4. **Hiring**: a new hero is hired through the start of an agent from the hub (324) and its card (399); the galaxy adds no other way to start a session.
5. **Models near, cut-outs far**: within the near distance of the quality tier (408) a figure is a rigged 3D model, made with Higgsfield from the existing pose sheets by multi-image-to-3D (407), with the clips idle, walk, sit, work and wave and the extra clips of 407. Beyond it, and always in the strategy view, the figure is a flat cut-out that faces the camera, drawn from the pose sprites the island uses today (`orchestrator/templates/harbour/island/poses.json`, chosen per camera by `CAMERA_VIEWS` in `harbour/island/figure.js`). The change between the two has a hysteresis band so a figure at the border does not flicker. Rejected: models everywhere, because a hundred rigged figures at Z1 cost frames for detail nobody sees; cut-outs everywhere, because first person next to a flat figure breaks the place.
6. **A face of one's own**: the hub's face generator (frontal paper-cut faces, at least 84,000 combinations) draws each figure's face as the texture of the model's head and as the cut-out's face disc, as the island lays it over the sprite today (`harbour/island/page.js`). Rank badge and the agent's colour complete the look. Plate and badge are laid on at run time and never baked into a model (346 decision 5).
7. **Home planet and speciality**: the home planet is the repository on which the session claimed the most tasks in the last 30 days, the speciality the trade of most of its tasks finished in the same window. Both are computed by the hub from the register and the task history and served with each hero in `/api/galaxy`. Without enough history the plate reads "wanderer" and "generalist". The operator can pin either on the agent's settings sheet (053); a pin is a signed setting.
8. **Where a hero is**: a working hero stands at its site (401) or in the workshop of the planet of its task; an idle one in the citadel's break room; a drained or suspended one in the bunkhouse, as the places of today's model (`PLACES` in `harbour/scene/model.js`). When a hero's task moves it to another body, it sails there on a cutter; it does not vanish and reappear.
9. **What a hero does**: its clip follows its state: work at a site, walk between places, sit when idle, wave at the operator's figure within five metres, and the extra clips for carrying, hammering, talking, cheering and sleeping where the island's pose table already knows the state (`ACTIVITY_POSES`, `WORK_POSES` and `POSE_FX` in `harbour/island/figure.js`).
10. **Who is a robot**: agents are robots, people are humans: the operator, internal people and external people (391) use the human figures, external agents the robot figures at the guest pier, as `FIGURES` in the model separates them today.
11. **Assets before code**: implemented only after the rigged figures of 407 exist and Higgsfield is connected (394 decision 8).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves, rigged figures of 407 exist?"}
        P2 -- "✏️ corrections or ⏳ no figures" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🦸 A · Who they are"]
        A1["🏷️ Heroes with tier, home planet, speciality from the register"] --> A2["👷 Crew with trade icons"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🎭 B · How they look"]
        B1["🧍 Rigged models near, cut-outs far, hysteresis"] --> B2["🙂 Generated face on head and disc, plate laid on"]
        B2 --> B3{"🧪 Unit and e2e green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback: does he recognise each hero on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🏃 C · What they do"]
        C1["📍 Places by state, cutter between bodies"] --> C2["🎬 Clips by state"]
        C2 --> C3{"🧪 Unit green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback on a working day?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Skills integrates, one gate, commit with operator OK"]
```

## Acceptance Criteria

### Who they are

- [ ] Every internal session of the state appears once in `heroes` of `/api/galaxy` with `tier`, `home`, `speciality` and `rank` (integration).
- [ ] The models Fable, Opus, Sonnet and Haiku yield the tiers architect, master, journeyman and apprentice; an unknown model yields `tier: null` (unit over five models).
- [ ] A session with seven claimed tasks on one repository and two on another in the window has the first as `home` (unit).
- [ ] A session with no task in the window has `home: null` and `speciality: null`, and its plate reads "wanderer" and "generalist" (unit).
- [ ] A signed pin of the home planet overrides the computed one until it is removed (integration).
- [ ] Every subagent of a hero appears in that hero's `crew` with the trade of its task (unit).
- [ ] The "hire" entry opens the agent-start card of 324 (e2e, shared with 399).

### How they look

- [ ] A figure nearer than the tier's near distance is drawn as a model, one beyond the far edge of the band as a cut-out, and one inside the band keeps what it was (unit over a walk in and out).
- [ ] In the strategy view every figure is a cut-out at any zoom (unit).
- [ ] Two heroes with different names get different face textures, and the same hero the same texture on model and cut-out (unit over the generator's seed).
- [ ] The rank plate of a hero on its model equals the plate its avatar shows on the Agents page for the same rank (e2e comparing both renderings' rank id).
- [ ] No figure model file contains a face, a plate or a badge: the meshes `face`, `plate` and `badge` carry no baked texture (asset test).
- [ ] The architect, master, journeyman and apprentice figures differ in the headgear mesh that is shown (unit over the four tiers).
- [ ] A crew member shows the icon of its trade above it, one of the six (unit).

### What they do

- [ ] A working hero stands at the site of its task; without a site, in the workshop of its task's planet (unit).
- [ ] An idle hero stands in the break room, a suspended one in the bunkhouse (unit).
- [ ] A hero whose task changes to a repository of another sun is drawn on a cutter between the two bodies for the length of the crossing and then at the new place (unit over the transition).
- [ ] The clip per state follows the table of decision 9: work, walk, sit, sleep and talk each for its state (unit over the map).
- [ ] A hero within five metres of the operator's figure plays the wave clip once and not again within a minute (unit with a clock fixture).
- [ ] An external person is a human figure at the guest pier, an external agent a robot figure there (unit).

### Tests

- Unit:
  - [ ] Tier map, home planet and speciality, crew trades, near and far with hysteresis, face seeds, places, crossings, clips.
- Integration:
  - [ ] `heroes` built from a register fixture with task history; the signed pin.
- E2E:
  - [ ] In CI: hire opens the 324 card; plate equality with the Agents page; a figure changes from cut-out to model while walking toward it.
