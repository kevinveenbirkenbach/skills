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

1. **Vendored, not loaded**: the 29 files of `<cosmos-sky>` v0.10.0 (commit `a14ce66eae3886a6498a54e63ae606c014f9381f`, 312 kB) lie in `orchestrator/vendor/cosmos/` with `LICENSE`, `NOTICE.md` and a `PIN.json` that holds a sha256 per file, as `vendor/rank/PIN.json` does. Reason: the hub works offline and the browser asks nobody. Rejected: loading cosmos from its own domain (a second host learns every visit, and the content policy would have to open); one bundled file (the sum per file of the release is lost).
2. **The hub's settings are the one truth.** Cosmos remembers its own choices in a cookie that wins over the attributes. On load the hub writes its setting through `cosmos.settings`, and it follows `cosmos:change` when the operator uses the panel of cosmos. Reason: two memories drift apart. Rejected: leaving the choice to the cookie (another browser shows another ground); hiding the panel of cosmos (it carries the credits).
3. **Light and dark follow the same sun.** The hub changes its colours at 4° sun height, cosmos fires `cosmos:change` only between its stages, and 4° lies inside one of them. The hub reads `--cosmos-sun-altitude` in the 30 s tick it already has and hands it to `Ambience.modeAt`. Reason: tried without it, a light page stood on a dark sky and the page counter could not be read. Rejected: a second sun calculation in the hub.
4. **A saved place or the time zone**: latitude and longitude 0/0 mean "not set". Then the hub sets no place on `<cosmos-sky>`, which takes the town of the browser's time zone. The skyline and the weather stay off until a place is saved.
5. **Key `h`** opens the exploring view of cosmos instead of the old "look at the sky". The hub's own view angle setting `space.sky` goes with the code that used it.

### The ground

6. **Two things, two controls**: `sky.ground` is the look (`horizon`, `skyline`, `harbour`, `none`), `sky.skyline` is the permission to load tiles. Choosing the skyline while the permission is off asks for both in one signature. Reason: the operator can change the look and come back without a new request to anybody. Rejected: the choice as the only control (the decision asks for a switch).
7. **An element of the hub, later a slot**: the harbour ground is one element of the hub's page, fixed to the window, behind the cards and in front of the weather; cosmos hides its own horizon meanwhile. When cosmos ships its slots the element moves into `slot="ground"` unchanged. Reason: the slots are planned, not built, and nothing here has to wait. Rejected: waiting for the next cosmos release; a change in cosmos for the hub.
8. **The island first**: "harbour diorama" is the title of [346](346-harbour-island-diorama.md), so the island of `#harbour/island` becomes the ground. The quay of `#harbour/bay` works as a ground too and is shown in the preview (open question 1).
9. **One still, then nothing**: the harbour is drawn once, copied to a flat picture, and the 3D context is given back. It is drawn again when the picture would differ (another agent, another pose, another ship), when the stage of the sky changes and when the window changes its size, at most once a minute, never in a hidden tab. Reason: a kept 3D context cost no processor time but held memory on every page. Rejected: a slow animation (it never rests); a prepared picture file (it would not know today's agents).
10. **Not a word in the background**: no names, tags, bubbles or numbers in the ground, faces only. It is hidden from assistive technology. Reason: text behind text is noise, and a screen share shows less.

### The large view

11. **A button beside the other actions** (`bi-water`, "Show the harbour") in the top bar, key `Shift+H`. It opens the harbour whatever ground is chosen. The same button, `Esc` or the key brings the page back exactly as it was. Rejected: a button only while the harbour is the ground (the harbour would be out of reach on the other three).
12. **The old addresses stay**: `#harbour`, `#harbour/bay`, `#harbour/island` and `#harbour/queue` open the large view. Only the entry in the tab bar goes. Reason: bookmarks, Tasks › Queue and [395](395-galaxy-strategy-view.md) (`#harbour/galaxy`, key V) use them. Rejected: a new address, or a view without one (no way back with the browser's button).
13. **The large view stands in the page**, not in cosmos: a slot takes no clicks. Its canvas fills the window behind the top bar and the dock, transparent above the line, so the same sky stands above it.

### Skyline and weather

14. **The hub loads one fixed block of tiles**, the tile of the place and its neighbours up to 25 km away (9 tiles below 50° latitude, 25 above), whole, in the order of the rows, once. Tiles never change, so they are kept under `/state/sky/` until the place changes or the switch goes off. Reason: Amazon then learns the middle tile, a square of about 25 km, and nothing finer from the pattern. Rejected: passing on what the browser asks for (the pattern narrows the place); the proxy of the horizon role (it refuses a page on localhost).
15. **A secret in the path guards both routes.** `horizon.js` and `weather.mjs` ask without cookies, so the session cannot guard them. The hub makes a random word at every start and puts it into `tiles="/sky/<word>"` and `source="/sky/<word>"`; only a page behind the session gets it. Rejected: open routes (any page in the browser could probe the place); a query (both libraries build the address themselves).
16. **The hub names the cell.** It rounds the place to 0.1° once and hands this cell to `<weather-layer>`. Reason: Python and JavaScript round 47.65 differently, and a second rounding would ask for a neighbour that is refused.
17. **Weather moves only where it is cheap**: `full` with a graphics card, `still` without one and with reduced motion. Reason: see Numbers. Rejected: full rain everywhere.

## What becomes of the older requirements

- [002](002-cosmos.md): its section Orchestrator is done by slice 1; the rest of its boxes was done in the cosmos repository or belongs to core, and stays there.
- [317](317-shipyard-busy-picture.md): its picture, its steering and its tours stay; decision 21 (own tab) is replaced by slice 4.
- [346](346-harbour-island-diorama.md): decision 7 (cosmos v0.6.4, the Harbour only) is replaced by slice 1, decision 8 (weather for the hub's place) by slice 6, decision 9 (the frameworks know nothing of the hub) stays and holds here; the figures, sounds and ships are still open.
- [394](394-harbour-galaxy-world-model.md), [395](395-galaxy-strategy-view.md), [396](396-citadel.md), [397](397-planet-surfaces.md): still open and not touched. Their scenes open in the large view under `#harbour/galaxy`; whether the galaxy may also be a ground is a question for later.

## Slices

Each slice is one pull request and useful alone.

| # | What the operator gets | Files | Waits for |
| --- | --- | --- | --- |
| 1 | Cosmos behind every page, the old sky code gone | `vendor/cosmos/**`; `kvb_orchestrator/handler.py` (`VENDOR`, `VENDOR_ROUTE` with folders); `kvb_orchestrator/settings.py` (`space.sky` goes); `templates/index.html.j2`, `style-base.css`, `page-sky.js`, `ambience.js`, `page-state.js`, `page-boot.js`, `page-timers.js`, `page-settings.js`, `page-palette.js`, `page-load.js`, `page-space-steer.js`, `page-keyboard.js`, `space-view.js`, `shortcuts.js`, `page-constants.js` | pull requests 45 and 57, which change the same templates |
| 2 | The choice of the ground: own horizon or none, readable text on both | `kvb_orchestrator/settings.py` (`sky.ground`); `templates/page-settings.js`, `page-palette.js`, `page-sky.js`, `ambience.js` (`faint`), `style-base.css` | slice 1 |
| 3 | The harbour as ground | `templates/harbour/island/diorama.js`, `stage.js`; new `templates/harbour/ground.js`; `page-harbour.js`, `page-sky.js`, `index.html.j2`, `style-harbour-island.css` | slice 2 |
| 4 | The button and the large view, the tab gone | `templates/nav.js`, `page-harbour.js`, `page-screens.js`, `page-keyboard.js`, `shortcuts.js`, `keymap.js`, `index.html.j2`, `style-frame.css`, the harbour styles | slice 1; the picture is the same as in slice 3, the order of 3 and 4 is free |
| 5 | The real skyline | new `kvb_orchestrator/sky.py`; `handler.py`, `exchange.py` (the log), `settings.py` (`sky.skyline`), `view.py` (the word for the page); `page-settings.js`, `page-sky.js` | slice 2 |
| 6 | The weather | `vendor/weather/**`; `kvb_orchestrator/sky.py`, `handler.py`, `settings.py` (`sky.weather`); `templates/index.html.j2`, `page-settings.js`, `page-sky.js`, `harbour/view/weather.js` | slice 5 for the guarded route; the answer to open question 2 |

The map of the horizon repository is no slice here: it waits for the next cosmos release, which shows the line OpenStreetMap asks for.
