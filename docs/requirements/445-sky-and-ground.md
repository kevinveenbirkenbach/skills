# 445 - Sky and Ground

## User Story

As the operator, I want one living picture behind the whole hub, the real sky above, a ground of my choice below it and the real weather between them, so that the hub feels like one place all day long, the harbour is part of it instead of a box on a page of its own, and my laptop stays as fast as it is.

## Decisions (from the owner, 23 December 2026)

1. **Cosmos** lies behind every page of the hub.
2. **One ground**: the lower area is one ground. The operator chooses it or hides it: the own horizon of cosmos (default), the real skyline of the horizon repository, or the harbour diorama.
3. **Full width**: every ground fills the whole lower area over the full width, without a box, and flows into the sky and the page.
4. **The harbour tab goes.** A button hides the cards and shows the same harbour large, to look at and to click. In this large view it also has the full width and flows into the background.
5. **Calm behind the pages**: as a background the harbour is nearly a still picture that changes on news. Full motion only in the large view.
6. **Real skyline**: with a switch, off until the operator turns it on. The hub loads the elevation tiles itself, the browser asks nobody.
7. **Weather** behind every page, with a switch, off until the operator turns it on. The hub asks Open-Meteo at most every 15 minutes and names only the rough area, about 11 km.

## Proposals (not confirmed)

Nothing here has the owner's yes. Each point can be changed without touching a decision above.

### The sky

- **P1 Vendored, not loaded**: the 29 files of `<cosmos-sky>` v0.10.0 (commit `a14ce66eae3886a6498a54e63ae606c014f9381f`, 312 kB) lie in `orchestrator/vendor/cosmos/` with `LICENSE`, `NOTICE.md` and a `PIN.json` that holds a sha256 per file, as `vendor/rank/PIN.json` does. Reason: the hub works offline and the browser asks nobody. Rejected: loading cosmos from its own domain (a second host learns every visit, and the content policy would have to open); one bundled file (the sum per file of the release is lost).
- **P2 The hub's settings are the one truth.** Cosmos remembers its own choices in a cookie that wins over the attributes. On load the hub writes its setting through `cosmos.settings`, and it follows `cosmos:change` when the operator uses the panel of cosmos. Reason: two memories drift apart. Rejected: leaving the choice to the cookie (another browser shows another ground); hiding the panel of cosmos (it carries the credits).
- **P3 Light and dark follow the same sun.** The hub changes its colours at 4° sun height, cosmos fires `cosmos:change` only between its stages, and 4° lies inside one of them. The hub reads `--cosmos-sun-altitude` in the 30 s tick it already has and hands it to `Ambience.modeAt`. Reason: tried without it, a light page stood on a dark sky and the page counter could not be read. Rejected: a second sun calculation in the hub.
- **P4 A saved place or the time zone**: latitude and longitude 0/0 mean "not set". Then the hub sets no place on `<cosmos-sky>`, which takes the town of the browser's time zone. The skyline and the weather stay off until a place is saved.
- **P5 Key `h`** opens the exploring view of cosmos instead of the old "look at the sky". The hub's own view angle setting `space.sky` goes with the code that used it.

### The ground

- **P6 Two things, two controls**: `sky.ground` is the look (`horizon`, `skyline`, `harbour`, `none`), `sky.skyline` is the permission to load tiles. Choosing the skyline while the permission is off asks for both in one signature. Reason: the operator can change the look and come back without a new request to anybody. Rejected: the choice as the only control (the decision asks for a switch).
- **P7 An element of the hub, later a slot**: the harbour ground is one element of the hub's page, fixed to the window, behind the cards and in front of the weather; cosmos hides its own horizon meanwhile. When cosmos ships its slots the element moves into `slot="ground"` unchanged. Reason: the slots are planned, not built, and nothing here has to wait. Rejected: waiting for the next cosmos release; a change in cosmos for the hub.
- **P8 The quay first**: the hub has two harbours, the drawn quay of [317](317-shipyard-busy-picture.md) at `#harbour/bay` and the 3D island of [346](346-harbour-island-diorama.md) at `#harbour/island`. The quay becomes the ground, the large view shows both. Reason: the quay is the picture that stands in a box today, it fills the width by itself, its lamps burn at night, and it needs no 3D; the island in motion takes more than one whole core on a laptop without a graphics card (see Numbers). Rejected: the island first (its title is "diorama", so the owner may mean it: open question 1).
- **P9 One still, then nothing**: the quay is painted once, from the lighthouse to the right, in a size that follows the height of the window. It is painted again when the picture would differ (another agent, another place, another ship), when the stage of the sky changes and when the window changes its size, at most once a minute, never in a hidden tab. Its light follows the stage of the sky, not the clock. Rejected: a slow animation (it never rests); a prepared picture file (it would not know today's agents).
- **P10 Not a word in the background**: no names, tags, bubbles or numbers in the ground. It is hidden from assistive technology. Reason: text behind text is noise, and a screen share shows less.

### The large view

- **P11 A button beside the other actions** (`bi-water`, "Show the harbour") in the top bar, key `Shift+H`. It opens the harbour whatever ground is chosen. The same button, `Esc` or the key brings the page back exactly as it was. Rejected: a button only while the harbour is the ground (the harbour would be out of reach on the other three).
- **P12 The old addresses stay**: `#harbour`, `#harbour/bay`, `#harbour/island` and `#harbour/queue` open the large view. Only the entry in the tab bar goes. Reason: bookmarks, Tasks › Queue and [395](395-galaxy-strategy-view.md) (`#harbour/galaxy`, key V) use them. Rejected: a new address, or a view without one (no way back with the browser's button).
- **P13 The large view stands in the page**, not in cosmos: a slot takes no clicks. Its canvas fills the window behind the top bar and the dock, transparent above the line, so the same sky stands above it.

### Skyline and weather

- **P14 The hub loads one fixed block of tiles**, the tile of the place and its neighbours in every direction, whole, in the order of the rows, once: 3 × 3 tiles where a tile is at least 25 km wide, else 5 × 5. That always holds the 4 to 16 tiles `horizon.js` asks for. Tiles never change, so they are kept under `/state/sky/` until the place changes or the switch goes off. Reason: Amazon then learns the middle tile, a square of 17 to 33 km depending on the latitude, and nothing finer from the pattern. Rejected: passing on what the browser asks for (the pattern narrows the place); the proxy of the horizon role (it refuses a page on localhost).
- **P15 A secret in the path guards both routes.** `horizon.js` and `weather.mjs` ask without cookies, so the session cannot guard them. The hub makes a random word at every start and puts it into `tiles="/sky/<word>"` and `source="/sky/<word>"`; only a page behind the session gets it. Rejected: open routes (any page in the browser could probe the place); a query (both libraries build the address themselves).
- **P16 The hub names the cell.** It rounds the place to 0.1° once and hands this cell to `<weather-layer>`. Reason: Python and JavaScript round 47.65 differently, and a second rounding would ask for a neighbour that is refused.
- **P17 Weather moves only where it is cheap**: `full` with a graphics card, `still` without one and with reduced motion. Reason: see Numbers. Rejected: full rain everywhere.

## What becomes of the older requirements

- [002](002-cosmos.md): its section Orchestrator is done with slice 1. The other boxes are still open: they belong to the cosmos repository, whose v0.10.0 ships what most of them ask for, and to core.
- [317](317-shipyard-busy-picture.md): its picture, its steering and its tours stay; decision 21 (own tab) is replaced by slice 4.
- [346](346-harbour-island-diorama.md): decision 7 (cosmos v0.6.4, the Harbour only) is replaced by slice 1, decision 8 (weather for the hub's place) by slice 6, decision 9 (the frameworks know nothing of the hub) stays and holds here; the figures, sounds and ships are still open.
- [394](394-harbour-galaxy-world-model.md), [395](395-galaxy-strategy-view.md), [396](396-citadel.md), [397](397-planet-surfaces.md): still open and not touched. Their scenes open in the large view under `#harbour/galaxy`; whether the galaxy may also be a ground is a question for later.

## Slices

Each slice is one pull request and useful alone.

| # | What the operator gets | Files | Waits for |
| --- | --- | --- | --- |
| 1 | Cosmos behind every page, the old sky code gone | `vendor/cosmos/**`; `kvb_orchestrator/handler.py` (`VENDOR`, `VENDOR_ROUTE` with folders); `kvb_orchestrator/settings.py` (`space.sky` goes); `templates/index.html.j2`, `style-base.css`, `page-sky.js`, `ambience.js`, `page-state.js`, `page-boot.js`, `page-timers.js`, `page-settings.js`, `page-palette.js`, `page-load.js`, `page-space-steer.js`, `page-keyboard.js`, `space-view.js`, `shortcuts.js`, `page-constants.js` | pull request 45, which changes the same styles |
| 2 | The choice of the ground: own horizon or none, readable text on both | `kvb_orchestrator/settings.py` (`sky.ground`); `templates/page-settings.js`, `page-palette.js`, `page-sky.js`, `ambience.js` (`faint`), `style-base.css` | slice 1 |
| 3 | The harbour as ground | new `templates/harbour/ground.js`; `templates/page-harbour.js` (scene without the page), `harbour/art/page.js` and `harbour/view/tint.js` (light by stage), `page-sky.js`, `app.js.j2`, `index.html.j2`, `style-base.css` | slice 2 |
| 4 | The button and the large view, the tab gone | `templates/nav.js` (a list of shown tabs beside the list of known addresses, today one list is both), `page-harbour.js`, `harbour/island/page.js` and `stage.js`, `page-screens.js`, `page-palette.js`, `page-context.js`, `page-keyboard.js`, `shortcuts.js`, `keymap.js`, `index.html.j2`, `style-frame.css`, the harbour styles | slice 1; 3 and 4 may come in either order |
| 5 | The real skyline | new `kvb_orchestrator/sky.py`; `handler.py`, `exchange.py` (the log), `settings.py` (`sky.skyline`), `view.py` (the word for the page); `page-settings.js`, `page-sky.js` | slice 2 |
| 6 | The weather | `vendor/weather/**`; `kvb_orchestrator/sky.py`, `handler.py`, `settings.py` (`sky.weather`); `templates/index.html.j2`, `page-settings.js`, `page-sky.js`, `harbour/view/weather.js` | slice 5 for the guarded route; the answer to open question 2 |

The map of the horizon repository is no slice here: it waits for the next cosmos release, which shows the line OpenStreetMap asks for.

### Traps for slice 1, tried on a throwaway copy

- `html { background: #05070d; }` in `style-base.css` hides the sky: cosmos draws nothing behind an opaque page. Keep the colour for `html:not([data-cosmos-mode="full"])` only, so the page is still dark when cosmos is switched off.
- `VENDOR_ROUTE` takes one flat name. Cosmos imports its files by relative path (`./astro/astro.js`), so the route has to take folders, and it answers only names that stand in `VENDOR`.
- `modules.json` of cosmos says which name each file is served under: `cosmos.mjs` becomes `cosmos.js`.
- The page is a set of classic scripts, cosmos is a module: `<script type="module" nonce="…" src="/vendor/cosmos/cosmos.js">` runs after them, so `window.cosmos` is not there while the page starts.
- `valid_settings` refuses unknown keys, and `Settings` answers a refused file with the default settings as a whole. A stored `space.sky` therefore has to be dropped in `migrated()`, or the operator loses every setting at the first start. The new section `sky` of slice 2 belongs into `SETTINGS` and into `LATE`.
- The choice "Custom colors" goes to cosmos as `sky-top` and `sky-bottom`; "Always light" and "Always dark" change the page only, the sky stays real.
- `Ambience` keeps its colours, the contrast helpers, `modeAt`, `stage` and the radio schedule. Only the drawing and the sun, moon and star calculations go; the line `#sky-note` reads them from the exports of cosmos.
- `harbour/art/page.js` stops painting its own sky as soon as `window.cosmos` exists. That is wanted, and the harbour stage then needs a transparent background.

## Security

**What leaves the host.** Slices 1 to 4: nothing. Slice 5 and 6 only after the operator has turned the switch on with the passkey:

| To whom | When | What | What it tells |
| --- | --- | --- | --- |
| Amazon S3, `s3.amazonaws.com`, bucket `elevation-tiles-prod` | once, when the skyline is turned on or the place changes; a failed tile again after 15 minutes at the earliest | the address of the host and 9 or 25 tile numbers in a fixed block | that somebody at this address looks at a square of 17 to 33 km |
| Open-Meteo, `api.open-meteo.com` | at most every 15 minutes while a page is open | the address of the host and one cell of 0.1° | an area of about 11 km, 7 km from west to east at 50° latitude |

Both see the address of the host, which often tells the town by itself. The requests carry a plain name (`User-Agent: hub`), no cookie, no version, no referrer. The browser asks nobody but the hub.

**Content policy: no change.** `INDEX_CSP` in `kvb_orchestrator/view.py` stays as it is. Tried in Chromium with the unchanged policy: cosmos v0.10.0 with panel, exploring view, credits and skyline, and the weather layer with rain, reported no violation, and every request went to the hub's own address.

**One header more**: `Permissions-Policy: geolocation=()` on the page. The panel of cosmos has a button for the precise location. That place would win over the saved one and stay in the browser.

**What an attacker in another tab could learn.**

- Reading is closed: another origin cannot read an answer of the hub, and the hub sends no `Access-Control-Allow-Origin`.
- Guessing is what the secret in the path stops. Without it a foreign page could load `<img src="http://127.0.0.1:<port>/sky/…/<tile>.png">` for many tiles and see from "loaded" or "failed" which block the hub knows. So every request without the right word gets the same `404`, before any place is compared, in constant time, whatever tile it names.
- The two routes also check the `Host` header like every other route (a foreign name that points to 127.0.0.1 is refused), refuse `Sec-Fetch-Site` other than `same-origin`, and answer with `Cross-Origin-Resource-Policy: same-origin`.
- With the right word the hub still serves only its own block and its own cell. It never fetches what a request names, so nobody can use it to reach other hosts.
- Cookies are shared between all ports of localhost. The cookies of cosmos and weather hold choices, never a place.

**No log line names the place.** `log_request` and the error line of `attempt()` in `kvb_orchestrator/exchange.py` write the path, and the path of both routes holds tile or cell. They write `/sky/…` instead, without the word and without the rest. An error of a fetch is logged with its type and the host only.

**What stays open, on purpose.** Whoever has a session of the hub reads the exact place in `/api/state`, as today. A real skyline on a shared screen or in a screenshot shows where the operator lives to somebody who knows the hills; the switch says so beside its label. A browser extension with access to the page sees everything in it.

**What comes in.** A tile is kept only if it is a PNG of 256 × 256 pixels below 1 MB; a weather answer only if it is JSON below 64 kB, and the hub passes on only the fields the layer reads. No redirect is followed.

## Numbers

Measured on 23 December 2026 on 4 shared cores of an Intel Xeon at 2.30 GHz without a graphics card, Chromium headless with software rendering, window 1366 × 768, `#tasks/list` with example data, 60 s at rest, animations of the hub off. "Core" is the share of one core, all browser processes together; memory is what the browser holds in all, and it swings by up to 90 MB between runs of the same page.

| Page | Processor, two runs | Memory, two runs |
| --- | --- | --- |
| The old sky, today | 2.0 % and 2.0 % of a core | 252 and 251 MB |
| Cosmos, own horizon | 2.1 % and 2.3 % | 191 and 255 MB |
| Cosmos, no ground | 2.2 % and 2.2 % | 189 and 258 MB |
| Cosmos, real skyline | 2.0 % and 2.2 % | 262 and 171 MB |
| The quay as a still ground | 2.1 % | 183 MB |
| The island as a still ground | 1.9 % and 2.1 %; one still takes 0.9 s | 315 and 223 MB |
| Own horizon and still rain | 2.4 % | 287 MB |
| Own horizon and moving rain | 20.2 % | 249 MB |
| Large view: the quay with nothing happening | 1.9 % | 205 MB |
| Large view: the island | 121.8 %, with reduced motion 118.8 % | 397 and 391 MB |

What follows from it:

- Cosmos costs no more than the old sky, and no ground costs measurable processor time at rest.
- The island in motion takes more than a whole core without a graphics card, and it takes the same with reduced motion, because it keeps drawing. Slice 4 stops that: with reduced motion the island draws on a change only.
- Rain in full motion takes a fifth of a core all day long, still rain nothing.
- One animation the hub has today, the heartbeat glow of a running task, takes about 19 % of a core without a graphics card. It is not part of this requirement, and it hides every saving made here.

Limits for the slices, on such a machine, compared with the same page without a ground in the same run: at most 1 percentage point more processor time and 80 MB more memory at rest for every ground; one new still in at most 1.5 s of processor time; the large view at rest at most 5 % of a core for the quay; at most 30 frames per second for the island and at most half a core without a graphics card, by fewer frames.

**Readable text.** Worst case over all heights of the sun and over a white and a black ground:

| Text | On a card (92 % glass) | On a bar (80 % glass) | Bare on the sky |
| --- | --- | --- | --- |
| `text` | 12.0 : 1 | 7.9 : 1 | 1.2 : 1 |
| `muted` | 6.3 : 1 | 4.2 : 1, on every real ground 5.2 : 1 | 1.0 : 1 |
| `faint` | 3.3 : 1 | 2.2 : 1 | 1.0 : 1 |

So `text` and `muted` hold on every ground. `faint` fails already today (4.0 : 1 on the dark panel without any glass) and gets new values in slice 2. No text may stand bare on the sky: the page counter below the task list does today and cannot be read over a dark ground at noon; it gets a plate.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement 445 and preview"] --> P2{"✅ Owner says yes?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "👍 yes" --> A1
    subgraph A["🌌 A · Slices 1 and 2: sky and choice"]
        A1["📌 Vendor cosmos v0.10.0 with a sum per file"] --> A2["🧹 Old sky code out, light and dark from the same sun"]
        A2 --> A3["🌅 Choice of the ground, readable text"]
        A3 --> A4{"🧪 Unit, integration, e2e at 390, 1366, 1920 green?"}
        A4 -- "🔴 no: fix" --> A2
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["⚓ B · Slices 3 and 4: the harbour"]
        B1["🖼️ Harbour as a still ground"] --> B2["🌊 Button, large view, tab gone"]
        B2 --> B3{"📏 Within the limits without a graphics card?"}
        B3 -- "🔴 no: fewer frames, smaller picture" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Owner looks at it for a day"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🏔️ C · Slices 5 and 6: skyline and weather"]
        C1["🔐 Guarded route, fixed block of tiles, silent log"] --> C2{"🛡️ Security review finds nothing open?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> C3{"❓ Open-Meteo allowed for this use?"}
        C3 -- "🔁 no: other source" --> C4["🌦️ Weather with the chosen source"]
        C3 -- "🟢 yes" --> C4
    end
    C4 --> D1["🏁 Gate, review, release by the owner"]
```

## Acceptance Criteria

### Slice 1: cosmos behind every page

- [ ] `orchestrator/vendor/cosmos/PIN.json` names the tag `v0.10.0`, its commit, the licence and a sha256 for each vendored file; the test fails on a changed, a missing and an extra file.
- [ ] `/vendor/cosmos/cosmos.js` and `/vendor/cosmos/astro/astro.js` answer 200 as JavaScript; `/vendor/cosmos/PIN.json`, `/vendor/cosmos/../rank/PIN.json` and a name that is not listed answer 404.
- [ ] `INDEX_CSP` is unchanged, and no view of the hub reports a violation of it.
- [ ] Every view of the hub shows one `<cosmos-sky>` that draws (`data-cosmos-mode="full"` on the page, `paints` above 0).
- [ ] `drawSky`, `drawMoon`, `skyReading` and the sun, moon and star calculations of `ambience.js` are gone; the radio schedule and its tests are unchanged.
- [ ] The page turns dark below 4° sun height and light above it, within 30 s, on a clock that is moved from 3.5° to 4.5°.
- [ ] With latitude and longitude 0/0 the element carries no place; with a saved place it carries that place.
- [ ] A settings file with the old `space.sky` loads with every other setting kept.
- [ ] `h` opens the exploring view, `Esc` closes it and the page answers keys again.
- [ ] The page sends `Permissions-Policy: geolocation=()`.

### Slice 2: the choice of the ground

- [ ] Settings › Sky and the command palette offer own horizon and none; slices 3 and 5 add harbour and real skyline. A saved choice shows in every browser after a reload.
- [ ] A choice made in the panel of cosmos and the one in the settings never differ after a reload.
- [ ] `none` shows sky down to the lower edge.
- [ ] `text`, `muted` and `faint` reach 4.5 : 1 on cards and bars over every ground, for every sun height from −90° to 90° in steps of 1°, and in a dark, a light and a custom theme.
- [ ] No text stands bare on the sky: every text of every view has a card, a bar or a plate behind it.

### Slice 3: the harbour as ground

- [ ] The harbour fills the full width at 390, 1366 and 1920 px, without a border, a round corner or a gap, and its sky is transparent: the pixel row above its hills is the row cosmos drew.
- [ ] It holds no text, takes no click and no focus, and has `aria-hidden="true"`.
- [ ] With an unchanged hub it is painted once in 10 minutes; a new agent on the quay brings one new paint within 60 s; ten changes in a minute bring one.
- [ ] It is painted again when the stage of the sky changes, at night with its lamps on.
- [ ] A hidden tab paints nothing and reads nothing.

### Slice 4: the button and the large view

- [ ] The tab bar has no Harbour entry; `#harbour`, `#harbour/bay`, `#harbour/island` and `#harbour/queue` open the large view.
- [ ] The button and `Shift+H` hide the cards and show the large harbour from every view, whatever the ground is; the same button, `Shift+H` and `Esc` bring back the view with its filter, its scroll position and the focus.
- [ ] `Esc` closes an open card, menu or tour of the harbour first.
- [ ] Top bar, dock, alarm banners and notices stay visible and usable in the large view; the hidden cards take no focus.
- [ ] The harbour reaches all four edges of the window behind the bars, at 390, 1366 and 1920 px.
- [ ] At 390 px the top bar keeps its height with the new button; the controls of the island move into the dock, because they burst the bar today (tried).
- [ ] Everything of 317 that could be clicked, dragged and steered on the page still can: its e2e tests stay green.
- [ ] With reduced motion the island draws on a change only: at most 5 % of a core at rest without a graphics card.

### Slice 5: the real skyline

- [ ] With the switch off the hub sends no request to `s3.amazonaws.com`; turning it on needs the passkey; turning it off deletes `/state/sky/`.
- [ ] The hub asks for the whole block in a fixed order, once, and never for a tile a browser names.
- [ ] A request without the right word, with a wrong word, for a tile outside the block and with the switch off gets the same 404 with the same body and headers.
- [ ] A foreign `Host`, `Sec-Fetch-Site: cross-site` and `same-site` are refused.
- [ ] After an hour with skyline and weather on, no log line holds a tile number, a cell, a latitude, a longitude or the word.
- [ ] A redirect, a wrong picture, a picture that is too large and an answer that is too slow are refused; the own horizon stays, and the settings show one line about it.
- [ ] The eleven notices for the elevation data are one click away in Settings › Sky.

### Slice 6: the weather

- [ ] With the switch off neither browser nor hub asks for weather and no `<weather-layer>` is in the page.
- [ ] In one hour with three open tabs, two restarts and a changed place the hub asks Open-Meteo at most five times, and at most once in any 15 minutes; a failed ask counts.
- [ ] Every ask names one decimal for latitude and longitude.
- [ ] Settings › Sky and the status line show "Weather data by Open-Meteo.com" with its link while the switch is on.
- [ ] Without a graphics card and with reduced motion the rain stands still.
- [ ] The harbour takes its weather from the same answer and asks for none itself.

### Tests

- **Unit**
  - [ ] The sums of the vendored files, and the names the vendor route takes.
  - [ ] The rounding of the cell at 47.65, −0.04, 90 and 180, and the block of tiles at 0°, 47.7°, 52° and 70° latitude and across 180° longitude.
  - [ ] The contrast of every text colour over the whole range of the sun and the darkest and lightest pixel of each ground.
  - [ ] The scheduler of the still: once per change, at most once a minute, never while hidden.
  - [ ] The move of an old settings file.
- **Integration**
  - [ ] The two sky routes against a fake S3 and a fake Open-Meteo: the guard, the limits, the restart, the deleted cache, the log.
  - [ ] The policy header is unchanged and the new header is sent.
- **E2E**
  - [ ] Every view with every ground, day and night, at 390, 1366 and 1920 px, with a screenshot per state for the owner.
  - [ ] The button from three different views and back, by mouse, key and touch.
  - [ ] A browser that refuses every address but the hub's: everything still draws.
  - [ ] The table under Numbers again, on the machine of the gate, in the log of the hardening run; no test in CI measures processor time.

## Open questions for the owner

1. **Which harbour is "the harbour diorama"?** The drawn quay with its lamps or the 3D island? The preview shows both. Taken until then: the quay.
2. **Is the hub used for business?** Open-Meteo is free without a key for non-commercial use only. If yes: a paid key, or Bright Sky with the data of the German weather service (free for every use, Germany and its borders), which the weather library already reads. Taken until then: Open-Meteo as decided, slice 6 waits for the answer.
3. **May the rain stand still on a laptop without a graphics card?** In motion it takes a fifth of a core all day. Taken until then: yes.

## Links

- [001](001-agent-orchestrator.md): the sky as it was; [306](306-hub-design-standard.md): the design standard for the button; [408](408-galaxy-performance-tiers.md): how the galaxy finds out about the graphics card, slice 6 uses the same answer.
- cosmos requirements 005, 006 and 007, horizon and weather in their own repositories. Nothing about the hub goes into them.
