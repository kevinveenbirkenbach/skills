from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import tempfile

import hub_e2e_kit as base
import queue_kit
import test_home_dashboard_e2e as dash
import test_match_release_card_e2e as deck
import test_resources_usage_e2e as usage
import test_workbench_w4_e2e as w4
from _package_case import lay_shelf, shelf_row
from kvb_orchestrator import accounts
from radio_layout_kit import STREAMS
from test_queue_cards_e2e import rows

OUT = Path(
    os.environ.get(
        "E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-250-widgets-shots")
    )
)
WIDTH, HEIGHT = 1366, 900
FILTER = "agent:Skills"
QUEUE = "panel:stream/queue"
MATCH = "panel:tasks/match"
LONGEST_WAITING_FIRST = "panel:tasks/operator"
ITEM_ATTRIBUTE = re.compile(r"\[[\w-]+")
KIT = r"""
  const REGISTERED = new Map(Panels.registered().filter((entry) => entry.kind === Panels.PANEL).map((entry) => [`${entry.kind}:${entry.id}`, entry.items]));
  const itemsIn = (root, selector) => {
    const attrs = [...selector.matchAll(/\[([\w-]+)/g)].map((found) => found[1]);
    return root && attrs.length ? all(selector, root).map((node) => attrs.filter((attr) => node.hasAttribute(attr)).map((attr) => node.getAttribute(attr)).join("|")) : [];
  };
  const cellsIn = (root, selector) => {
    const cells = root ? all(".kanban-cell", root) : [];
    const keyOf = (cell) => `${cell.dataset.lane}|${cell.dataset.column}`;
    return {cells: Object.fromEntries(cells.flatMap((cell) => itemsIn(cell, selector).map((id) => [id, keyOf(cell)]))), cut: cells.filter((cell) => cell.querySelector(".kanban-pager .leaf-pager")).map(keyOf)};
  };
  const queueOf = () => all(REGISTERED.get("@QUEUE@"), tile("@QUEUE@")).map((node) => node.dataset.job);
  const matchOf = () => all(".match-card.front, .match-deck-token[data-card]", tile("@MATCH@")).map((node) => node.dataset.card);
"""
DOCK = """(async () => {@HELPERS@@HOME@@KIT@
  await screenShown(8000);
  const pins = [...REGISTERED.keys()].map((key) => ({kind: Panels.PANEL, id: key.slice(key.indexOf(":") + 1), w: 6, h: 4}));
  if (!(await ViewStore.update("home.pins", () => pins))) {
    return {error: `pins refused: ${ViewStore.error()}`};
  }
  await go("home");
  if (!(await until(() => tile("@MATCH@") && tile("@MATCH@").querySelector(".match-card") && queueOf().length, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const peeks = tile("@MATCH@").querySelector(".match-peeks-toggle");
  if (peeks && peeks.getAttribute("aria-pressed") !== "true") {
    peeks.click();
    await sleep(600);
  }
  const queue = tile("@QUEUE@");
  const parts = {feedback: all(".agent-feedback", queue).length, groups: all(".queue-group", queue).length, learned: all(".queue-fold", queue).length, apply: all("[data-queue-apply]", queue).length, row: all(".queue-cards", queue).length};
  const control = {own: itemsIn(queue.querySelector(".home-body"), REGISTERED.get("@QUEUE@")), other: itemsIn(queue.querySelector(".home-body"), REGISTERED.get("@MATCH@"))};
  const before = {queue: queueOf(), match: matchOf()};
  const saving = ViewStore.set("filter.query", "@FILTER@");
  const sameFrame = {queue: queueOf(), match: matchOf()};
  await saving;
  const jobs = (await (await fetch("/api/state", {cache: "no-store"})).json()).queue_jobs || [];
  const skills = {jobs: jobs.filter((job) => job.agent === "Skills").map((job) => job.id), cards: window.e2eMatch.filter((card) => card.agent === "Skills" || ["ask", "decision"].includes(card.kind)).map((card) => card.id)};
  await until(() => matchOf().length && matchOf().every((id) => skills.cards.includes(id)), 4000);
  const after = {match: matchOf()};
  const filled = (node) => typeof REGISTERED.get(node.dataset.pin) !== "string" || itemsIn(node.querySelector(".home-body"), REGISTERED.get(node.dataset.pin)).length > 0;
  await until(() => all("#main .home-tile").every(filled), 8000);
  await sleep(600);
  const widgets = all("#main .home-tile").map((node) => {
    const open = node.querySelector(".home-open");
    const declared = REGISTERED.get(node.dataset.pin);
    const items = typeof declared === "string" ? declared : "";
    return {key: node.dataset.pin, href: open && !open.hidden ? open.getAttribute("href") : null, items, ids: itemsIn(node.querySelector(".home-body"), items), ...cellsIn(node.querySelector(".home-body"), items)};
  });
  const registered = [...REGISTERED].map(([key, items]) => ({key, scene: items === Panels.SCENE}));
  return {parts, control, before, sameFrame, after, skills, registered, widgets, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
PAGES = """(async () => {@HELPERS@@HOME@@KIT@
  const pages = [];
  for (const [key, href, items] of @LINKS@) {
    await go(href.replace(/^#/, ""));
    const id = key.slice(key.indexOf(":") + 1);
    const sub = document.getElementById("queue-sub-now");
    if (id === "stream/queue" && sub && sub.getAttribute("aria-selected") !== "true") {
      sub.click();
    }
    const row = document.querySelector('#main .queue-modes [data-mode="row"]');
    if (id === "stream/queue" && row && row.getAttribute("aria-pressed") !== "true") {
      row.click();
    }
    await until(() => itemsIn(Panels.reveal(document, id), items).length, 8000);
    await sleep(1200);
    const root = Panels.reveal(document, id);
    pages.push({key, found: Boolean(root), ids: itemsIn(root, items), ...cellsIn(root, items), query: ViewStore.get("filter.query")});
  }
  await go("home");
  const {inbox} = await (await fetch("/api/state", {cache: "no-store"})).json();
  const since = new Map(inbox.map((item) => [`${item.kind}:${item.id}`, item.ts]));
  pages.find((page) => page.key === "@LONGEST@").ids.sort((one, other) => since.get(one) - since.get(other));
  return {pages};
})()"""


def probe(template: str, **names: str) -> str:
    """Args:
        template: a probe with @HELPERS@, @HOME@ and @KIT@ marks and the names below.
        names: further marks, each @NAME@ replaced by its value.

    Returns:
        The probe ready to run in the page.
    """
    filled = (
        template.replace("@HELPERS@", base.HELPERS)
        .replace("@HOME@", dash.HOME)
        .replace("@KIT@", KIT)
    )
    for mark, value in {
        "filter": FILTER,
        "queue": QUEUE,
        "match": MATCH,
        "longest": LONGEST_WAITING_FIRST,
        **names,
    }.items():
        filled = filled.replace(f"@{mark.upper()}@", value)
    return filled


def problems(scene: bool, widget: dict | None, page: dict | None) -> list[str]:
    """Args:
        scene: whether the panel is registered with Panels.SCENE, drawn in WebGL without DOM items.
        widget: its tile as DOCK reports it, None when the dock drew none.
        page: its page as PAGES reports it, None when PAGES did not visit one.

    Returns:
        Why the widget is not its page cut at the end, its ids the page's first ids in the same order (those of
        LONGEST_WAITING_FIRST come sorted by requirement 333), as a tile
        that cuts its list to its size shows them; [] for a SCENE panel, which the audit skips.
    """
    if scene:
        return []
    if widget is None:
        return ["no tile on the dock"]
    if not ITEM_ATTRIBUTE.search(widget["items"]):
        return ["neither an item selector with an item attribute nor the scene mark"]
    if not widget["href"]:
        return ["no link to its page"]
    if page is None or not page["found"]:
        return ["its page draws no data-panel for it"]
    if not widget["ids"]:
        return [f"the widget shows no item, its page {len(page['ids'])}"]
    if page["query"] != FILTER:
        return [f"the page runs under the filter {page['query']!r}"]
    if widget.get("cells") and page.get("cells"):
        return shown_problems(widget, page)
    head = page["ids"][: len(widget["ids"])]
    return (
        []
        if widget["ids"] == head
        else [f"widget {widget['ids']} != the page's first {head}"]
    )


def shown_problems(widget: dict, page: dict) -> list[str]:
    """Args:
        widget: a tile whose cards sit in paged cells, with cells (card id -> "lane|column") and cut (the cells
            showing a pager) beside its ids.
        page: its page, reported the same way.

    Returns:
        Why the two views disagree under pick e96e9c228d6ab967: the cards both show stand in another order, they
        share no card, or a card one view shows is missing from the other while its cell there offers no pager.
    """
    shared = [one for one in widget["ids"] if one in page["ids"]]
    if not shared:
        return [
            f"widget {widget['ids']} and its page {page['ids']} show no card in common"
        ]
    found = (
        []
        if shared == [one for one in page["ids"] if one in shared]
        else [
            f"the shown cards {shared} stand in another order on the page {page['ids']}"
        ]
    )
    for name, view, other in (("page", page, widget), ("widget", widget, page)):
        found += [
            f"{one} is missing from the {name} and its cell {other['cells'].get(one)} there shows no pager"
            for one in other["ids"]
            if one not in view["ids"] and other["cells"].get(one) not in view["cut"]
        ]
    return found


AUDITED_TILE = {
    "key": "panel:x",
    "href": "#x",
    "items": "li[data-id]",
    "ids": ["a", "b"],
}
AUDITED_PAGE = {
    "key": "panel:x",
    "found": True,
    "ids": ["a", "b", "c"],
    "query": FILTER,
}
BOARD_TILE = {
    **AUDITED_TILE,
    "ids": ["q", "d", "w"],
    "cells": {"q": "a|ready", "d": "a|ready", "w": "b|ready"},
    "cut": [],
}
BOARD_PAGE = {
    **AUDITED_PAGE,
    "ids": ["q", "w"],
    "cells": {"q": "a|ready", "w": "b|ready"},
    "cut": ["a|ready"],
}


class TestAudit(unittest.TestCase):
    def test_a_scene_panel_is_skipped_and_a_widget_showing_its_pages_first_items_passes(
        self,
    ):
        self.assertEqual(
            (problems(True, None, None), problems(False, AUDITED_TILE, AUDITED_PAGE)),
            ([], []),
        )

    def test_negative_control_the_same_ids_in_another_order_or_an_id_the_page_lacks_fail(
        self,
    ):
        self.assertTrue(
            problems(False, {**AUDITED_TILE, "ids": ["b", "a"]}, AUDITED_PAGE)
        )
        self.assertTrue(
            problems(False, {**AUDITED_TILE, "ids": ["a", "z"]}, AUDITED_PAGE)
        )
        self.assertTrue(problems(False, AUDITED_TILE, {**AUDITED_PAGE, "ids": ["a"]}))

    def test_negative_control_without_the_scene_mark_a_panel_without_item_selector_fails(
        self,
    ):
        self.assertTrue(problems(False, {**AUDITED_TILE, "items": "", "ids": []}, None))
        self.assertTrue(problems(False, None, None))

    def test_negative_control_an_empty_pair_or_a_differing_page_fails(self):
        self.assertTrue(
            problems(False, {**AUDITED_TILE, "ids": []}, {**AUDITED_PAGE, "ids": []})
        )
        self.assertTrue(problems(False, AUDITED_TILE, {**AUDITED_PAGE, "ids": ["b"]}))
        self.assertTrue(problems(False, AUDITED_TILE, {**AUDITED_PAGE, "found": False}))

    def test_a_board_page_whose_cut_cell_offers_its_pager_passes_with_the_cards_both_show_in_one_order(
        self,
    ):
        self.assertEqual(problems(False, BOARD_TILE, BOARD_PAGE), [])

    def test_negative_control_a_board_cell_cut_without_a_pager_or_shared_cards_in_another_order_fail(
        self,
    ):
        self.assertTrue(problems(False, BOARD_TILE, {**BOARD_PAGE, "cut": []}))
        self.assertTrue(
            problems(False, {**BOARD_TILE, "ids": ["w", "q", "d"]}, BOARD_PAGE)
        )
        self.assertTrue(
            problems(
                False,
                BOARD_TILE,
                {**BOARD_PAGE, "ids": ["x"], "cells": {"x": "b|done"}},
            )
        )


@unittest.skipUnless(
    shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium"
)
class TestWidgetsMatchPages(deck.ReleaseDeck):
    sample = w4.TestWorkbenchResources.sample

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        script = queue_kit.install(self, time.time())
        (script.parent / "rows.json").write_text(
            json.dumps(rows(("q-2", "q-4", "q-3"))), encoding="utf-8"
        )
        lay_shelf(self.kept, {topic: shelf_row(topic) for topic in ("walle-tv", "walle-pi")}, [])
        self.skills_data()

    def skills_data(self) -> None:
        now = time.time()
        feature = f"{self.write_tree()}/worktrees/github.com/me/demo/feature"
        register = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))
        register["work/widgets"] = {
            "title": "Widgets equal their pages",
            "status": "running",
            "worker": "Skills",
            "workdir": feature,
            "roles": {"Skills": "RA", "Stage": "C"},
        }
        self.write_council(
            {
                "rasci.json": register,
                "news.jsonl": self.jsonl(
                    [
                        {
                            "ts": now - 600,
                            "from": "Skills",
                            "to": [],
                            "text": "widgets seeded",
                            "class": "post",
                            "v": 2,
                        },
                        {
                            "ts": now - 500,
                            "from": "Stage",
                            "to": ["Skills"],
                            "text": "gate green",
                            "class": "call",
                            "v": 2,
                        },
                        {
                            "ts": now - 400,
                            "from": "Skills",
                            "to": [],
                            "text": "pages compared",
                            "class": "newsletter",
                            "v": 2,
                        },
                    ]
                ),
            }
        )
        hub = self.httpd.hub
        hub.settings.put({**hub.settings.get(), "streams": STREAMS}, hub.settings.get())
        served = self.base
        usage.seed(self)
        self.base = served
        email = "skills@example.org"
        hub.accounts.ledger.add(
            accounts.valid_account(
                {
                    "provider": "Anthropic",
                    "reset": {"day": 3, "time": "12:00"},
                    "autorenew": True,
                    "limit": 1000,
                    "note": "seat",
                    "email": email,
                    "resubscribe": "",
                }
            )
        )
        (self.council / accounts.SESSION_ACCOUNTS).write_text(
            json.dumps({"session": "s1", "email": email}) + "\n", encoding="utf-8"
        )

    def split(self) -> str:
        """Returns:
        deck.INIT serving the hub's Match cards with their agents alternating Main 2.0 and Skills in deck order
        (oldest first), so the agent filter leaves some cards out, the front card among them.
        """
        status, _, body = self.get("/api/match")
        self.assertEqual(status, 200, body)
        listed = json.loads(body)["cards"]
        rank = {
            card["id"]: index
            for index, card in enumerate(
                sorted(listed, key=lambda card: card.get("created_ts") or 0)
            )
        }
        cards = [
            {**card, "agent": "Skills" if rank[card["id"]] % 2 else "Main 2.0"}
            for card in listed
        ]
        self.assertGreater(len(cards), 1, cards)
        return deck.INIT.replace(
            "window.e2eMatch = null;", f"window.e2eMatch = {json.dumps(cards)};"
        )

    def test_chromium_every_widget_equals_its_page_the_queue_widget_holds_its_row_and_a_filter_change_updates_the_dock(
        self,
    ):
        init = self.split()
        self.assertNotEqual(init, deck.INIT)
        dock = self.drive(
            [
                {
                    "width": WIDTH,
                    "height": HEIGHT,
                    "url": f"{self.base}?{WIDTH}-dock#home",
                    "wait": 1500,
                    "probe": probe(DOCK),
                    "shot": str(OUT / f"chromium-{WIDTH}-dock.png"),
                }
            ],
            None,
            init=init,
        )
        (OUT / "chromium-dock.json").write_text(
            json.dumps(dock, indent=1), encoding="utf-8"
        )
        self.assertEqual(
            [error for error in dock["errors"] if "/favicon.ico" not in error], []
        )
        found = dock["results"][0]
        self.assertNotIn("error", found, found)
        self.assertFalse(found["wide"], found)
        with self.subTest(part="queue widget holds only the row"):
            self.assertEqual(
                found["parts"],
                {"feedback": 0, "groups": 0, "learned": 0, "apply": 0, "row": 1},
                found["parts"],
            )
        with self.subTest(part="an item selector names only its own widget's items"):
            self.assertTrue(found["control"]["own"], found["control"])
            self.assertEqual(found["control"]["other"], [], found["control"])
        with self.subTest(
            part="a filter change updates the queue widget in the same frame"
        ):
            self.assertTrue(found["skills"]["jobs"], found)
            self.assertEqual(
                sorted(found["sameFrame"]["queue"]),
                sorted(found["skills"]["jobs"]),
                found,
            )
            self.assertLess(
                len(found["sameFrame"]["queue"]), len(found["before"]["queue"]), found
            )
        with self.subTest(
            part="a filter change leaves only the agent's cards in the Match widget"
        ):
            self.assertTrue(found["after"]["match"], found)
            self.assertTrue(
                set(found["after"]["match"]) <= set(found["skills"]["cards"]), found
            )
            self.assertNotEqual(
                found["after"]["match"], found["before"]["match"], found
            )
        with self.subTest(
            part="a filter change updates the Match widget in the same frame"
        ):
            self.assertEqual(
                found["sameFrame"]["match"], found["after"]["match"], found
            )
        widgets = {widget["key"]: widget for widget in found["widgets"]}
        links = [
            [key, widget["href"], widget["items"]]
            for key, widget in widgets.items()
            if widget["href"] and ITEM_ATTRIBUTE.search(widget["items"])
        ]
        pages = self.drive(
            [
                {
                    "width": WIDTH,
                    "height": HEIGHT,
                    "url": f"{self.base}?{WIDTH}-pages#home",
                    "wait": 1500,
                    "probe": probe(PAGES, links=json.dumps(links)),
                    "shot": str(OUT / f"chromium-{WIDTH}-dock-after.png"),
                }
            ],
            None,
            init=init,
        )
        (OUT / "chromium-pages.json").write_text(
            json.dumps(pages, indent=1), encoding="utf-8"
        )
        self.assertEqual(
            [error for error in pages["errors"] if "/favicon.ico" not in error], []
        )
        shown = {page["key"]: page for page in pages["results"][0]["pages"]}
        for entry in found["registered"]:
            with self.subTest(widget=entry["key"]):
                self.assertEqual(
                    problems(
                        entry["scene"],
                        widgets.get(entry["key"]),
                        shown.get(entry["key"]),
                    ),
                    [],
                )


if __name__ == "__main__":
    unittest.main()
