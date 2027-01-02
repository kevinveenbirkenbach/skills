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
7. **Weather** behind every page, with a switch, off until the operator turns it on. The hub asks the source of decision 9 at most every 15 minutes and names only the rough area, about 11 km.
8. **The harbour is the drawn quay** of [317](317-shipyard-busy-picture.md), not the 3D island: that is the harbour diorama of decision 2, and so the harbour the button of decision 4 shows large.
9. **The weather source follows the use.** The operator chooses in the hub between private and business use: private takes Open-Meteo, which is free for non-commercial use only, business takes the data of the German weather service through Bright Sky, free for every use. This replaces the answer given earlier the same day, private use only.
10. **Rain moves behind the pages only with a graphics card.** Without one it stands still there.
11. **The holder of the claim `work/cosmos` builds slice 1**, and Skills only reviews it. This confirms decision 10 of [002](002-cosmos.md).

## Proposals (operator-confirmed 2026-12-23, except what the first paragraph names)

The owner accepted P1 to P21 on 23 December 2026. They keep their numbers, because the slices and boxes below point to them. No yes of its own has what came later: P21, written anew for decision 9 as it stands now; the galaxy in P10, P14 and P15; the rule and the top layer for the alarm in P6; the radius and the 60 s in P16; the cookie and the header in P18; the list of renderers in P19; the light grey in P20. Below, the owner is who decides and the operator is who uses the hub; today both are one person.

### The sky

- **P1 Vendored, not loaded**: the 29 files of `<cosmos-sky>` v0.10.0 (commit `a14ce66eae3886a6498a54e63ae606c014f9381f`, 312 kB) lie in `orchestrator/vendor/cosmos/` with `LICENSE`, `NOTICE.md` and a `PIN.json` that holds a sha256 per file, as `vendor/rank/PIN.json` does. Reason: the hub works offline and the browser asks nobody. Rejected: loading cosmos from its own domain (a second host learns every visit, and the content policy would have to open); one bundled file (the sum per file of the release is lost). The address carries the version (`/vendor/cosmos/0.10.0/cosmos.js`), because the browser keeps vendored files for a day and would mix old and new ones after an update.
- **P2 The hub's settings are the one truth.** Cosmos remembers its own choices in a cookie that wins over the attributes, so on load the hub writes its values through `cosmos.settings`:
  - always the same: `mode` full, `wiki` off, `map` off; `skyline` off until slice 5; `horizon` on until slice 2;
  - from the hub's settings: `horizon` from slice 2, `skyline` from slice 5, see the table;
  - left to the browser: `labels`, `orientation`, `planets`, `paths`, `span`, `daystars`, `constellations`.

  Values of the first line are written back at once, whatever is open. Of the second line a `cosmos:change` is saved only while the panel of cosmos is open (`cosmos.settings.open`), and at any other time the hub writes its value back. It writes only what differs: each write fires `cosmos:change` again, and without this check the page never rests (tried). Reason: two memories drift apart, and every program on another port of localhost can write that cookie. Rejected: leaving the choice to the cookie (another browser shows another ground); hiding the panel of cosmos (it carries the credits). The panel gets an entry "Sky: panel and credits" in the command palette, because its own key is out of reach on a phone.

  | `sky.ground` | `horizon` of cosmos | `skyline` of cosmos | A click in the panel saves |
  | --- | --- | --- | --- |
  | `horizon` | on | off | horizon off: `none`; skyline on: `skyline` |
  | `skyline` | on | on | horizon off: `none`; skyline off: `horizon` |
  | `harbour` or `none` | off | off | horizon on: `horizon`; skyline on: `skyline` |

  Skyline turned on in the panel asks for the passkey as in the settings, if the permission of P8 is missing; without the signature the hub writes the old values back.
- **P3 Light and dark follow the same sun.** The hub changes its colours at 4° sun height, a height at which cosmos changes no stage and reports nothing. The hub reads `--cosmos-sun-altitude` in the 30 s tick it already has and hands it to `Ambience.modeAt`. Cosmos writes that value once a minute, so the page follows at most 90 s later. While there is no value yet, the page keeps its last mode, at first the one the browser prefers, and it draws once more as soon as cosmos is ready. Reason: tried without it, a light page stood on a dark sky, and a missing value read as "dark" at noon. Rejected: a sun calculation of the hub's own.
- **P4 A saved place or the time zone**: latitude and longitude 0/0 mean "not set". Then the hub sets no place on `<cosmos-sky>`, which takes the town of the browser's time zone. The skyline and the weather stay off until a place is saved. The place never stands in the source of the page: the script of the page sets it from `/api/state`.
- **P5 The past has its own sky, as today.** While the page shows a chosen time or a replay, the hub sets `time` on `<cosmos-sky>` to that moment and takes it away when the page is live again.
- **P6 Key `h`** opens the exploring view of cosmos instead of the old "look at the sky" and leaves it again. Cosmos hides the whole page meanwhile, alarms too, and the hidden page would still take keys. So the hub keeps alarm banners and notices on top, in a box of their own beside the page, and makes the rest `inert` (tried: the alarm can be clicked, Tab reaches nothing hidden). A box of their own is not enough by itself: cosmos sets `opacity: 0 !important` on every child of `body` but its own and lies at the highest `z-index`, so the box needs a stronger `!important` rule of the hub and the top layer (`popover="manual"`). `Esc` closes only the exploring view or the panel, not a notice with it. The view angle setting `space.sky` is no longer used.
- **P7 Which pages**: "every page" means every view of the hub's page `/`. The stored review pages, the encoder page and the short answers around the sign-in are documents of their own with a stricter policy and stay plain. Rejected: opening their policy for a picture.

### The ground

- **P8 Two things, two controls**: `sky.ground` is the look (`horizon`, `skyline`, `harbour`, `none`), `sky.skyline` is the permission to load tiles. Choosing the skyline while the permission is off asks for both in one signature. Reason: the operator can change the look and come back without a new request to anybody. Rejected: the choice as the only control (the decision asks for a switch).
- **P9 An element of the hub, later a slot**: the harbour ground is one element of the hub's page, fixed to the window, behind the cards and in front of the weather; cosmos hides its own horizon meanwhile. When cosmos ships the slots the owner has announced, the element moves into `slot="ground"` unchanged. Reason: v0.10.0 has no slots, and nothing here has to wait. Rejected: waiting for the next cosmos release; a change in cosmos for the hub.
- **P10 The island stays one step away**: the hub has two harbours, the quay at `#harbour/bay` and the 3D island of [346](346-harbour-island-diorama.md) at `#harbour/island`, and beside them the galaxy of [395](395-galaxy-strategy-view.md) at `#harbour/galaxy`. The button opens the quay; the island and the galaxy open in the same large view at their old addresses, never as a ground. Reason: 346 is still open and decision 8 does not say that the island goes; the island in motion takes more than one whole core on a laptop without a graphics card (see Numbers), so it runs only while somebody looks at it. Rejected: a second harbour among the grounds (decision 8); taking the island out (nobody asked for that).
- **P11 One still, then nothing**: the quay is painted once, from the lighthouse to the right, in a size that follows the height of the window. It is painted again when the picture would differ (another agent, another place, another ship), when the stage of the sky changes and when the window changes its size, at most once a minute, never in a hidden tab. Its light follows the stage of the sky, not the clock. Rejected: a slow animation (it never rests); a prepared picture file (it would not know today's agents).
- **P12 Not a word in the background**: no names, tags, bubbles or numbers in the ground. It is hidden from assistive technology. Reason: text behind text is noise, and a screen share shows less.

### The large view

- **P13 A button beside the other actions** (`bi-water`, "Show the harbour") in the top bar, key `Shift+H`. It opens the harbour whatever ground is chosen. The same button, `Esc` or the key brings the page back exactly as it was. Rejected: a button only while the harbour is the ground (the harbour would be out of reach on the other three).
- **P14 The old addresses stay**: `#harbour`, `#harbour/bay`, `#harbour/galaxy`, `#harbour/island` and `#harbour/queue` open the large view, `#harbour` alone always the quay (today it names no view, so the last one could come back). Only the entry in the tab bar goes. Reason: bookmarks, Tasks › Queue and [395](395-galaxy-strategy-view.md) (`#harbour/galaxy`, key V) use them. Rejected: a new address, or a view without one (no way back with the browser's button).
- **P15 The large view stands in the page**, not in cosmos: a slot takes no clicks. Its canvas fills the window behind the top bar and the dock, transparent above the line, so the same sky stands above it. While it is open, `horizon` and `skyline` of cosmos are off, so no mountain stands behind the harbour; the chosen ground returns on closing. The controls stay in the top bar as decision 3 of [346](346-harbour-island-diorama.md) asks; only up to 640 px they move into the dock, because they burst the bar there today (tried). The galaxy fills the window too but keeps its dark stage: it shows space of its own, and a second sky behind it would mix two pictures.

### Skyline and weather

- **P16 The hub loads one fixed block of tiles**, once, whole, in the order of the rows. The place is rounded to 0.01°, as `horizon.js` does; that names the middle tile, and from there on only the middle tile counts: `n = ceil(25 km / width of the middle tile at its edge nearer to the pole)`, and the block is `(2n + 1)²` tiles around it, so 9 or 25. The width is taken on the radius `EARTH` of `horizon.js`, on which it measures its 25 km, not on its `CIRCUMFERENCE`: with that one the block misses a tile near 50.28° latitude. The whole block has 60 s; what is missing then counts as failed. It is loaded again only when the middle tile changes. Tiles never change, so they are kept under `/state/sky/` until then or until the switch goes off. Tried between 82° south and north: 400,000 random places, and every place in one tile gives the same block; every latitude of the 0.01° grid at the longitudes nearest to a tile edge, the worst ones, and the block always holds what `horizon.js` asks for. Reason: Amazon then learns the middle tile, a square of 17 to 33 km, and nothing finer from the pattern. Rejected: passing on what the browser asks for, or its own list of 4 to 16 tiles (the pattern narrows the place); the proxy of the horizon role (it refuses a page on localhost).
- **P17 The session guards both routes, not a secret.** `horizon.js` and `weather.mjs` ask without cookies, but they call the `fetch` that `session.js` already wraps. For addresses below `/sky/` it adds the guard header `X-Kvb-Orchestrator` beside the token of the tab and sends the cookie, so both routes pass `admitted()` like every other route. Tried with both libraries: a signed-in page gets every tile and the weather, a page of another port gets nothing, and after the end of the session both routes refuse. Rejected: a random word in the path (it outlives the sign-out, stands in the page and in the log, and goes stale at every restart); open routes (any page in the browser could probe the place).
- **P18 The hub names the cell.** It rounds the place to 0.1° once and hands this cell to `<weather-layer>`. Reason: Python and JavaScript round 12.25 differently, and a second rounding would ask for a neighbour that is refused. The layer keeps its mode in a cookie that wins over the attribute, and every program on another port of localhost can write it, so the hub writes its own value back through `settings` as P2 does for cosmos. The answer of the hub carries the header `X-Weather-Provider`; without it the layer shows nothing.
- **P19 One rule for all weather**: what decision 10 says of rain behind the pages holds for clouds too and for the large view: `full` with a graphics card, `still` without one, and `still` with reduced motion on any machine. The hub asks WebGL for the name of the renderer and takes the list of software renderers that `harbour/galaxy/tiers.js` already has; no WebGL and a missing or hidden name count as "no graphics card" here, while the galaxy starts such a machine at its middle quality. Reason: moving rain takes a fifth to a third of a core without a graphics card (see Numbers); that was measured behind a page, and in the large view the same layer draws. Rejected: a second list of renderers; full motion in the large view everywhere (that is the view with the island, which already needs half a core there).
- **P20 Glass and grey**: bars get 86 % glass instead of 80 %, `faint` becomes `#606a7b` (light) and `#8892a0` (dark), and text on a bar uses `muted`, not `faint`. Reason: with these values the worst case over all heights of the sun and over a white and a black ground is 4.5 : 1 (see Numbers). Rejected: `faint` on bars (it would have to be as strong as `muted`).
- **P21 One control with three choices**: `sky.weather` is `off` (the start), `private` or `business`. Nobody turns the weather on without saying which use it is, and a change between the two needs the passkey as turning it on does. Under `business` the hub never calls Open-Meteo, also when the other source fails or knows no weather for the place: it covers Germany and its borders, and elsewhere the sky sheet says that there is no weather for this place. The text beside the choices says that Open-Meteo is free for non-commercial use only. Reason: no start value can guess the use, and a wrong guess breaks the terms of the source. Rejected: a switch and a second setting that starts at private (easily overlooked); a field for a paid key (nobody needs one today).

## What becomes of the older requirements

- [002](002-cosmos.md): its section Orchestrator is done with slice 1. Its decision 10 (confirmed on 17 November 2026) gave this switch to the holder of the claim `work/cosmos`. Decision 7 of [346](346-harbour-island-diorama.md), four weeks younger, puts it into the hub's own work; decision 11 settles it: the holder builds slice 1 and Skills only reviews it. The old commit 2b31446 that brought cosmos 0.4.0 is not on GitHub, and nothing of it is needed: slice 1 starts from the tag v0.10.0. The other boxes are still open: they belong to the cosmos repository, whose v0.10.0 ships what most of them ask for, and to core.
- [317](317-shipyard-busy-picture.md): its picture, its steering and its tours stay; decision 21 (own tab) is replaced by slice 4, and in decision 17 the light of the picture follows the stage of the sky instead of the theme (P11).
- [346](346-harbour-island-diorama.md): decision 3 keeps its controls, but the picture no longer ends at the bars, it goes on behind them, and up to 640 px the controls stand in the dock (P15); its e2e test changes with that. Decision 7 (cosmos v0.6.4, the Harbour only) is replaced by slice 1, decision 8 (weather for the hub's place) by slice 6, decision 9 (the frameworks know nothing of the hub) stays and holds here; the figures, sounds and ships are still open.
- [167](167-settings-dissolved.md): "look at the sky" in the right-click menu stays and opens the exploring view of cosmos (P6).
- [394](394-harbour-galaxy-world-model.md), [395](395-galaxy-strategy-view.md), [396](396-citadel.md), [397](397-planet-surfaces.md): not changed here. The first scenes of 395 and 396 are built (22 of 33 and 15 of 25 boxes ticked), the other two are open. They open in the large view under `#harbour/galaxy`; whether the galaxy may also be a ground is a question for later.

## Slices

Each slice is one pull request and useful alone.

| # | What the operator gets | Files | Waits for |
| --- | --- | --- | --- |
| 1 | Cosmos behind every page, the old sky code gone | `vendor/cosmos/**`; `kvb_orchestrator/vendorfiles.py` (`VENDOR`), `handler.py` (`VENDOR_ROUTE` with folders); `kvb_orchestrator/view.py` (the header, the page without the place); `vendor/fetch.py` (checks a map of files too); `templates/index.html.j2`, `style-base.css`, `style-frame.css`, `page-sky.js`, `ambience.js`, `page-state.js`, `page-boot.js`, `page-timers.js`, `page-settings.js`, `page-palette.js`, `page-load.js`, `page-space-steer.js`, `page-keyboard.js`, `space.js`, `space-view.js`, `shortcuts.js`, `page-constants.js`; the tests of page, ambience, space, settings, poll cost, shortcuts, context menu and vendor files, and four e2e files | pull request 45 (the same styles), on the hub line of pull request 39; the holder of `work/cosmos` builds it (decision 11) |
| 2 | The choice of the ground: own horizon or none, readable text on both | `kvb_orchestrator/settings.py` (`sky.ground`); `templates/page-settings.js`, `page-palette.js`, `page-sky.js`, `ambience.js` (`GLASS`, `faint`), `style-base.css`, `style-frame.css` | slice 1 |
| 3 | The harbour as ground | new `templates/harbour/ground.js`; `templates/page-harbour.js` (scene without the page), `harbour/art/page.js` and `harbour/view/tint.js` (light by stage), `page-sky.js`, `app.js.j2`, `index.html.j2`, `style-base.css` | slice 2 |
| 4 | The button and the large view, the tab gone | `templates/nav.js` (a list of shown tabs beside the list of known addresses, today one list is both), `page-harbour.js`, `harbour/island/page.js` and `stage.js`, `harbour/galaxy/page.js` and `style.css`, `page-screens.js`, `page-palette.js`, `page-context.js`, `page-keyboard.js`, `shortcuts.js`, `keymap.js`, `index.html.j2`, `style-frame.css`, the harbour styles; `harbour/galaxy/tiers.js` (is there a graphics card), unless slice 6 came first; the e2e tests of the island and of the size of the quay | slice 1; 3 and 4 may come in either order |
| 5 | The real skyline | new `kvb_orchestrator/sky.py`; `handler.py`, `exchange.py` (the log), `slowlog.py` (the slow requests), `settings.py` (`sky.skyline`), `view.py` (`signed_changes`), `client/signing.py` and `templates/signitems.js` (the signed item of the switch); `templates/session.js`, `page-settings.js`, `page-sky.js` | slice 2 |
| 6 | The weather | `vendor/weather/**`; `kvb_orchestrator/sky.py`, `handler.py`, `settings.py` (`sky.weather`), `view.py` (`signed_changes`), `client/signing.py` and `templates/signitems.js` (the signed item of the switch); `templates/index.html.j2`, `page-settings.js`, `page-sky.js`, `harbour/view/weather.js`, `harbour/galaxy/tiers.js` (is there a graphics card), unless slice 4 came first | slice 5 for the guarded route |

Slice 1 is the largest: about twenty files of code and a dozen of tests. It stays one pull request, because a hub with half of each sky is of no use. The flow chart puts slice 5 after the harbour only to keep one thing in work at a time.

The map of the horizon repository is no slice here: it waits for the next cosmos release, which shows the line OpenStreetMap asks for.

### Traps for slice 1, tried on a throwaway copy

- `html { background: #05070d; }` in `style-base.css` hides the sky: cosmos draws nothing behind an opaque page. Keep the colour for `html:not([data-cosmos-mode="full"])` only, so the page is still dark when cosmos is switched off.
- `VENDOR_ROUTE` takes one flat name. Cosmos imports its files by relative path (`./astro/astro.js`), so the route has to take folders, and it answers only names that stand in `VENDOR`.
- `modules.json` of cosmos says which name each file is served under: `cosmos.mjs` becomes `cosmos.js`.
- The page is a set of classic scripts, cosmos is a module: `<script type="module" nonce="…" src="/vendor/cosmos/0.10.0/cosmos.js">` runs after them, so `window.cosmos` is not there while the page starts, `--cosmos-sun-altitude` is empty, and `Ambience.stage(NaN)` throws. A classic script gets the exports of cosmos with `import()` of the same address; that works under the unchanged policy (tried).
- `space.sky` stays in the settings for one release, unused: `valid_settings` refuses unknown keys, `Settings` answers a refused file with the default settings as a whole, and a tab that was open during the update stops drawing when `space.sky` is missing from the state (all three tried). A later release drops it in `migrated()`.
- The new section `sky` of slice 2 belongs into `SETTINGS` and into `LATE`. `LATE` fills only a section that is missing as a whole, and `section()` wants the exact keys: the keys that slices 5 and 6 add to `sky` would make the stored file invalid, and every setting would fall back to its default. So both slices fill their missing key, as `accounts_setting` does with `ACCOUNT_LATE`. An older release refuses a file with it, so the way back needs the settings file from before.
- `delete navigator.geolocation` returns true and removes nothing; `delete Navigator.prototype.geolocation` works.
- The alarm banners share one container with the top bar. Cosmos hides that container, so for P6 they have to move into a child of `body` of their own, with a rule against its `opacity: 0 !important` and in the top layer, or the alarm stays invisible.
- The choice "Custom colors" goes to cosmos as `sky-top` and `sky-bottom`; "Always light" and "Always dark" change the page only, the sky stays real.
- `Ambience` keeps its colours, the contrast helpers, `modeAt`, `stage` and the radio schedule. The drawing, the sun, moon and star calculations, `SKY`, `skyAt` and `starlight` go; the line `#sky-note` and the contrast test read them from the exports of cosmos. The tests of the radio stay, but their probe also asks for the sun and has to be split.
- `harbour/art/page.js` stops painting its own sky as soon as `window.cosmos` exists. That is wanted, and the harbour stage then needs a transparent background.

## Security

**What leaves the host.** Slices 1 to 4: nothing. Slices 5 and 6 only after the operator has turned the switch on with the passkey:

| To whom | When | What | What it tells |
| --- | --- | --- | --- |
| Amazon S3 in the USA, `s3.amazonaws.com`, bucket `elevation-tiles-prod`, and whoever reads the access log of that bucket | when the skyline is turned on or the middle tile changes, at most 3 blocks a day; a failed tile again after 15 minutes at the earliest | the address of the host and 9 or 25 tile numbers in a fixed block | that somebody at this address looks at a square of 17 to 33 km |
| By the choice of P21 one of the two: Open-Meteo, `api.open-meteo.com`, or Bright Sky, `api.brightsky.dev` | at most every 15 minutes while a page is open | the address of the host and one cell of 0.1° | an area of about 11 km, 7 km from west to east at 50° latitude; the times tell when the hub is in use |
| The name server and every network on the way | the same times | the host names in use | that the host uses these services, not which place |

What stays true whatever the hub does, and what the text beside the switches says:

- The elevation tiles come from servers in the USA. The copy in the EU, `elevation-tiles-prod-eu`, refused every request without an account (tried on 23 December 2026). Whoever builds slice 5 tries it again and writes it into the code instead if it answers.
- Each of these services sees the address of the host, which often tells the town by itself. On a journey the hub still names the saved cell, so the other network and the home cell can be linked.
- Two middle tiles after a corrected place tell that the place lies near their common edge. Near 31.4°, 64.7° and 77.7° latitude `horizon.js` changes its zoom inside a tile, and the square can shrink to a strip of 4 km.

**How the hub asks.** Both requests go through `transport.get` of the hub: https with a checked certificate, no redirect, a limit for time (10 s) and size. The three hosts are constants in the code; the setting chooses between the two for the weather and never holds an address. The requests carry no `User-Agent`, no cookie and no referrer; `Host` and `Accept-Encoding` are all they say (tried). The browser asks nobody but the hub.

**Content policy: no change.** `INDEX_CSP` in `kvb_orchestrator/view.py` stays as it is. Tried in Chromium with the unchanged policy: cosmos v0.10.0 with panel, exploring view, credits and skyline, and the weather layer with rain, reported no violation, and every request went to the hub's own address. One part of cosmos does not work under it, and that is wanted: the switch for Wikipedia in its panel. The hub turns `wiki` off again at once and says "Wikipedia is not used in the hub".

**No precise location.** The panel of cosmos has a button for it; the browser would then ask its own location service, and cosmos would keep the answer. The page sends `Permissions-Policy: geolocation=()`, and because not every browser follows that header, the first script of the page also takes `navigator.geolocation` away.

**What an attacker in another tab could learn.**

- Reading is closed: another origin cannot read an answer of the hub, and the hub sends no `Access-Control-Allow-Origin`.
- Guessing is closed by the guard header. Without it a foreign page could load `<img src="http://127.0.0.1:<port>/sky/…/<tile>.png">` for many tiles and see from "loaded" or "failed" which block the hub knows. An image cannot carry the header, and a `fetch` with it is stopped by the browser before it is sent. The hub refuses before it looks at tile, cell or switch, so the refusal says nothing about them.
- The two routes also check the `Host` header like every other route and answer with `Cross-Origin-Resource-Policy: same-origin` and `Cache-Control: no-store`.
- Behind the guard the hub still serves only its own block and its own cell. It never fetches what a request names, so nobody can use it to reach other hosts.
- **Cookies are shared between all ports of localhost.** Another local program that the operator opens as `http://localhost:<port>` receives the session cookie, and the cookie alone opens the page `/`. That is why the hub leaves the state out of the source of the page when sign-in is on, and why neither place nor cell may ever stand there. The cookies of cosmos and weather hold choices, never a place.

**No log line names the place.** The path of both routes holds tile or cell. Two places write paths down, and each needs the filter that writes `/sky/…` for everything that contains `/sky/`: `log_message` of `kvb_orchestrator/exchange.py`, through which every line goes, the refused and the malformed request too, and `slowlog.record`, which keeps each request of 2 s or more with its path in `slow-requests.jsonl` and shows it under `/api/slow`. Without the second one a slow tile would stay on the disk after the switch is off. An error of a fetch is logged with its type and the host only; a thread is never named after an address. The console of the browser does name tiles that failed; it belongs to the operator alone.

**The place itself.** Saving a place needs no passkey today. While the skyline or the weather is on it does, because each change makes the hub ask outside.

**What lies on the disk.** `/state/sky/` has mode 0700 and holds the tiles under running numbers, not under their names. It is deleted when the switch goes off, when the place is cleared or its middle tile changes, and once more when a load that was still running ends. The time of the last weather request lies outside of it, without the cell, so the limit of 15 minutes survives a restart and a deleted folder.

**What stays open, on purpose.** Whoever may read `/api/state` reads the exact place, as today: with sign-in every session of the hub, without sign-in every program on this machine, and so an agent that reads the state, whose provider then sees it. The panel of cosmos shows the place to 0.1°, on a shared screen too. A real skyline on a screenshot shows where the operator lives to somebody who knows the hills; the switch says so beside its label. A browser extension with access to the page sees everything in it.

**What comes in.** A tile is kept only if it is below 1 MB and starts as a PNG of 256 × 256 pixels; the hub reads this from the first bytes and never unpacks the picture, because a small file can unpack to many hundred megabytes. A weather answer is kept only if it is JSON below 64 kB, and the hub passes on only the fields the layer reads.

## Numbers

Measured in a cloud session on 23 December 2026, not on the operator's laptop, on 4 shared cores of an Intel Xeon at 2.30 GHz without a graphics card, Chromium headless with software rendering, `#tasks/list` with example data, at rest, animations of the hub off: two runs of 60 s at 1366 × 768 and one of 45 s at 1920 × 1080. The processor is the share of one core, all browser processes together; memory is what the browser holds in all, and it swings by around 90 MB between runs of the same page.

| Page | Processor at 1366 | Processor at 1920 | Memory at 1366 | Memory at 1920 |
| --- | --- | --- | --- | --- |
| The old sky, today | 2.0 % and 2.0 % | 2.0 % | 252 and 251 MB | 288 MB |
| Cosmos, own horizon | 2.1 % and 2.3 % | 2.2 % | 191 and 255 MB | 224 MB |
| Cosmos, no ground | 2.2 % and 2.2 % | 2.1 % | 189 and 258 MB | 292 MB |
| Cosmos, real skyline | 2.0 % and 2.2 % | 2.5 % | 262 and 171 MB | 298 MB |
| The quay as a still ground | 2.1 %, one run | 2.2 % | 183 MB | 245 MB |
| The island as a still ground, one still takes 0.9 s | 1.9 % and 2.1 % | 2.1 % | 315 and 223 MB | 289 MB |
| Own horizon and still rain | 2.4 % and 2.4 % | 3.0 % | 287 and 215 MB | 272 MB |
| Own horizon and moving rain | 20.2 % and 19.1 % | 29.4 % | 249 and 236 MB | 292 MB |
| Large view: the quay with nothing happening | 1.9 %, one run | 2.0 % | 205 MB | 272 MB |
| Large view: the island | 121.8 % and 120.4 % | 119.3 % | 397 and 327 MB | 403 MB |
| Large view: the island with reduced motion | 118.8 % and 114.6 % | not measured | 391 and 304 MB | not measured |
| Large view: the galaxy | not measured | not measured | not measured | not measured |

The page at 390 px was looked at but not measured: a phone has a graphics chip, and this machine says nothing about it.

What follows from it:

- Cosmos and every still ground cost at most 0.5 percentage points more than the old sky.
- The island in motion takes more than a whole core without a graphics card, and it takes the same with reduced motion, because it keeps drawing. Slice 4 stops that: with reduced motion the island draws on a change only. That fewer frames bring it below half a core is expected, not tried.
- Rain in full motion takes a fifth of a core all day long, on a large window nearly a third; still rain at most 1 percentage point.
- One animation the hub has today, the heartbeat glow of a running task, takes about 19 % of a core without a graphics card. It is not part of this requirement, and it hides every saving made here.

Limits for the slices, set as targets and not yet reached by a trial, on such a machine, the middle value of five runs each because the memory swings by about as much as its limit: at most 1 percentage point more processor time and 80 MB more memory at rest, for cosmos in slice 1 and for the ground `none` compared with the old sky, for every other ground and for still rain compared with `none`; one new still in at most 1.5 s of processor time; the large view at rest at most 5 % of a core for the quay; at most 30 frames per second for the island and at most half a core without a graphics card, by fewer frames.

**Readable text.** Worst case over all heights of the sun and over a white and a black ground:

| Text | On a card (92 % glass) | On a bar (80 % glass) | Bare on the sky |
| --- | --- | --- | --- |
| `text` | 12.0 : 1 | 7.9 : 1 | 1.2 : 1 |
| `muted` | 6.3 : 1 | 4.2 : 1, on every real ground 5.2 : 1 | 1.0 : 1 |
| `faint` | 3.3 : 1 | 2.2 : 1 | 1.0 : 1 |

So `text` holds everywhere, `muted` on every real ground but not on a bar in the worst case, and `faint` fails already today (4.0 : 1 on the dark panel without any glass). With the values of P20 the worst cases are 4.5 : 1 for `faint` on a card and 5.2 : 1 for `muted` on a bar. No text may stand bare on the sky; pull request 45 already puts the page counter below the task list on a plate.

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
        C2 -- "🟢 yes" --> C3["🌦️ Weather from the source of the chosen use, at most every 15 minutes"]
    end
    C3 --> D1["🏁 Gate, review, release by the owner"]
```

## Acceptance Criteria

Built by 1 January 2027 is what needs no other repository and asks no
outside service: the place out of the page, the location service off, the
glass and the grey of P20. Slice 1 needs the files of cosmos and belongs to
the holder of `work/cosmos` (decision 11); slices 2, 3 and 4 wait for it by
the table above, slice 5 for slice 2, slice 6 for the weather repository and
slice 5.

### Slice 1: cosmos behind every page

- [ ] `orchestrator/vendor/cosmos/PIN.json` names the tag `v0.10.0`, its commit, a sha256 for each vendored file its licence and its path in the hub (the code is MIT, `constellations.js` CC BY-SA 2.0, the star names in `names.js` CC BY 4.0). `LICENSE` and `NOTICE.md` of cosmos lie beside it unchanged. The unit test and `vendor/fetch.py --check`, which the image build runs, fail on a changed, a missing and an extra file. The pull request names the command that compares the files with the tag.
- [ ] `/vendor/cosmos/0.10.0/cosmos.js` and `/vendor/cosmos/0.10.0/astro/astro.js` answer 200 as JavaScript; `PIN.json`, a path with `..`, another version and a name that is not listed answer 404, or 401 with sign-in on, never 200.
- [ ] `INDEX_CSP` is unchanged, and no view of the hub reports a violation of it.
- [ ] Every view of the hub shows one `<cosmos-sky>` that draws (`data-cosmos-mode="full"` on the page, `paints` above 0).
- [ ] `drawSky`, `drawMoon`, `skyReading` and the sun, moon and star calculations of `ambience.js` are gone; the radio schedule is unchanged and its cases still pass.
- [ ] A page at rest gets at most two `cosmos:change` in 10 s after loading, also when the cookie of cosmos holds other values than the hub.
- [ ] With a chosen time and in a replay the sky, the colours and the line `#sky-note` show that moment; back to live they show now.
- [ ] The page turns dark below 4° sun height and light above it, within 90 s, on a clock that crosses 4° 7 s after a full minute. Loaded at noon it is light from the first picture with cosmos on.
- [ ] With latitude and longitude 0/0 the element carries no place; with a saved place it carries that place.
- [ ] A settings file with and without `space.sky` loads with every other setting kept, a tab of the release before keeps drawing and saving, and the release before still reads the file.
- [ ] `h` opens and leaves the exploring view, `Esc` leaves it and closes nothing else. Meanwhile alarm banners and notices stay visible and usable, Tab reaches nothing of the hidden page, and its keys do nothing.
- [ ] The command palette opens the panel of cosmos with its credits, at 390 px by touch too.
- [x] The page sends `Permissions-Policy: geolocation=()`, and `navigator.geolocation` is gone before cosmos loads.
      Evidence: `tests/test_hub_page_place.py`, with sign-in on and off;
      `tests/e2e/test_page_place_e2e.py` finds no location service in the
      browser. `noplace.js` is the first script of the page, so it runs
      before anything a later slice adds.
- [x] The source of `/` holds no latitude and no longitude, with sign-in on and off; the place comes from `/api/state`.
      Evidence: `test_the_source_holds_no_place_and_the_state_route_does`
      and `test_a_signed_in_page_holds_no_place_either`; in the browser
      `test_the_sky_follows_the_place_the_page_reads_after_its_start`. Until
      the place is there the page keeps the light the browser prefers (P3).
- [ ] Wikipedia turned on in the panel of cosmos is off again at once, and the browser asks no other host.
- [ ] A page at rest stays within the limits for processor and memory under Numbers, compared with the old sky measured on the same machine before the change.

### Slice 2: the choice of the ground

- [ ] The sky sheet (command palette › "Location and colors …") and the palette itself offer own horizon and none; slices 3 and 5 add harbour and real skyline. A saved choice shows in every browser after a reload.
- [ ] A choice made in the panel of cosmos and the one in the settings never differ after a reload; a cosmos cookie written by a page of another port changes neither the setting nor the picture.
- [ ] `none` shows sky down to the lower edge.
- [ ] `text` and `muted` reach 4.5 : 1 on cards and bars and `faint` on cards, over a white and a black ground and over every ground this slice has, for every sun height from −90° to 90° in steps of 1°, in the dark, the light and a custom theme; no text on a bar uses `faint`. Slices 3 and 5 repeat the check with their ground.
      Open: the values of P20 are set, and
      `test_every_text_of_a_bar_and_a_card_stays_readable_at_every_height_of_the_sun_and_over_black_and_white`
      holds them over the sky of today. The box needs the ground of slice 2.
- [ ] No text stands bare on the sky: every text of every view has a card, a bar or a plate behind it.
- [ ] Own horizon and none stay within the limits for processor and memory under Numbers.

### Slice 3: the harbour as ground

- [ ] The harbour fills the full width at 390, 1366 and 1920 px, without a border, a round corner or a gap, and its sky is transparent: the pixel row above its hills is the row cosmos drew.
- [ ] It holds no text, takes no click and no focus, and has `aria-hidden="true"`.
- [ ] With an unchanged hub, sky stage and window it is painted once and not again in the next 10 minutes; a new agent on the quay brings one new paint within 60 s; ten changes in a minute bring one.
- [ ] It is painted again when the stage of the sky changes, at night with its lamps on.
- [ ] A hidden tab paints nothing and reads nothing.
- [ ] One new still takes at most 1.5 s of processor time, and the ground at rest stays within the limits for processor and memory.

### Slice 4: the button and the large view

- [ ] The tab bar has no Harbour entry; `#harbour`, `#harbour/bay`, `#harbour/galaxy`, `#harbour/island` and `#harbour/queue` open the large view; the button and `#harbour` alone open the quay, also when the island was open last.
- [ ] The button and `Shift+H` hide the cards and show the large quay from every view, whatever the ground is; the same button, `Shift+H` and `Esc` bring back the view with its filter, its scroll position and the focus.
- [ ] `Esc` closes an open card, menu or tour of the harbour first.
- [ ] Top bar, dock, alarm banners and notices stay visible and usable in the large view; the hidden cards take no focus.
- [ ] The harbour reaches all four edges of the window behind the bars, at 390, 1366 and 1920 px.
- [ ] At 390 px the top bar keeps its height with the new button, and the controls of the island stand in the dock; above 640 px they stay in the top bar.
- [ ] While the large view is open, neither the own horizon nor the real skyline is drawn; on closing the chosen ground is back.
- [ ] Everything of 317 that could be clicked, dragged and steered on the page still can: its e2e tests stay green, and only the line of `test_harbour_map_e2e.py` that wants the stage to end within 32 px of `#main` asks for the lower edge of the window instead.
- [ ] Without a graphics card the quay at rest takes at most 5 % of a core, the island at most half a core and 30 frames per second. With reduced motion the island and the quay draw on a change only and take at most 5 % at rest.
- [ ] The galaxy fills the window and keeps its quality steps; without a graphics card it opens the flat map as today. Its row under Numbers is measured before the slice is merged, and at rest it takes at most 5 % of a core.

### Slice 5: the real skyline

- [ ] With the switch off the hub sends no request for elevation tiles; turning it on needs the passkey, and so does a new place while it is on; turning it off, clearing the place and a new middle tile delete `/state/sky/`, during a running load too.
- [ ] A settings file written by the release before, whose `sky` lacks the new key, loads with every setting kept and the new switch off.
- [ ] The hub asks for the whole block in a fixed order, never for a tile a browser names, and at most 3 blocks a day. 1,000 random places in one middle tile give the same block, also in row 346 of zoom 10, where the size could tell the latitude, and the block holds every tile `tilesAround` of `horizon.js` names, for every latitude of the 0.01° grid between 82° south and north at the longitudes nearest to a tile edge.
- [ ] The fake server sees https and exactly the headers named under Security; a wrong certificate is refused.
- [ ] Without the guard header both routes refuse, whatever tile is named and whether the switch is on or off, with the same body. With sign-in on they refuse a cookie without the token of the tab, a token without the cookie, and both after sign-out and after the session has ended.
- [ ] An image, a `fetch` and a `fetch` with `no-cors` from a page of another port get nothing that differs between a tile inside and outside the block; a foreign `Host` is refused.
- [ ] No log line, no line of `slow-requests.jsonl` and no answer of `/api/slow` holds a tile number, a cell, a latitude or a longitude: checked on the real files, not on replaced ones, with good requests, refused ones, ones that take longer than 2 s, `//sky/`, `HEAD`, a malformed line, failed loads and a full disk.
- [ ] A redirect, a wrong picture, a picture that is too large, an answer that is too slow and a block that takes longer than 60 s are refused; the own horizon stays, and the settings show one line about it that names no tile.
- [ ] The skyline stays within the limits for processor and memory.
- [ ] The text beside the switch says before the signature what leaves and to whom: the address of the host and a square of 17 to 33 km, to Amazon and the country of the bucket in use, today the USA; that the home can be linked with another network on a journey; and that the hills on a screenshot can show where the operator lives.
- [ ] The eleven notices for the elevation data are one click away in the sky sheet.

### Slice 6: the weather

- [ ] With `off` neither browser nor hub asks for weather and no `<weather-layer>` is in the page; `private` and `business` need the passkey, also a change between them, and the text beside them says that the source also learns when the hub is in use and that Open-Meteo is free for non-commercial use only.
- [ ] Under `business` no request ever goes to Open-Meteo and under `private` none to Bright Sky: with a good answer, an error, a time-out, a place outside Germany, and right after a change of the choice, when the answer of the other source is thrown away.
- [ ] A settings file written by the release before, whose `sky` lacks the new key, loads with every setting kept and the weather `off`.
- [ ] `orchestrator/vendor/weather/PIN.json` names the commit (the repository has no tag yet), the licence and a sha256 for each file; `LICENSE` and `NOTICE.md` of weather lie beside them, and the check of the provider's terms that its notice leaves open is done before the merge.
- [ ] A new place asks for the passkey while only the weather is on. An answer that is no JSON or larger than 64 kB is refused, and a field the layer does not read never reaches the browser.
- [ ] In one hour with three open tabs, two restarts and a changed place the hub asks for weather at most five times, both sources together, and at most once in any 15 minutes; a failed ask counts.
- [ ] Every ask names one decimal for latitude and longitude.
- [ ] While the switch is on, the sky sheet names the source that answered at every width, with its link and licence ("Weather data by Open-Meteo.com", CC BY 4.0, or "Source: Deutscher Wetterdienst, via Bright Sky"); the status line does too where it has room.
- [ ] With a graphics card the rain moves, behind the pages too; without one, and with reduced motion on any machine, it stands still. A renderer name that is missing, hidden or of a software renderer counts as no graphics card.
- [ ] A cookie of the weather layer written by a page of another port changes neither the switch nor whether the rain moves. Still rain stays within the limits for processor and memory.
- [ ] The harbour takes its weather from the same answer and asks for none itself.

### Tests

- **Unit**
  - [ ] The sums of the vendored files, and the names the vendor route takes.
  - [ ] The rounding of the cell at 12.25, 47.65, −0.04, 90 and 180, and the block of tiles at 0°, 30°, 47.7°, 52° and 70° latitude, at 50.28° north 11.25° east and across 180° longitude.
  - [ ] The contrast of every text colour over the whole range of the sun and the darkest and lightest pixel of each ground.
  - [ ] The scheduler of the still: once per change, at most once a minute, never while hidden.
  - [ ] Settings files with and without `space.sky`.
- **Integration**
  - [ ] The two sky routes against a fake S3, a fake Open-Meteo and a fake Bright Sky: the guard with and without sign-in, the headers sent, the limits, the restart, the deleted cache, both logs.
  - [ ] The policy header is unchanged, the new header is sent, and `/` with the cookie alone holds no place.
- **E2E**
  - [ ] Every view with every ground, day and night, at 390, 1366 and 1920 px, with a screenshot per state for the owner.
  - [ ] The button from three different views and back, by mouse, key and touch.
  - [ ] A browser that refuses every address but the hub's: everything still draws.
  - [ ] The table under Numbers again, on the machine of the gate, in the log of the hardening run of each slice; a value over its limit stops the slice. No test in CI measures processor time.

## Links

- [001](001-agent-orchestrator.md): the sky as it was; [306](306-hub-design-standard.md): the design standard for the button; [408](408-galaxy-performance-tiers.md): quality steps for the galaxy by graphics card; its check for a software renderer is in `harbour/galaxy/tiers.js` already, and slices 4 and 6 use it.
- cosmos requirements 005, 006 and 007, horizon and weather in their own repositories. Nothing about the hub goes into them.
- The click-through preview and its 108 pictures belong to the package of pull request 58 (`preview/`), not to this repository. It shows the weather as one switch, because it is older than decision 9 as it stands now.
