# 399 - In-World Control

## User Story

As the operator, I want every lever in the galaxy that changes something real (start an agent, pause the queue, start a deploy, assign a task, restart a container, cut a release) to put the very Match card in front of me that the hub shows for it today, right at the object and signed with my passkey as always, so that the game is a second way to the same controls and can never become a way around them.

The world is 394; the places with levers are 395 to 398 and 406. Creating suns, planets and moons is 400, build orders and the priority grid are 401; both use the mechanism of this document.

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **A front end, never a bypass**: an in-world action that changes something real produces exactly the Match card the hub produces for that action today. It is shown as an overlay at the spot and signed with the passkey as usual. The world owns no second signing path, no quick confirm and no remembered consent. Rejected: unsigned quick actions for small things, because the line between small and real would be drawn by the game; a card renderer of its own inside the 3D scene, because two renderers of one card drift apart and only one of them is the reviewed one.
2. **One code path with the Row-mode twin**: the world calls the same page function as the action's existing control and never posts to an action route itself. The Harbour already works this way for the queue lever and the job menu (`lever()` and `jobItems()` in `orchestrator/templates/harbour/steer/plan.js`).

   | In-world action | Where | Existing control it calls | Requirement |
   | --- | --- | --- | --- |
   | Start an agent on a task | a workbench in a workshop, "hire" on a hero (402) | the agent-start preview and sign (`AgentStarting.preview_start()` and `sign_start()` in `orchestrator/kvb_orchestrator/agentstarting.py`) | 324 |
   | Pause or resume the queue | the lever at the citadel shipyard | the queue pause | 322 |
   | Reorder, cancel or lift a queue job | dragging a hull, its menu | the queue actions of the queue tab | 072, 265 |
   | Start a deploy | "deploy to" on a planet's release harbour, a station's dock (406) | a signed operator row through the queue | 279 |
   | Assign a task | dragging a hero onto a site, a task's menu | the task change (`Tasking.change_tasks()` in `orchestrator/kvb_orchestrator/tasking.py`) | 323 |
   | Change a machine limit, restart a container | the engine room (396) | the machine panel's sign and save (`Machine.sign_machine()` in `machine.py`) | 308, 313 |
   | Cut a release | the key stand in the vault | the release card | 040, 076, 222 |
   | Create an account link, a repository, a branch | empty space, a sun, a planet | the cards of 400 | 400 |
   | Place a build order, set a priority | a planet, its priority grid | the cards of 401 | 401 |

3. **The overlay**: the card is the Match card component itself, drawn above the canvas, joined to its object by a thin paper line, with the world dimmed behind it. Because it is the same component, the risk tints and the hold to run sudo (392), the full-size mode (354) and every Match key (055, 106, 296) hold without a line of new card code.
4. **Keys belong to the card**: while a card or a sheet is open, the world takes no key and no pad input; walking, flying and inspecting pause.
5. **Leaving a card open**: Escape closes the overlay without an answer. The card stays in the Match deck, and a paper slip hovers at the object until the card is answered or expires; activating the slip opens the card again.
6. **The world shows facts, not hopes**: after a signature the world changes only when the hub's state shows the effect: the agent appears when its claim arrives, the hull moves when the queue order changed. A rejected card burns its slip away; an expired one turns its slip grey.
7. **What needs no card**: flying, walking, inspecting, riding along, filters, bookmarks and the choice of view change nothing real. Bookmarks and view choices are kept by the hub's view store without a signature, as pier positions are today (`move()` in `orchestrator/kvb_orchestrator/harbour_steer.py`).
8. **Server guarantee**: every galaxy route that changes more than the operator's own view is one of the hub's action posts and refuses a request without a valid passkey proof. The galaxy adds no route that changes state on a plain click.
9. **Nothing outside signs**: text from an external channel (391 decision 4) and words spoken to an agent (403) can lead to a card being shown, never to one being answered.
10. **Assets before code**: implemented only after the assets of 407 exist and Higgsfield is connected (394 decision 8).

## Proposed, not confirmed yet

- **11. What can be started today** (1 January 2027): a right-click, or the menu
    key on the focused body, offers "New planet" on a sun (400) and "Start an
    agent" on a planet, or on a building site with a task, where it starts on
    that task. Both open the dialogs Row mode has, so the same item is signed
    (`tests/e2e/test_galaxy_levers_e2e.py`, by mouse and by keyboard at 390
    and 1920 px). The menu key opened the page's own menu before, so by
    keyboard nothing of the galaxy could be reached.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves, assets of 407 exist?"}
        P2 -- "✏️ corrections or ⏳ no assets" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🃏 A · Card overlay"]
        A1["🧩 Match card component above the canvas, line to the object"] --> A2["⌨️ Keys go to the card, world pauses"]
        A2 --> A3{"🧪 Unit and e2e green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots of a card at a planet?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🎚️ B · Levers"]
        B1["🔗 Each action calls its existing control"] --> B2["📜 Slips: open, rejected, expired"]
        B2 --> B3{"🧪 E2E per action green?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> C1
    subgraph C["🛡️ C · Guarantee"]
        C1["🔐 Every changing route refuses a missing proof"] --> C2{"🧪 Integration green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator and Security review the route list?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Skills integrates, one gate, commit with operator OK"]
```

## Acceptance Criteria

### Card overlay

- [ ] Choosing "pause the queue" at the shipyard lever shows a card whose DOM is produced by the Match page's card function: the overlay contains the same root class and the same fields as the card in the Match deck for that request (e2e comparing both).
      Open: needs the Match card drawn over the galaxy, which no page builds
      yet; the levers of this page use the dialogs of Row mode instead.
- [ ] The overlay is joined to its object: its anchor's screen position lies within 4 px of the object's spot while the camera moves (e2e over three frames).
      Open: built for the build order, not measured over moving frames.
- [ ] A card with `root: true` shows the red tint and runs only after the 1 s hold inside the overlay (e2e, the 392 spec run against the overlay).
- [ ] With the overlay open, W, A, S, D, E, Q, T, F, V and U change neither camera nor figure (e2e over the ten keys).
- [ ] With the overlay open, the Match keys answer the card as on the Match page (e2e on accept and reject).

### Levers

- [ ] Each row of decision 2's table has an e2e that performs the in-world gesture and asserts the request kind of the shown card.
- [ ] Before the signature no action route has been called: the hub's request log between gesture and signature shows read routes and the preview only (e2e over the log, per action).
- [ ] The card shown for "start an agent" in a workshop equals, field by field, the card the task's Row-mode menu shows for the same task (e2e).
      Open: the entry is there (decision 11) and opens the one dialog of Row
      mode; a comparison field by field waits for the Match card of 324.
- [ ] Dragging a waiting hull before another opens the reorder card naming both jobs in that order (e2e).
- [ ] After the signature the hull changes its place only once the queue state lists the new order (unit with a delayed state fixture).

### Slips

- [ ] Escape on an unanswered card leaves one slip at the object and the card in the Match deck (e2e).
- [ ] Activating the slip opens the same card again, with the same request id (e2e).
- [ ] A rejected card removes the slip; an expired one shows it grey and labelled "expired" (unit over the two states).
- [ ] Two unanswered cards at one object show two slips, each opening its own card (unit).

### Guarantee

- [x] For every galaxy route registered as an action post, a POST without a proof answers 401 or 403 and the digest of the hub's state directory is unchanged (integration over the registered list).
      Evidence: `tests/test_hub_galaxy_guarantee.py`
      `test_every_route_of_the_galaxy_that_acts_refuses_a_post_without_a_proof_and_changes_no_file`,
      over every route of `galaxy.ANSWERS`; the saved hosts answered 400
      before and answer 403 now.
- [ ] The only galaxy routes that accept a POST without a proof are the view-store routes, and a POST to them changes no file outside the operator's view store (integration, digest of the other state files).
      Open: one more route does: `/api/harbour/pier` writes the waiting
      operator row before the passkey, as the bay's build menu does since
      317. `tests/test_hub_galaxy_guarantee.py` holds that it writes this
      row alone and that the layout routes write their own store alone. The
      operator decides whether the row may wait unsigned.
- [x] A radio post from an external principal that names an action leaves the Match deck without a new answered card (integration, shared with 403).
      Evidence: `tests/test_hub_talk_decides_nothing.py`
      `test_a_signed_yes_to_the_agent_and_a_guests_line_leave_its_cards_open_and_only_the_signed_card_closes`.

### Tests

- Unit:
  - [ ] Slip states, effect only on state change, the action table's mapping of gesture to control.
- Integration:
  - [ ] Every changing galaxy route without and with a proof; view-store routes confined to their files.
        Open: without a proof: proven; with one, only the build order and
        the hosts are.
- E2E:
  - [ ] In CI: one spec per action of decision 2, the overlay's keys, the 392 hold inside the overlay, slips.
