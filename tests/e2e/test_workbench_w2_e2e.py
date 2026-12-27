from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import iso
from kvb_orchestrator import skill_scripts, tasking

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "workbench-w2-shots")))
DAY = 86400
WHY = "rasci: work/a: 1 key result(s) open; mark them met or set stopped"
STAGED = [
    ["work/c", "set work/c --status running"],
    ["work/c", "set work/c --prio 2"],
    ["work/c", "set work/c --after work/a"],
    ["work/b", "set work/b --drop-after work/a"],
    ["work/d", "set work/d --prio 4"],
    ["work/stale", "set work/stale --status stopped"],
]
COLUMNS = ["waits", "open", "draft", "review", "changes", "queued", "running", "ready", "done"]
WAITING = {"waits": ["operator/push"]}
EMPTY = {column: [] for column in COLUMNS}
BOARD_HELPERS = """
  let asked = 0;
  const get = navigator.credentials.get.bind(navigator.credentials);
  navigator.credentials.get = (options) => {
    asked += 1;
    return @SIGNS@ ? get(options) : Promise.reject(new DOMException("The operator canceled.", "NotAllowedError"));
  };
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (["/api/sign", "/api/tasks"].includes(String(path))) {
      posted.push([String(path), JSON.parse(init.body).items.map((item) => [item.id, item.argv.join(" ")])]);
    }
    return send(path, init);
  };
  const fresh = async (shown, prefix) => until(() => all("#toasts .toast").filter((box) => !shown.has(box)).map(text).find((entry) => entry.startsWith(prefix)), 20000);
  const fits = () => ({tall: document.documentElement.scrollHeight > window.innerHeight, wide: document.documentElement.scrollWidth > window.innerWidth + 1});
  const card = (task) => all("#main .kanban-card").find((node) => node.dataset.task === task) || null;
  const cell = (lane, column) => document.querySelector(`#main .kanban-cell[data-lane="${lane}"][data-column="${column}"]`);
  const lanePage = () => Number((text(document.querySelector('#main .leaf-pager[data-pager^="board-lanes:"] .leaf-pager-at')) || "1/1").split("/")[0]);
  const drawn = () => until(() => document.querySelector("#main svg.kanban-lines defs"), 3000);
  const onLanePage = async (check) => {
    for (let left = 30; left > 0 && laneTurn("Previous page"); left -= 1) {
      laneTurn("Previous page").click();
      await sleep(300);
    }
    await drawn();
    for (let left = 30; left > 0 && !check() && laneTurn("Next page"); left -= 1) {
      laneTurn("Next page").click();
      await sleep(300);
      await drawn();
    }
    return check();
  };
  const eachPage = async (read) => {
    const rewind = async (prefix) => {
      for (let left = 30; left > 0 && boardTurn(prefix, "Previous page"); left -= 1) {
        boardTurn(prefix, "Previous page").click();
        await sleep(80);
      }
    };
    const cellKeys = () => all('#main .leaf-pager[data-pager^="board:"]').map((node) => node.dataset.pager);
    const cells = async () => {
      for (const key of cellKeys().filter((key) => boardTurn(key, "Previous page"))) {
        await rewind(key);
      }
      await sleep(200);
      await drawn();
      const reads = [read()];
      const walk = async (key, label) => {
        for (let left = 30; left > 0 && boardTurn(key, label); left -= 1) {
          boardTurn(key, label).click();
          await sleep(300);
          await drawn();
          reads.push(read());
        }
      };
      for (const key of cellKeys()) {
        await walk(key, "Next page");
        await walk(key, "Previous page");
      }
      return reads;
    };
    await rewind("board-lanes:");
    const pages = await cells();
    for (let left = 30; left > 0 && laneTurn("Next page"); left -= 1) {
      laneTurn("Next page").click();
      await sleep(300);
      pages.push(...(await cells()));
    }
    await rewind("board-lanes:");
    await sleep(200);
    await drawn();
    return pages;
  };
  const drag = async (source, target, label) => {
    const data = new DataTransfer();
    const fire = (node, type) => node.dispatchEvent(new DragEvent(type, {bubbles: true, cancelable: true, dataTransfer: data}));
    const hover = (type) => laneTurn(label) && fire(laneTurn(label), type);
    const hovers = [];
    fire(source, "dragstart");
    for (let left = 10; left > 0 && !target() && laneTurn(label); left -= 1) {
      const from = lanePage();
      hover("dragenter");
      hover("dragover");
      await sleep(150);
      const turned = lanePage();
      hover("dragenter");
      hover("dragover");
      await sleep(150);
      hovers.push([from, turned, lanePage()]);
      hover("dragleave");
      await sleep(900);
    }
    const goal = target();
    if (goal) {
      fire(goal, "dragenter");
      fire(goal, "dragover");
      fire(goal, "drop");
    }
    fire(source, "dragend");
    await sleep(400);
    return {hovers, dropped: Boolean(goal)};
  };
  const shownCard = (task) => untilPaged(() => card(task), 4000);
  const edgeOf = (from, to) => all("#main .kanban-edge").find((node) => node.dataset.from === from && node.dataset.to === to) || null;
  const followEdge = async (from, to) => {
    const marker = edgeOf(from, to);
    if (!marker) {
      return null;
    }
    marker.focus();
    const focused = document.activeElement === marker;
    const labelled = Boolean(marker.getAttribute("aria-label") && marker.getAttribute("title"));
    const page = lanePage();
    marker.click();
    const turned = Boolean(await until(() => card(to) && edgeOf(from, to), 3000));
    const back = edgeOf(from, to);
    const found = {focused, labelled, turned, cardFocused: document.activeElement === card(to), sides: [marker.dataset.side, back ? back.dataset.side : null], pages: [page, Number(marker.dataset.page), lanePage()], hidden: !card(from)};
    if (back) {
      back.click();
      await until(() => card(from), 3000);
    }
    return found;
  };
  const read = async () => {
    const pages = await eachPage(() => ({
      cells: all("#main .kanban-cell").map((box) => [box.closest(".kanban-lane").dataset.lane, box.dataset.column, all(".kanban-card", box).map((node) => node.dataset.task)]),
      cards: all("#main .kanban-card").map((node) => [node.dataset.task, {
        labels: all(".pill[data-label]", node).map((pill) => pill.dataset.label), pending: node.classList.contains("pending") ? node.dataset.pending : null,
        why: node.querySelector(".task-why") ? text(node.querySelector(".task-why")) : null, partly: node.querySelector(".kanban-partly") ? node.querySelector(".kanban-partly").dataset.partly : null,
      }]),
      arrows: all("#main svg.kanban-lines :is(.kanban-arrow, .kanban-edge-line)").map((node) => [node.dataset.from, node.dataset.to, node.classList.contains("pending"), getComputedStyle(node.querySelector(".kanban-link")).strokeDasharray === "none"]),
      queues: all("#main svg.kanban-lines .kanban-queue").map((line) => [line.dataset.tasks, getComputedStyle(line).strokeDasharray !== "none"]),
      lanes: all("#main .kanban-lane").map((lane) => [lane.dataset.lane, lane.querySelector(".lane-toggle").getAttribute("aria-expanded"), all(".kanban-cell", lane).map((box) => box.dataset.column)]),
    }));
    const union = (key) => [...new Map(pages.flatMap((page) => page[key]).map((item) => [JSON.stringify(item), item])).values()];
    const cells = union("cells");
    const cards = new Map(union("cards"));
    const picked = (key) => Object.fromEntries([...cards].filter(([, found]) => found[key] !== null && found[key].length !== 0).map(([task, found]) => [task, found[key]]));
    const arrows = union("arrows");
    const queues = union("queues");
    const together = pages.some((page) => ["work/b", "work/c"].every((task) => page.cards.some(([shown]) => shown === task)));
    return {
      together,
      columns: all("#main .kanban-head .task-column").map((node) => node.dataset.column),
      lanes: [...new Map(union("lanes").map((lane) => [lane[0], lane])).values()].map(([id, open, columns]) => [id, open,
        Object.fromEntries(columns.map((column) => [column, [...new Set(cells.filter(([at, where]) => at === id && where === column).flatMap(([, , tasks]) => tasks))]]))]),
      labels: picked("labels"),
      arrows: arrows.map((arrow) => arrow.slice(0, 3)),
      solid: arrows.map((arrow) => arrow[3]),
      queue: queues.sort((one, two) => two[0].split(" ").length - one[0].split(" ").length)[0] || null,
      pending: picked("pending"),
      apply: (() => {
        const button = document.getElementById("kanban-apply");
        return [button.disabled, button.getAttribute("aria-label"), text(button.querySelector(".count"))];
      })(),
      old: (() => {
        const button = document.getElementById("kanban-old");
        return [button.getAttribute("aria-pressed"), text(button.querySelector(".count"))];
      })(),
      stale: text(document.getElementById("kanban-stale")),
      why: picked("why"),
      partly: picked("partly"),
      listed: all("#kanban-staged li").map((item) => [item.dataset.task, text(item)]),
      unlabelled: all("#main .kanban-box svg.bi").map((svg) => svg.parentElement).filter((owner) => !text(owner) && !(owner.getAttribute("title") && owner.getAttribute("aria-label"))).length,
      ...fits(),
    };
  };
"""
BOARD = """(async () => {@HELPERS@@BOARD_HELPERS@
  if (!(await until(() => card("work/a") && document.querySelector("#main svg.kanban-lines :is(.kanban-arrow, .kanban-edge-line)"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const before = await read();
  const edge = await followEdge("work/a", "work/p5");
  const moved = [await drag(await shownCard("work/c"), () => cell("p2", "running"), "Previous page")];
  await shownCard("work/c");
  moved.push(await drag((await shownCard("work/a")).querySelector(".kanban-handle"), () => card("work/c"), "Next page"));
  const accepts = () => {
    const probe = new DragEvent("dragover", {bubbles: true, cancelable: true, dataTransfer: new DataTransfer()});
    document.querySelector('#main .kanban-cell[data-column="running"]').dispatchEvent(probe);
    return probe.defaultPrevented;
  };
  const leaving = await shownCard("work/d");
  leaving.dispatchEvent(new DragEvent("dragstart", {bubbles: true, cancelable: true, dataTransfer: new DataTransfer()}));
  laneTurn("Previous page").dispatchEvent(new DragEvent("dragenter", {bubbles: true, cancelable: true, dataTransfer: new DataTransfer()}));
  await sleep(300);
  const abandoned = [leaving.isConnected, accepts()];
  document.dispatchEvent(new PointerEvent("pointermove", {bubbles: true}));
  abandoned.push(accepts());
  const arrow = await onLanePage(() => all("#main svg.kanban-lines .kanban-arrow").find((node) => node.dataset.from === "work/a" && node.dataset.to === "work/b"));
  if (arrow) {
    arrow.dispatchEvent(new MouseEvent("click", {bubbles: true}));
  } else {
    const follows = (await shownCard("work/b")).querySelector("details.kanban-menu");
    follows.querySelector("summary").click();
    all('[aria-label="Follows"] button', follows).find((button) => text(button) === "work/a").click();
  }
  await sleep(400);
  const menu = (await shownCard("work/d")).querySelector("details.kanban-menu");
  menu.querySelector("summary").click();
  all("button", menu).find((button) => text(button) === "P4+").click();
  await sleep(400);
  (await shownCard("work/stale")).querySelector(".kanban-stop").click();
  await sleep(400);
  const staged = await read();
  await openTaskMenu("task-filter", "view");
  document.getElementById("kanban-old").click();
  await sleep(300);
  const older = (await read()).lanes.find(([lane]) => lane === "unpinned");
  await openTaskMenu("task-filter", "view");
  document.getElementById("kanban-old").click();
  await sleep(300);
  (await onLanePage(() => document.querySelector('#main .kanban-lane[data-lane="p4"]'))).querySelector(".lane-toggle").click();
  await sleep(300);
  const lane = document.querySelector('#main .kanban-lane[data-lane="p4"]');
  const folded = [lane.querySelector(".lane-toggle").getAttribute("aria-expanded"), lane.querySelector(".kanban-cells").hidden, (await read()).listed];
  lane.querySelector(".lane-toggle").click();
  await sleep(300);
  (await shownCard("work/b")).querySelector(".kanban-title").click();
  await sleep(400);
  const popup = document.getElementById("popup");
  const popped = [popup.open, popup.getAttribute("aria-label")];
  (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await sleep(300);
  const shown = new Set(all("#toasts .toast"));
  await openTaskMenu("task-actions");
  document.getElementById("kanban-apply").click();
  const toast = await fresh(shown, "Apply 6 changes");
  await sleep(600);
  return {before, edge, moved, abandoned, removed: arrow ? "arrow" : "menu", staged, older, folded, popped, toast, asked, posted, after: await read()};
})()"""
FORECAST = """(async () => {@HELPERS@
  const ready = () => document.querySelector("#main svg.burn") && document.querySelector('#task-filter select[aria-label="Trend"]');
  await openTaskMenu("task-filter", "view");
  if (!(await until(ready, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const choose = async (label, value) => {
    const select = document.querySelector(`#task-filter select[aria-label="${label}"]`);
    select.value = value;
    select.dispatchEvent(new Event("change", {bubbles: true}));
    await sleep(600);
  };
  const read = () => ({
    points: Object.fromEntries(["scope", "done", "remaining"].map((name) => [name, all(`#main svg.burn circle.burn-point[data-series="${name}"]`).map((dot) => [Number(dot.dataset.t), Number(dot.dataset.value)])])),
    finishes: all("#main .burn-finish").map((node) => [node.dataset.finish, node.dataset.forecast === "" ? null : Number(node.dataset.forecast), text(node), node.getAttribute("aria-label"), getComputedStyle(node, "::before").backgroundColor]),
    lines: all("#main svg.burn path.burn-finish-line").map((path) => [path.dataset.finish, Number(path.dataset.at), getComputedStyle(path).stroke, path.getAttribute("d").match(/-?\\d+(?:\\.\\d+)?/g).map(Number)]),
    stale: (() => {
      const pill = document.querySelector("#main .burn-stale");
      return [pill.dataset.stale, text(pill), pill.getAttribute("aria-label")];
    })(),
    tall: document.documentElement.scrollHeight > window.innerHeight,
    wide: document.documentElement.scrollWidth > window.innerWidth + 1,
  });
  await choose("Trend", "regression");
  const whole = read();
  await choose("Scope", "agent:Docs");
  const docs = read();
  await choose("Scope", "all");
  return {whole, docs};
})()"""


def probe(template: str, signs: bool) -> str:
    helpers = BOARD_HELPERS.replace("@SIGNS@", "true" if signs else "false")
    return template.replace("@HELPERS@", base.HELPERS).replace("@BOARD_HELPERS@", helpers)


def regression(points: list[list[float]]) -> tuple[float, float, float] | None:
    mean_t = sum(t for t, _ in points) / len(points)
    mean_y = sum(y for _, y in points) / len(points)
    spread = sum((t - mean_t) ** 2 for t, _ in points)
    return (mean_t, mean_y, sum((t - mean_t) * (y - mean_y) for t, y in points) / spread) if spread else None


def finishes(points: dict) -> dict:
    """Returns:
        The finish at fixed and at growing scope, computed here
        independently of plan.js from the drawn burn points.
    """
    done, remaining = regression(points["done"]), regression(points["remaining"])
    last_t, last_scope = points["scope"][-1]
    t0, y0, slope = done
    fixed = last_t if points["remaining"][-1][1] <= 0 else max(last_t, t0 + (last_scope - y0) / slope) if slope > 0 else None
    r0, ry, rslope = remaining
    return {"fixed": fixed, "growing": r0 - ry / rslope if rslope < 0 else None}


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestWorkbenchKanban(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        fresh = iso(now - 3600)
        self.write_council({
            "rasci.json": {
                "work/a": {"title": "Alpha", "status": "queued", "worker": "Stage", "prio": 1, "key_results": [{"text": "shipped", "met": False}], "updated": fresh},
                "work/b": {"title": "Bravo", "status": "running", "worker": "Docs", "prio": 2, "start": iso(now - 3.9 * DAY), "after": ["work/a"], "updated": fresh},
                "work/blocked": {"title": "Blocked one", "status": "blocked", "worker": "Stage", "prio": 3, "updated": fresh},
                "work/p5": {"title": "Five", "status": "queued", "worker": "Stage", "prio": 5, "after": ["work/a"], "updated": fresh},
                "work/c": {"title": "Charlie", "status": "queued", "worker": "Stage", "estimates": {"Stage": {"value": 3, "complexity": 2}}, "updated": fresh},
                "work/d": {"title": "Delta", "status": "queued", "worker": "Skills", "estimates": {"Skills": {"value": 5, "complexity": 1}}, "updated": fresh},
                "work/stale": {"title": "Stale one", "status": "running", "worker": "Stage", "start": iso(now - 5 * DAY), "updated": iso(now - 4 * DAY)},
                "work/stopped": {"title": "Stopped one", "status": "stopped", "worker": "Stage", "start": iso(now - 3.7 * DAY), "end": iso(now - 3600)},
                "work/old": {"title": "Old one", "status": "done", "worker": "Stage", "start": iso(now - 4 * DAY), "end": iso(now - 2 * DAY)},
                "work/done": {"title": "Done one", "status": "done", "worker": "Stage", "start": iso(now - 3.8 * DAY), "end": iso(now - 7200)},
                "operator/push": {"title": "git push", "workdir": "/repo", "status": "queued"},
            },
            "queue.json": {"seq": 2, "entries": [
                {"id": "gate-1", "seq": 1, "kind": "gate", "task": "work/b", "name": "Docs", "hotfix": None, "status": "active", "enqueued": now - 300, "granted": now - 200, "cmd": "make test"},
                {"id": "gate-2", "seq": 2, "kind": "gate", "task": "work/c", "name": "Stage", "hotfix": None, "status": "waiting", "enqueued": now - 100, "granted": None, "cmd": "make test"},
            ]},
        })
        signer = self.pin()
        items = [{"kind": "task", "id": "work/a", "argv": ["set", "work/a", "--status", "done"]}, {"kind": "task", "id": "work/a", "argv": ["set", "work/a", "--prio", "1"]}]
        status, _, body = self.post_json("/api/tasks", {"items": items, "proof": self.signed(items, signer)}, self.guard(self.host))
        self.assertEqual((status, self.scripts.calls), (202, []), body)
        self.run_runner()
        self.assertEqual(self.scripts.calls, [(skill_scripts.RADIO, ["post", "--to", "Stage", "--session", "Operator", f"{tasking.TOLD}: rasci.py set work/a --prio 1"])])
        self.told = len(self.scripts.calls)

    def steps(self, browser: str, signs: bool) -> list[dict]:
        local = f"http://localhost:{self.port}/"
        steps = []
        for width, height in base.WIDTHS:
            steps += [
                {"width": width, "height": height, "url": f"{local}?{width}#tasks/board", "wait": 1200, "probe": probe(BOARD, signs), "shot": str(OUT / f"{browser}-{width}-kanban.png")},
                {"width": width, "height": height, "url": f"{local}?{width}-burn#tasks/burn", "wait": 1200, "probe": probe(FORECAST, signs), "shot": str(OUT / f"{browser}-{width}-forecast.png")},
            ]
        return steps

    def check_board(self, result: dict, signs: bool) -> None:
        self.assertNotIn("error", result, result)
        before, staged, after = result["before"], result["staged"], result["after"]
        self.assertEqual(before["columns"], COLUMNS)
        self.assertEqual(before["lanes"], [
            ["p1", "true", {**EMPTY, "queued": ["work/a"]}],
            ["p2", "true", {**EMPTY, "running": ["work/b"]}],
            ["p3", "true", {**EMPTY, "queued": ["work/blocked"]}],
            ["p4", "true", {**EMPTY, "queued": ["work/p5"]}],
            ["unpinned", "true", {**EMPTY, **WAITING, "queued": ["work/d", "work/c", "queue/gate-2"], "running": ["queue/gate-1", "work/stale"], "done": ["work/done", "work/stopped"]}],
        ])
        self.assertEqual(before["labels"], {"work/blocked": ["blocked"], "work/stale": ["stale"], "work/stopped": ["stopped"]})
        self.assertEqual((sorted(before["arrows"]), before["solid"]), ([["work/a", "work/b", False], ["work/a", "work/p5", False]], [True, True]))
        self.assertEqual((before["old"], before["stale"], before["apply"], before["pending"]), (["false", "1"], "1", [True, "Apply 0 changes", "0"], {}))
        self.assertEqual((before["why"], before["partly"], before["listed"]), ({"work/a": WHY}, {"work/a": "1/2"}, []))
        self.assertEqual(staged["lanes"], [
            ["p1", "true", {**EMPTY, "queued": ["work/a"]}],
            ["p2", "true", {**EMPTY, "running": ["work/c", "work/b"]}],
            ["p3", "true", {**EMPTY, "queued": ["work/blocked"]}],
            ["p4", "true", {**EMPTY, "queued": ["work/d", "work/p5"]}],
            ["unpinned", "true", {**EMPTY, **WAITING, "queued": ["queue/gate-2"], "running": ["queue/gate-1"], "done": ["work/done", "work/stale", "work/stopped"]}],
        ])
        self.assertEqual(sorted(staged["arrows"]), [["work/a", "work/c", True], ["work/a", "work/p5", False]])
        self.assertEqual(staged["queue"], ["work/b work/c", True] if staged["together"] else None)
        self.check_turns(result)
        self.assertEqual(staged["pending"], {
            "work/c": "set work/c --status running\nset work/c --prio 2\nset work/c --after work/a",
            "work/b": "set work/b --drop-after work/a",
            "work/d": "set work/d --prio 4",
            "work/stale": "set work/stale --status stopped",
        })
        self.assertEqual((staged["apply"], staged["stale"], staged["labels"]["work/stale"]), ([False, "Apply 6 changes", "6"], None, ["stopped"]))
        self.assertEqual(result["older"], ["unpinned", "true", {**EMPTY, **WAITING, "queued": ["queue/gate-2"], "running": ["queue/gate-1"], "done": ["work/done", "work/old", "work/stale", "work/stopped"]}])
        listed = [[task, f"rasci.py {argv}"] for task, argv in STAGED]
        self.assertEqual((staged["listed"], result["folded"], result["popped"]), (listed, ["false", True, listed], [True, "work/b"]))
        self.assertTrue(result["toast"].startswith(f"Apply 6 changes: {'handed to the runner' if signs else 'not signed'}"), result["toast"])
        signed = [["/api/sign", STAGED]]
        self.assertEqual((result["asked"], result["posted"]), (1, [*signed, ["/api/tasks", STAGED]] if signs else signed))
        self.assertEqual(after["apply"], [True, "Apply 0 changes", "0"] if signs else [False, "Apply 6 changes", "6"])
        for read in (before, staged, after):
            self.assertEqual((read["unlabelled"], read["tall"], read["wide"]), (0, False, False), read)

    def check_turns(self, result: dict) -> None:
        """Args:
            result: one width's BOARD probe: moved holds the two drags, each with the lane page before, right after
                and after a second dragenter of one hover over the pager's turn; edge the work/a → work/p5 edge
                marker, whose cards sit on different lane pages at every width.
        """
        for (drop, step), moved in zip((("c onto P2", -1), ("a onto c", 1)), result["moved"]):
            with self.subTest(drag=drop):
                self.assertTrue(moved["dropped"], moved)
                for start, turned, again in moved["hovers"]:
                    self.assertEqual((turned - start, again), (step, turned), moved)
        self.assertTrue(result["moved"][0]["hovers"], result["moved"])
        self.assertEqual(result["abandoned"], [False, True, False], "a drag whose card left with the page turn ends at the next pointer move")
        edge = result["edge"]
        self.assertIsNotNone(edge, "work/a and work/p5 share a lane page: no edge marker to follow")
        start, page, landed = edge["pages"]
        self.assertEqual((edge["focused"], edge["labelled"], edge["turned"], edge["hidden"], edge["sides"]), (True, True, True, True, ["bottom", "top"]), edge)
        self.assertEqual((landed, page > start), (page, True), edge)

    def check_forecast(self, result: dict) -> None:
        self.assertNotIn("error", result, result)
        whole, docs = result["whole"], result["docs"]
        expected = finishes(whole["points"])
        self.assertTrue(expected["fixed"] is not None and expected["growing"] is not None and expected["growing"] > expected["fixed"], expected)
        found = {kind: (at, words, label, colour) for kind, at, words, label, colour in whole["finishes"]}
        lines = {kind: (at, stroke, path) for kind, at, stroke, path in whole["lines"]}
        self.assertEqual((sorted(found), sorted(lines), len(whole["lines"])), (["fixed", "growing"], ["fixed", "growing"], 2))
        for kind, at in expected.items():
            with self.subTest(kind=kind):
                self.assertAlmostEqual(found[kind][0], at, delta=0.01)
                self.assertAlmostEqual(lines[kind][0], at, delta=0.01)
                self.assertNotEqual(found[kind][1], "∞")
                self.assertEqual(found[kind][3], lines[kind][1])
        self.assertNotEqual(lines["fixed"][1], lines["growing"][1])
        fixed_path, growing_path = lines["fixed"][2], lines["growing"][2]
        self.assertAlmostEqual(fixed_path[1], fixed_path[3], delta=0.05, msg=f"the fixed-scope finish runs level at the last scope: {fixed_path}")
        self.assertLess(growing_path[3], growing_path[1] - 1, f"the growing-scope finish rises along the scope trend: {growing_path}")
        self.assertEqual(whole["stale"][:2], ["1", "1"])
        self.assertEqual([entry[:3] for entry in docs["finishes"]], [["fixed", None, "∞"], ["growing", None, "∞"]])
        self.assertEqual((docs["lines"], docs["stale"][:2]), ([], ["0", "0"]))
        for read in (whole, docs):
            self.assertEqual((read["tall"], read["wide"]), (False, False), read)

    def check(self, data: dict, browser: str, signs: bool) -> None:
        results = iter(data["results"])
        boards = []
        for width, _ in base.WIDTHS:
            board, forecast = next(results), next(results)
            boards.append(board)
            with self.subTest(browser=browser, width=width):
                self.check_board(board, signs)
                self.check_forecast(forecast)
        self.assertIn("arrow", [board.get("removed") for board in boards])
        self.assertTrue(any(board["staged"]["together"] for board in boards), "no width showed work/b and work/c on one page: the queue line went unread")
        self.assertEqual(self.scripts.calls[self.told:], [])
        if not signs:
            return
        self.run_runner()
        stage = f"{tasking.TOLD}: rasci.py set work/c --status running; rasci.py set work/c --prio 2; rasci.py set work/c --after work/a; rasci.py set work/stale --status stopped"
        batch = [
            (skill_scripts.RADIO, ["post", "--to", "Stage", "--session", "Operator", stage]),
            (skill_scripts.RADIO, ["post", "--to", "Docs", "--session", "Operator", f"{tasking.TOLD}: rasci.py set work/b --drop-after work/a"]),
            (skill_scripts.RADIO, ["post", "--to", "Skills", "--session", "Operator", f"{tasking.TOLD}: rasci.py set work/d --prio 4"]),
        ]
        self.assertEqual(self.scripts.calls[self.told:], batch * len(base.WIDTHS))
        stored = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))
        self.assertEqual((stored["work/c"]["status"], stored["work/c"]["prio"], stored["work/c"]["after"], "after" in stored["work/b"]), ("running", 2, ["work/a"], False))
        self.assertEqual((stored["work/d"]["prio"], stored["work/stale"]["status"], stored["work/a"]["status"]), (4, "stopped", "queued"))

    def test_chromium_stages_drags_signs_one_batch_and_draws_both_forecasts_at_three_widths(self):
        data = self.drive(self.steps("chromium", True), self.authenticator())
        (OUT / "chromium-kanban.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.check(data, "chromium", True)

    def test_firefox_stages_drags_asks_the_passkey_and_draws_both_forecasts_storing_nothing_unsigned(self):
        data = self.drive(self.steps("firefox", False), None, "bidi.mjs", os.environ.get("FIREFOX", "firefox"))
        (OUT / "firefox-kanban.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.check(data, "firefox", False)


if __name__ == "__main__":
    unittest.main()
