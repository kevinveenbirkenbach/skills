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

## Slices

1. Cosmos behind every page, the old sky code gone.
2. The choice of the ground.
3. The harbour as ground.
4. The button and the large view, the harbour tab gone.
5. The real skyline with the hub's own tile cache.
6. The weather.

First version: the proposals, the flow chart, the acceptance boxes, the numbers and the security part follow in the next commits.
