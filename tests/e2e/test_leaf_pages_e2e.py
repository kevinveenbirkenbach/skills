"""Requirement 293: every leaf of every tab fits 1920×1080 and 1366×768 without a scrolling page or an overflowing box
other than a code or diff box, only the open Controls leaf is built, a long list pages with ◀ n/m ▶, and shrinking the
window raises its page count without a scrollbar."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from test_design_standard_e2e import leaf_routes

OUT = Path(
    os.environ.get(
        "E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-293-leaf-pages-shots")
    )
)
WIDTHS = ((1920, 1080), (1366, 768))
PAGED_WIDTH = WIDTHS[1][0]
TALL_HEIGHT, SHORT_HEIGHT = WIDTHS[0][1], WIDTHS[1][1]
LONG_LIST = 200
IDLE_MS = 8000
QUIET_FRAMES = 10
RESIZE_MS = 4000
EXEMPT = "pre, code, .code-box, [class*='diff'], div.match-body.data-scroll, div.org-scroll.data-scroll"
LIST_FIXTURE = "tall-list"
INNER_FIXTURE = "inner-scroll"
CODE_FIXTURE = "code-box"
CARD_FIXTURE = "card-scroll"
TRACK = """() => {
  const send = window.fetch.bind(window);
  let open = 0;
  window.e2eOpen = () => open;
  window.fetch = (...asked) => {
    open += 1;
    return send(...asked).finally(() => {
      open -= 1;
    });
  };
}"""
IDLE = """
  const frame = () => new Promise((done) => requestAnimationFrame(done));
  const idle = async () => {
    await screenShown(8000);
    const end = performance.now() + @IDLE_MS@;
    let quiet = 0;
    while (quiet < @QUIET@ && performance.now() < end) {
      await frame();
      quiet = window.e2eOpen() ? 0 : quiet + 1;
    }
    return quiet >= @QUIET@;
  };
"""
CHECK = """
  const overflows = (node) => {
    const look = getComputedStyle(node);
    return (/auto|scroll/.test(look.overflowY) && node.scrollHeight > node.clientHeight + 1) || (/auto|scroll/.test(look.overflowX) && node.scrollWidth > node.clientWidth + 1);
  };
  const keyOf = (node) => node.dataset.fixture || node.tagName.toLowerCase() + [...node.classList].slice(0, 2).map((one) => `.${one}`).join("");
  const fits = () => {
    const [page, pane] = [document.documentElement, document.getElementById("main")];
    return {page: page.scrollHeight > page.clientHeight, frame: pane.scrollHeight > pane.clientHeight,
      inner: all("#main *").filter((node) => node.getClientRects().length && !node.closest("@EXEMPT@") && overflows(node)).map(keyOf)};
  };
  const settle = async () => {
    await idle();
    await until(() => !all("#main .empty h2").some((title) => text(title).endsWith("…")), 8000);
  };
  const pagerAt = () => text(document.querySelector("#main .leaf-pager .leaf-pager-at"));
  const pagesOf = () => Number((pagerAt() || "1/1").split("/")[1]);
"""
WALK = """(async () => {@HELPERS@@CHECK@
  const visits = [];
  for (const route of @ROUTES@) {
    if (location.hash !== route) {
      location.hash = route;
    }
    await settle();
    const at = Nav.route(location.hash, 0);
    visits.push({route, hash: location.hash, shown: await screenShown(8000), view: at.screen === "rules" ? at.view : null, mounted: all("#main .controls-leaf").map((node) => node.dataset.leaf), ...fits()});
  }
  return visits;
})()"""
PAGED = """(async () => {@HELPERS@@CHECK@
  await settle();
  let [leaf, most] = [null, 1];
  for (const one of Nav.leaves("rules")) {
    await controlsTab(one);
    await settle();
    if (pagesOf() > most) {
      [leaf, most] = [one, pagesOf()];
    }
  }
  if (!leaf) {
    return {error: "no Controls leaf pages its list"};
  }
  await controlsTab(leaf);
  await settle();
  const turns = () => all("#main .leaf-pager button");
  const read = () => ({at: pagerAt(), back: turns()[0].disabled, next: turns()[1].disabled});
  const first = read();
  turns()[1].click();
  await until(() => pagerAt() !== first.at, 4000);
  const second = read();
  turns()[0].click();
  await until(() => pagerAt() === first.at, 4000);
  window.e2ePages = pagesOf();
  return {leaf, first, second, again: read(), ...fits()};
})()"""
GROWN = """(async () => {@HELPERS@@CHECK@
  const start = window.e2ePages;
  await until(() => pagesOf() < start, @RESIZE@);
  window.e2ePages = pagesOf();
  return {start, pages: pagesOf(), ...fits()};
})()"""
SHRUNK = """(async () => {@HELPERS@@CHECK@
  const start = window.e2ePages;
  const raised = await until(() => pagesOf() > start, @RESIZE@);
  return {start, pages: pagesOf(), raised: Boolean(raised), ...fits()};
})()"""
CONTROL = """(async () => {@HELPERS@@CHECK@
  await settle();
  const holder = document.querySelector("#main .controls-leaf") || document.getElementById("main");
  const plant = async (node) => {
    holder.append(node);
    await frame();
    const found = fits();
    node.remove();
    return found;
  };
  const lines = (tag, count) => Array.from({length: count}, (_, at) => Object.assign(document.createElement(tag), {textContent: `line ${at}`}));
  const list = document.createElement("ul");
  list.dataset.fixture = "@LIST@";
  list.append(...lines("li", Math.ceil(innerHeight / 8)));
  const boxed = (tag, fixture) => {
    const box = document.createElement(tag);
    box.dataset.fixture = fixture;
    box.style.setProperty("overflow", "auto");
    box.style.setProperty("height", "2em");
    box.append(...lines("div", 12));
    return box;
  };
  return {clean: fits(), tall: await plant(list), inner: await plant(boxed("div", "@INNER@")), code: await plant(boxed("pre", "@CODE@"))};
})()"""
BESIDE = """(async () => {@HELPERS@@CHECK@
  await settle();
  const card = await until(() => document.querySelector("@HOLDER@"), 8000);
  if (!card || !card.querySelector("@REGION@")) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const box = document.createElement("div");
  box.dataset.fixture = "@CARD@";
  box.style.setProperty("overflow", "auto");
  box.style.setProperty("height", "2em");
  box.append(...Array.from({length: 12}, (_, at) => Object.assign(document.createElement("div"), {textContent: `line ${at}`})));
  card.append(box);
  await frame();
  const found = fits();
  box.remove();
  return found;
})()"""


def probe(template: str, **marks: str) -> str:
    """Args:
    template: one of the probes above.
    marks: further @NAME@ marks to fill, such as ROUTES.
    """
    source = template.replace("@HELPERS@", base.HELPERS).replace(
        "@CHECK@", IDLE + CHECK
    )
    fills = {
        "EXEMPT": EXEMPT,
        "IDLE_MS": str(IDLE_MS),
        "QUIET": str(QUIET_FRAMES),
        "RESIZE": str(RESIZE_MS),
        "LIST": LIST_FIXTURE,
        "INNER": INNER_FIXTURE,
        "CODE": CODE_FIXTURE,
        "CARD": CARD_FIXTURE,
        **marks,
    }
    for mark, value in fills.items():
        source = source.replace(f"@{mark}@", value)
    return source


@unittest.skipUnless(
    shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium"
)
class TestLeafPages(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def errors(self, data: dict) -> None:
        self.assertEqual(
            [error for error in data["errors"] if "/favicon.ico" not in error], []
        )

    def test_chromium_visits_every_leaf_of_every_tab_at_1920_and_1366_without_a_scrolling_page_or_an_overflowing_box_and_builds_only_the_open_controls_leaf(
        self,
    ):
        routes = leaf_routes()
        self.assertGreater(len(routes), 10, routes)
        steps = [
            {
                "width": width,
                "height": height,
                "url": f"{self.base}?{width}-leaves{routes[0]}",
                "wait": 1500,
                "probe": probe(WALK, ROUTES=json.dumps(routes)),
                "shot": str(OUT / f"chromium-{width}-leaves.png"),
            }
            for width, height in WIDTHS
        ]
        data = self.drive(steps, None, init=TRACK)
        (OUT / "chromium-leaf-pages.json").write_text(
            json.dumps(data, indent=1), encoding="utf-8"
        )
        self.errors(data)
        for (width, _), visits in zip(WIDTHS, data["results"], strict=True):
            self.assertIsInstance(visits, list, visits)
            self.assertEqual([visit["route"] for visit in visits], routes)
            for visit in visits:
                with self.subTest(width=width, route=visit["route"]):
                    view = visit["view"]
                    self.assertEqual(
                        (
                            visit["shown"],
                            visit["page"],
                            visit["frame"],
                            visit["inner"],
                            visit["mounted"],
                        ),
                        (True, False, False, [], [view] if view else []),
                        visit,
                    )
                    if view:
                        self.assertEqual(visit["hash"], visit["route"], visit)

    def test_chromium_pages_a_long_controls_list_and_shrinking_the_window_raises_its_page_count_without_a_scrollbar(
        self,
    ):
        self.httpd.hub.groups.batch(
            lambda listed: None,
            {},
            [{"name": f"group-{at:03d}", "members": ["s1"]} for at in range(LONG_LIST)],
        )
        steps = [
            {
                "width": PAGED_WIDTH,
                "height": SHORT_HEIGHT,
                "url": f"{self.base}?paged#rules",
                "wait": 1500,
                "probe": probe(PAGED),
                "shot": str(OUT / "chromium-paged-short.png"),
            },
            {
                "width": PAGED_WIDTH,
                "height": TALL_HEIGHT,
                "url": None,
                "wait": 0,
                "probe": probe(GROWN),
                "shot": str(OUT / "chromium-paged-tall.png"),
            },
            {
                "width": PAGED_WIDTH,
                "height": SHORT_HEIGHT,
                "url": None,
                "wait": 0,
                "probe": probe(SHRUNK),
                "shot": str(OUT / "chromium-paged-shrunk.png"),
            },
        ]
        data = self.drive(steps, None, init=TRACK)
        (OUT / "chromium-leaf-paged.json").write_text(
            json.dumps(data, indent=1), encoding="utf-8"
        )
        self.errors(data)
        paged, grown, shrunk = data["results"]
        self.assertNotIn("error", paged, paged)
        pages = int(paged["first"]["at"].split("/")[1])
        self.assertGreater(pages, 2, paged)
        self.assertEqual(
            paged["first"], {"at": f"1/{pages}", "back": True, "next": False}, paged
        )
        self.assertEqual(
            paged["second"], {"at": f"2/{pages}", "back": False, "next": False}, paged
        )
        self.assertEqual(paged["again"], paged["first"], paged)
        self.assertLess(grown["pages"], grown["start"], grown)
        self.assertTrue(shrunk["raised"], shrunk)
        for found in (paged, grown, shrunk):
            self.assertEqual(
                (found["page"], found["frame"], found["inner"]),
                (False, False, []),
                found,
            )

    def test_negative_control_a_list_taller_than_the_leaf_without_a_pager_and_an_overflowing_box_fail_the_checks_and_a_code_box_does_not(
        self,
    ):
        steps = [
            {
                "width": PAGED_WIDTH,
                "height": SHORT_HEIGHT,
                "url": f"{self.base}?control#rules",
                "wait": 1500,
                "probe": probe(CONTROL),
                "shot": None,
            }
        ]
        data = self.drive(steps, None, init=TRACK)
        self.errors(data)
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertTrue(found["tall"]["page"] or found["tall"]["frame"], found)
        self.assertIn(INNER_FIXTURE, found["inner"]["inner"], found)
        self.assertNotIn(CODE_FIXTURE, found["code"]["inner"], found)
        self.assertEqual(found["code"]["inner"], found["clean"]["inner"], found)

    def beside(self, route: str, holder: str, region: str) -> None:
        """Args:
        route: the leaf to open.
        holder: the card that holds the exempt scroll region.
        region: the exempt region, one of EXEMPT's selectors.
        """
        steps = [
            {
                "width": PAGED_WIDTH,
                "height": SHORT_HEIGHT,
                "url": f"{self.base}?beside{route}",
                "wait": 1500,
                "probe": probe(BESIDE, HOLDER=holder, REGION=region),
                "shot": None,
            }
        ]
        data = self.drive(steps, None, init=TRACK)
        self.errors(data)
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertIn(CARD_FIXTURE, found["inner"], found)

    def test_negative_control_an_overflowing_box_in_the_match_card_beside_its_scrolling_body_fails_the_check(
        self,
    ):
        self.beside(
            "#tasks/match", "#main .match-card.front", "div.match-body.data-scroll"
        )

    def test_negative_control_an_overflowing_box_in_the_organigram_card_beside_its_scrolling_chart_fails_the_check(
        self,
    ):
        self.beside(
            "#agents/hierarchy", "#main .org-chart", "div.org-scroll.data-scroll"
        )


if __name__ == "__main__":
    unittest.main()
