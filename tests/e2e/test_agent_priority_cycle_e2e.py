from __future__ import annotations

import json
import os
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
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-305-shots")))
WIDTH, HEIGHT = 900, 800
AGENT = "Stage"
SIGNS = """
  const signs = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path) === "/api/sign") {
      signs.push(JSON.parse(init.body).items);
    }
    return send(path, init);
  };
"""
ORDER = """(async () => {@HELPERS@
  await screenShown(8000);
  const avatar = () => document.querySelector('#agent-order .order-list li[data-name="@AGENT@"] .priority-face');
  if (!(await until(avatar, 15000))) {
    return {error: text(document.getElementById("main"))};
  }@SIGNS@
  const rows = all("#agent-order .order-list li");
  const list = document.querySelector("#agent-order .order-list").getBoundingClientRect();
  const info = document.querySelector("#agent-order-title .order-info");
  const found = {
    lines: rows.map((row) => row.querySelector(".agent-name").getClientRects().length),
    inside: rows.every((row) => row.getBoundingClientRect().right <= list.right + 1),
    ranks: rows.filter((row) => /\\d+\\./.test(row.textContent)).length,
    info: info ? info.getAttribute("data-tip").startsWith("Orders the chair's grants") : false,
    paragraph: all("#agent-order p").some((node) => text(node).startsWith("Orders the chair's grants")),
    actionsBefore: all('#agent-order [data-focus^="order:"]').map((node) => node.dataset.focus),
    before: avatar().dataset.priority,
  };
  avatar().click();
  avatar().click();
  found.pending = avatar().dataset.priority;
  found.signedEarly = signs.length;
  await until(() => signs.length, 8000);
  await rest();
  found.signs = signs;
  const orders = [];
  const board = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path).endsWith("/api/board/order")) {
      orders.push(JSON.parse(init.body).agents);
    }
    return board(path, init);
  };
  found.first = all("#agent-order .order-list li").map((row) => row.dataset.name);
  all("#agent-order .order-list li")[1].querySelector('[data-focus^="name:"]').focus();
  document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowUp", altKey: true, bubbles: true, cancelable: true}));
  await rest();
  found.actionsMoved = all('#agent-order [data-focus^="order:"]').map((node) => node.dataset.focus);
  found.movedRows = all("#agent-order .order-list li[data-moved]").map((row) => row.dataset.name);
  found.unsaved = document.querySelector("#agent-order .order-list").hasAttribute("data-unsaved");
  found.dashed = getComputedStyle(document.querySelector("#agent-order .order-list li[data-moved]")).borderTopStyle;
  window.__echoJoins = true;
  window.dispatchEvent(new Event("focus"));
  await until(() => window.__echoJoined, 4000);
  await rest();
  found.joinedLoad = Boolean(window.__echoJoined);
  found.joined = all("#agent-order .order-list li").map((row) => row.dataset.name);
  await dwell(4000, "an unsaved order goes out only with its button, however long it waits");
  found.ordersWaiting = orders.length;
  document.querySelector('#agent-order [data-focus="order:save"]').click();
  await until(() => orders.length, 8000);
  await until(() => !document.querySelector('#agent-order [data-focus="order:save"]'), 8000);
  await rest();
  found.orders = orders;
  found.actionsSaved = all('#agent-order [data-focus^="order:"]').map((node) => node.dataset.focus);
  found.movedSaved = all("#agent-order .order-list li[data-moved]").length;
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
})()"""
UNSAVED = """(async () => {@HELPERS@
  const names = () => all("#agent-order .order-list li").map((row) => row.dataset.name);
  const listed = () => document.querySelector("#agent-order .order-list li");
  if (!(await until(listed, 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  const orders = [];
  const board = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path).endsWith("/api/board/order")) {
      orders.push(JSON.parse(init.body).agents);
    }
    return board(path, init);
  };
  const move = async () => {
    all("#agent-order .order-list li")[1].querySelector('[data-focus^="name:"]').focus();
    document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowUp", altKey: true, bubbles: true, cancelable: true}));
    await rest();
    return names();
  };
  const found = {signed: names()};
  found.moved = await move();
  document.querySelector('#agent-order [data-focus="order:reset"]').click();
  await rest();
  found.reset = {rows: names(), save: Boolean(document.querySelector('#agent-order [data-focus="order:save"]'))};
  found.movedAgain = await move();
  location.hash = "#tasks";
  await until(() => !document.getElementById("agent-order"), 8000);
  await rest();
  location.hash = "#agents/hierarchy";
  await until(listed, 8000);
  await rest();
  found.back = {rows: names(), save: Boolean(document.querySelector('#agent-order [data-focus="order:save"]')), moved: all("#agent-order .order-list li[data-moved]").length};
  found.movedLast = await move();
  found.orders = orders;
  return found;
})()"""
RELOADED = """(async () => {@HELPERS@
  const listed = () => document.querySelector("#agent-order .order-list li");
  if (!(await until(listed, 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  await rest();
  return {rows: all("#agent-order .order-list li").map((row) => row.dataset.name), save: Boolean(document.querySelector('#agent-order [data-focus="order:save"]')), moved: all("#agent-order .order-list li[data-moved]").length};
})()"""
JOINS = """() => {
  const fetched = window.fetch.bind(window);
  window.fetch = async (path, init) => {
    const response = await fetched(path, init);
    if (!String(path).startsWith("/api/state")) {
      return response;
    }
    const body = await response.json();
    if (window.__echoJoins) {
      window.__echoJoined = body.agent_order.includes("Echo");
    } else {
      body.agent_order = body.agent_order.filter((agent) => agent !== "Echo");
    }
    return new Response(JSON.stringify(body), {status: response.status, headers: response.headers});
  };
}"""
RIGHT_CLICK = """(async () => {@HELPERS@
  await screenShown(8000);
  const avatar = await until(() => all("#main .agent-link").filter((link) => !link.closest(".order-list") && text(link.querySelector(".agent-name")) === "@AGENT@").map((link) => link.querySelector("[data-face]")).find(Boolean), 15000);
  if (!avatar) {
    return {error: text(document.getElementById("main"))};
  }@SIGNS@
  const box = avatar.getBoundingClientRect();
  avatar.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, clientX: box.left + 2, clientY: box.top + 2}));
  const item = await until(() => all(".ctx-menu .ctx-item").find((node) => text(node.querySelector(".ctx-label")) === "Priority"), 4000);
  if (!item) {
    return {error: "no Priority entry", items: all(".ctx-menu .ctx-label").map(text)};
  }
  item.click();
  const early = signs.length;
  await until(() => signs.length, 8000);
  await dwell(2500, "a second signature would come within 1.5 s of the last step");
  return {early, signs};
})()"""
RINGS = """(async () => {@HELPERS@
  await screenShown(8000);
  const keys = () => new Set([...all('#main li[data-name="@AGENT@"] [data-face]'), ...all("#main .agent-link").filter((link) => text(link.querySelector(".agent-name")) === "@AGENT@").map((link) => link.querySelector("[data-face]"))]
    .filter(Boolean).map((face) => face.dataset.face));
  const mine = (box) => [...keys()].some((key) => box.querySelector(`[data-face="${CSS.escape(key)}"]`));
  const ringed = await until(() => all('#main .avatar-rings[data-priority="flexible"]').find(mine), 15000);
  await rest();
  const boxes = all('#main .avatar-rings').filter(mine);
  return {
    count: boxes.length,
    flexible: boxes.filter((box) => box.dataset.priority === "flexible").length,
    shown: boxes.map((box) => getComputedStyle(box, "::after").display),
    lists: [...new Set(boxes.map((box) => (box.closest(".order-list") ? "order" : box.closest(".org-who") ? "hierarchy" : box.closest(".agent-link") ? "link" : "other")))].sort(),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
    found: Boolean(ringed),
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAgentPriorityCycle(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        queue_kit.install(self, time.time())
        self.page_url = f"http://localhost:{self.port}/"

    def probe(self, source: str) -> str:
        return source.replace("@HELPERS@", base.HELPERS).replace("@SIGNS@", SIGNS).replace("@AGENT@", AGENT)

    def test_the_list_keeps_one_line_per_agent_and_a_click_cycle_and_a_right_click_each_sign_once(self):
        register = self.council / "rasci.json"
        tasks = json.loads(register.read_text(encoding="utf-8"))
        register.write_text(json.dumps({**tasks, "work/echo": {"title": "Echo", "status": "queued", "worker": "Echo"}}), encoding="utf-8")
        base.land_orders(self)
        steps = [
            {"width": WIDTH, "height": HEIGHT, "url": f"{self.page_url}?order#agents/hierarchy", "probe": self.probe(ORDER), "shot": str(OUT / f"chromium-{WIDTH}-agent-priority.png")},
            {"width": WIDTH, "height": HEIGHT, "url": f"{self.page_url}?menu#tasks", "probe": self.probe(RIGHT_CLICK), "shot": str(OUT / f"chromium-{WIDTH}-agent-priority-menu.png")},
        ]
        order, menu = self.drive(steps, self.authenticator(), init=JOINS)["results"]
        self.assertNotIn("error", order, order)
        self.assertTrue(order["lines"] and all(count == 1 for count in order["lines"]), order)
        self.assertTrue(order["inside"], order)
        self.assertEqual(order["ranks"], 0)
        self.assertTrue(order["info"], order)
        self.assertFalse(order["paragraph"], order)
        self.assertEqual(order["actionsBefore"], ["order:title"])
        self.assertEqual((order["before"], order["pending"], order["signedEarly"]), ("normal", "flexible", 0))
        self.assertEqual(order["signs"], [[{"kind": "queue", "argv": ["priority", "set", "--agent", AGENT, "--mode", "flexible"]}]])
        moved = [order["first"][1], order["first"][0]]
        self.assertEqual(order["actionsMoved"], ["order:title", "order:save", "order:reset"])
        self.assertEqual((order["movedRows"], order["unsaved"], order["dashed"]), (moved, True, "dashed"), order)
        self.assertTrue(order["joinedLoad"], order)
        self.assertEqual(order["joined"][:2], moved)
        self.assertEqual(order["ordersWaiting"], 0)
        self.assertEqual(len(order["orders"]), 1, order)
        self.assertEqual(order["orders"][0][:2], moved)
        self.assertEqual((order["actionsSaved"], order["movedSaved"]), (["order:title"], 0), order)
        self.assertFalse(order["wide"])
        self.assertNotIn("error", menu, menu)
        self.assertEqual(menu["early"], 0)
        self.assertEqual(menu["signs"], [[{"kind": "queue", "argv": ["priority", "set", "--agent", AGENT, "--mode", "absolute"]}]])

    def test_reset_leaving_and_reloading_each_drop_an_unsaved_order_unsigned(self):
        steps = [
            {"width": WIDTH, "height": HEIGHT, "url": f"{self.page_url}?unsaved#agents/hierarchy", "probe": self.probe(UNSAVED), "shot": str(OUT / f"chromium-{WIDTH}-agent-priority-unsaved.png")},
            {"width": WIDTH, "height": HEIGHT, "url": f"{self.page_url}?reloaded#agents/hierarchy", "probe": self.probe(RELOADED), "shot": str(OUT / f"chromium-{WIDTH}-agent-priority-reloaded.png")},
        ]
        unsaved, reloaded = self.drive(steps, self.authenticator())["results"]
        self.assertNotIn("error", unsaved, unsaved)
        self.assertNotIn("error", reloaded, reloaded)
        signed = unsaved["signed"]
        swapped = [signed[1], signed[0], *signed[2:]]
        self.assertEqual((unsaved["moved"], unsaved["movedAgain"], unsaved["movedLast"]), (swapped, swapped, swapped), unsaved)
        self.assertEqual(unsaved["reset"], {"rows": signed, "save": False})
        self.assertEqual(unsaved["back"], {"rows": signed, "save": False, "moved": 0})
        self.assertEqual(reloaded, {"rows": signed, "save": False, "moved": 0})
        self.assertEqual(unsaved["orders"], [])

    def test_a_flexible_agent_wears_the_outer_ring_in_the_agent_order_and_the_task_list(self):
        (self.httpd.hub.queue_order.script.parent / "priority.json").write_text(json.dumps([{"agent": AGENT, "mode": "flexible"}]), encoding="utf-8")
        steps = [
            {"width": WIDTH, "height": HEIGHT, "url": f"{self.page_url}?rings#agents/hierarchy", "probe": self.probe(RINGS), "shot": str(OUT / f"chromium-{WIDTH}-agent-rings-order.png")},
            {"width": WIDTH, "height": HEIGHT, "url": f"{self.page_url}?rings#tasks", "probe": self.probe(RINGS), "shot": str(OUT / f"chromium-{WIDTH}-agent-rings-tasks.png")},
        ]
        order, tasks = self.drive(steps, self.authenticator())["results"]
        for found in (order, tasks):
            with self.subTest(view=found.get("lists")):
                self.assertTrue(found["found"], found)
                self.assertEqual(found["flexible"], found["count"], found)
                self.assertTrue(all(display == "block" for display in found["shown"]), found)
                self.assertFalse(found["wide"], found)
        self.assertIn("order", order["lists"])
        self.assertIn("link", tasks["lists"])


if __name__ == "__main__":
    unittest.main()
