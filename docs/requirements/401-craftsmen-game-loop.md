# 401 - Craftsmen Game Loop

## User Story

As the operator, I want to run my software work like a builders' game: place a build order on a planet and watch its requirement become a blueprint, its acceptance criteria become building parts that fill in, CI inspect it, the merge finish it and the release launch a ship, while a priority grid per planet tells my agents which trade each of them serves first, so that I decide what gets built and who cares for what, and the agents pull the single jobs themselves.

The world is 394, the surfaces on which sites stand 397, the heroes and crews who work them 402. Build orders, grid changes and assignments are Match cards (399).

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **Both halves**: the core loop has blueprints for what gets built and a priority grid for who does what. Rejected: blueprints alone, because every single job would need the operator's hand; a grid alone, because nothing would show what is being built.
2. **Build order**: a right-click on a planet offers "build order". The card takes a title and a few sentences of intent, typed or spoken (013, 129). Signed, it registers one task of kind requirement for that repository in the register behind `/api/tasks`; an agent then writes the requirement through the `kvb-create-requirement` skill, whose own approval card stays as it is. A build order never starts an implementation by itself.
3. **A site tells its stage**: each build order is a construction site beside the planet's requirement library, and its look is its stage.

   | Stage | The site shows | It is reached when |
   | --- | --- | --- |
   | Staked plot | four pegs and a sign with the title | the build order is signed |
   | Blueprint | the plan on an easel, every part drawn as an outline | the requirement document exists on a branch or on the default branch |
   | Scaffold | parts filling in | the first acceptance box is ticked or its task is in progress |
   | Inspection | the CI lighthouse's beam on the site, green, amber or red | a pull request of the task's branch has checks |
   | Finished | the scaffold gone, lanterns lit | the pull request is merged |
   | Launched | a ship leaving the release harbour with the building's pennant | a tag contains the merge |

4. **Parts are acceptance criteria**: every `- [ ]` item of the requirement is one building part and every `###` group under Acceptance Criteria one storey; the Tests group is the roof. A ticked box fills its part. The site's label reads ticked of total. A site with more than 60 parts draws its storeys with one part per five boxes and keeps the true numbers in the label.
5. **Where sites come from**: a new server module `orchestrator/kvb_orchestrator/galaxy_sites.py` joins three sources: the requirement documents of the checkout and of the task's worktree (title, groups, boxes), the register's tasks (stage in progress, worker), and the forge's pull requests and tags (checks, merge, release). A requirement is matched to its task by its number and to a pull request by the task's branch. A repository without requirement documents shows sites from tasks and pull requests alone, as plain scaffolds without parts. The sites travel in the surface answer of 397 under `sites`; the galaxy feed carries only their number per planet, so a planet with open sites shows a crane at Z1.
6. **Priority grid**: every planet has a grid of heroes against six trades: build, inspect, deliver (deploy and release), write docs, guard (security), scout (research). A cell holds a priority from 1 (first) to 4 (last) or is empty (never). An agent that is free pulls the ready task of the planet whose trade has its best priority, then by the board's order. The grid is opened from the planet's context menu and at the workshop.
7. **A task's trade**: the register derives it from the task's kind and labels by one table in `galaxy_grid.py` (implementation to build, review, test and gate to inspect, deploy and release to deliver, documentation to write docs, security and audit to guard, research and analysis to scout). A task that fits no row has the trade build and is listed as "trade guessed" in the grid's footer.
8. **A grid change is a standing order**: edits in the grid are collected and sent as one Match card that shows the grid's difference; signed, it is stored as a signed hub setting, like the limit of 329. Pulling under a signed grid needs no further card. The grid never overrides the queue's admission, the limits of 329 or the model routing of 330; it only orders what a free agent takes next.
9. **Fine control**: dragging a hero or a crew member onto a site is an assignment of that site's task and opens the assignment card of 323 (399 decision 2). An assignment by hand wins over the grid for that task.
10. **Slice first**: the first thing built of the whole galaxy is this loop on the skills planet, from the galaxy view to a signed build-order card (394 decision 9).
11. **Assets before code**: implemented only after the site models of 407 exist and Higgsfield is connected (394 decision 8).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves, site models of 407 exist?"}
        P2 -- "✏️ corrections or ⏳ no models" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📐 A · Build order slice"]
        A1["🖱️ Right-click the skills planet: build order card"] --> A2["📝 Signed: requirement task registered, staked plot"]
        A2 --> A3{"🧪 Unit, integration and slice e2e green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator places a real build order: feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🏗️ B · Sites"]
        B1["🧱 galaxy_sites.py: documents, tasks, pull requests, tags"] --> B2["🔦 Six stages, parts per box, inspection beam"]
        B2 --> B3{"🧪 Unit and integration green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots of every stage?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🗂️ C · Priority grid"]
        C1["🔢 Grid per planet, trades, signed setting"] --> C2["🤲 Free agents pull by grid; drag is an assignment card"]
        C2 --> C3{"🧪 Unit, integration and e2e green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback after a day under a grid?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Skills integrates, one gate, commit with operator OK"]
```

## Acceptance Criteria

### Build order

- [ ] A right-click on a planet lists "build order"; the card has a title field and an intent field with the microphone of 013 (e2e).
- [ ] The signed card adds exactly one register task of kind requirement for that repository, carrying title and intent (integration on the register).
- [ ] After the signature the planet shows one staked plot with the title; before it, none (e2e).
- [ ] No agent is started and no file of the repository changes by the signature alone (integration: the agent list and the checkout's status are unchanged).
- [ ] An empty title disables accept (e2e).

### Sites

- [ ] A requirement document with two `###` groups of three boxes each and a Tests group yields a site of two storeys with three parts each and a roof (unit).
- [ ] Ticking one box in the fixture fills exactly one part and the label reads 1 of the total (unit).
- [ ] Each of the six stages is reached by its condition of decision 3 and by no other (unit over a fixture per stage).
- [ ] A pull request with a failed check puts a red beam on its site; all checks green a green one; one running an amber one (unit).
- [ ] A requirement with 200 boxes draws 40 parts and the label shows the true ticked of 200 (unit).
- [ ] A repository without `docs/requirements` shows a task in progress as a plain scaffold labelled with the task's title (unit).
- [ ] A requirement whose number matches no task shows as a blueprint without a worker, never as an error (unit).
- [ ] A tag containing the merge shows one launching ship with that site's pennant on the next read (unit).
- [ ] The surface answer of a planet with two unfinished sites carries both under `sites`, and the galaxy feed carries `sites: 2` for that planet (integration).
- [ ] A planet with `sites` above 0 shows a crane at Z1; one with 0 shows none (unit).

### Priority grid

- [ ] The grid of a planet lists every hero of the hub as a row and the six trades as columns (e2e).
- [ ] Changing two cells and applying shows one card whose body lists exactly those two changes (e2e).
- [ ] Before the signature the stored grid is unchanged; after it both cells hold their new values (integration).
- [ ] With trades build at 1 and inspect at 2 for an agent and one ready task of each, the next-task answer for that agent lists the build task first (unit).
- [ ] An empty cell removes that trade's tasks from the agent's next-task answer (unit).
- [ ] A task the queue refuses to admit is not started by the grid (integration with a paused queue).
- [ ] A task of an unmapped kind is listed under "trade guessed" with the trade build (unit).

### Fine control

- [ ] Dragging a hero onto a site opens the assignment card of 323 naming that hero and that site's task (e2e).
- [ ] A task assigned by hand stays with its worker when the grid would rank another agent first (unit).

### Tests

- Unit:
  - [ ] Document parsing into storeys and parts, the six stages, the beam, the part cap, trade mapping, the pull order.
- Integration:
  - [ ] Build order to register task; sites joined from a fixture checkout, a register fixture and recorded pull requests; grid stored only after its signature.
- E2E:
  - [ ] In CI, the slice: Z0, the skills sun, the skills planet, "build order", the signed card, the staked plot. Then the grid card and the drag assignment.
