# 404 - Resource HUD

## User Story

As the operator, I want the galaxy to show my real resources in one line (LLM tokens and cost per provider, Higgsfield credits, the machine's RAM, CPU and temperature as energy, CI runner minutes, and the signatures waiting for me as my own attention) and to tell me before every action what it will cost and whether it runs into a bottleneck, so that I spend tokens, heat and my own time on purpose.

The world is 394. The preview stands on the cards of 399, 400 and 401; the what-if mode of 405 plans with the same numbers. The machine itself is drawn in the engine room (396).

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **Real values only**: the HUD shows measured values of the hub, each with its unit. Rejected: a game currency such as gold or wood standing for them, because the point of the HUD is the real number.
2. **The six readings**:

   | Reading | Shows | Fed by | New on the server |
   | --- | --- | --- | --- |
   | Tokens and cost | per provider, today's tokens and cost against the account's pace (110) | `/api/usage` and `/api/rates` (`orchestrator/kvb_orchestrator/handler.py`), the price table `prices.json` | nothing |
   | Higgsfield credits | the balance and the spend of the running budget (407) | the ledger `BUDGET.md` of the art folder, its last read balance with its date | a balance entry among the account services (223) once a balance source is connected; until then the reading is labelled "ledger" |
   | Energy | RAM, CPU and temperature, each against its band, and the worst of the three as one gauge | `/api/resources` and `/api/machine` (`Machine.machine_view()`) | nothing |
   | Runner minutes | CI minutes used this month per account | nothing today | a monthly usage read per linked forge account |
   | Queue | running and waiting jobs and the estimated time until the queue is empty | `/api/queue` and the queue's learned durations (083, 267) | nothing |
   | Attention | the number of Match cards waiting for a signature | the tasks badge of the state, as `match` in `harbour/scene/model.js` reads it | nothing |

3. **One line, symbols first**: the HUD is one row of chips in the Harbour's top bar while the galaxy is open, each chip an icon, a value and its band colour, without overflow at 1920 and at 390 pixels width, as the hub design standard rules (306). A chip opens its hub page (Resources, Accounts, Queue, Match). A reading older than two read cycles is greyed and shows its age.
4. **Cost preview on every action**: every card of 399, 400 and 401 carries a preview block with five estimates: tokens, duration, RAM peak, runner minutes and the queue's estimated start. The same block shows in the context menu on hovering the action, before any card is built.
5. **One estimator**: a new server module `orchestrator/kvb_orchestrator/galaxy_costs.py` computes the five estimates from what the hub has measured: the queue's learned durations and memory peaks per job kind (083, 267, 337), the tokens of past tasks of the same kind and model (071), the runner minutes of the repository's past runs. The page computes none of them. The what-if mode (405) calls the same module.
6. **Unknown is unknown**: an estimate without enough history reads "unknown" with the number of samples it has, never zero and never a guess dressed as a number. An estimate carries its sample count and its spread.
7. **Bottleneck warning**: the preview warns in one line when the action's estimate would push RAM past the upper edge of its band, push the temperature admission (308) to a hold, start later than the hub's wait threshold, exceed the provider's remaining pace for the day, or leave fewer Higgsfield credits than the budget's reserve. The matching chip pulses. A warning never blocks: the operator decides, and the queue's admission protects the machine as before.
8. **No extra polling**: the HUD's values travel in the 15 s read of the galaxy (394 decision 5); previews are computed on request for the one action looked at.
9. **Assets before code**: implemented only after the assets of 407 exist and Higgsfield is connected (394 decision 8).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves, assets of 407 exist?"}
        P2 -- "✏️ corrections or ⏳ no assets" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📊 A · HUD"]
        A1["🔢 Six readings in the galaxy feed"] --> A2["🏷️ One row of chips, bands, stale marks"]
        A2 --> A3{"🧪 Unit and e2e green at both widths?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🧮 B · Estimator"]
        B1["📐 galaxy_costs.py from measured history"] --> B2["❔ Unknown with sample count"]
        B2 --> B3{"🧪 Unit and integration green?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> C1
    subgraph C["⚠️ C · Preview and warning"]
        C1["🃏 Preview block on cards and menu"] --> C2["🚧 Bottleneck line, pulsing chip"]
        C2 --> C3{"🧪 E2E green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator compares three previews with what happened?"}
        CF -- "✏️ changes" --> B1
    end
    CF -- "👍 fits" --> D1["🏁 Skills integrates, one gate, commit with operator OK"]
```

## Acceptance Criteria

### HUD

- [ ] `/api/galaxy` carries `hud` with the six readings of decision 2, each with `value`, `unit`, `band` and `read_at` (integration).
- [ ] The HUD row shows six chips on `#harbour/galaxy` and none on Home (e2e).
- [ ] At 1920×1080 and at 390×844 the row is one line and no chip's box leaves the bar (e2e bounding boxes).
- [ ] Two providers with usage show two entries in the tokens chip's sheet, each with tokens and cost (unit).
- [ ] The Higgsfield chip built from the ledger shows the last read balance, its date and the label "ledger" (unit over a ledger fixture).
- [ ] The energy gauge takes the worst band of RAM, CPU and temperature: with RAM in its upper band and the others calm it shows the upper band (unit over three cases).
- [ ] Three waiting Match cards show 3 on the attention chip (unit).
- [ ] A reading whose `read_at` is older than two cycles is greyed and shows its age (unit with a clock fixture).
- [ ] Activating each chip opens the page of decision 3 (e2e over the six).
- [ ] The HUD adds no request to the Harbour's read cycle (e2e over the network log for 60 s).

### Estimator

- [ ] For a job kind with ten recorded runs the duration estimate lies between the fastest and the slowest of them and carries `samples: 10` (unit).
- [ ] For a job kind without a recorded run every estimate is `null` with `samples: 0`, and the preview prints "unknown" (unit).
- [ ] The queue start estimate for an action equals the queue tool's own estimate for a job of that kind at that moment (integration against the queue's estimate).
- [ ] The preview route changes no state: the state directory's digest is equal before and after 20 calls (integration).

### Preview and warning

- [ ] The card of each action of 399 decision 2 contains the preview block with its five estimates (e2e over the action list).
- [ ] Hovering "start an agent" in a context menu shows the same five numbers the card then shows (e2e).
- [ ] An estimate whose RAM peak crosses the band's upper edge adds the one-line warning naming RAM and makes the energy chip pulse (unit over the warning rule, e2e on the chip's class).
- [ ] Each of the five warning conditions of decision 7 produces its own line and no other (unit over five fixtures).
- [ ] With a warning shown, accept is still enabled (e2e).

### Tests

- Unit:
  - [ ] Readings, worst-band gauge, stale marks, estimates from history, unknown, the five warning rules.
- Integration:
  - [ ] `hud` in the feed from a hub fixture; preview route against recorded queue history; agreement with the queue's estimate.
- E2E:
  - [ ] In CI: the row at both widths, chips to pages, preview on cards and on hover, a warning with accept enabled.
