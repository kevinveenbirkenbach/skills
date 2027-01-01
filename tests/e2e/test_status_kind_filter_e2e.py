from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase
from hub_support import OPTIONS
from kvb_orchestrator.records import digest
from kvb_orchestrator.register import REGISTER, read_register
from kvb_orchestrator.tasks import worktrees

OUT = Path(os.environ.get("E2E_OUT") or Path(tempfile.gettempdir()) / "hub-362-filter-shots")
STATUSES = ("open", "work", "waits", "ended", "running", "waiting", "held", "failed")
PICKED = "Merge the hub tonight?"
KIT = """
  const ring = () => document.querySelector(`${QUEUE_PAGE} .queue-clock-ring`);
  const items = () => (ring() ? all(":scope > li:not(.is-leaving)", ring()) : []);
  const dial = () => items().map((node) => node.dataset.job).sort();
  const chipOf = (key) => document.querySelector(`#main .queue-shows [data-show="${key}"]`);
  const pressed = () => ({running: chipOf("running").getAttribute("aria-pressed"), waiting: chipOf("waiting").getAttribute("aria-pressed")});
  const boxOf = (id) => document.querySelector(`#task-filter [aria-label="Task filters"] [data-filter="${id}"] input`);
  const ticked = async () => {
    await openTaskMenu("task-filter", "status");
    await rest();
    return all('#task-filter [aria-label="Task filters"] input').filter((input) => input.checked).map((input) => input.value);
  };
  const closeFilter = async () => {
    document.getElementById("task-filter").open = false;
    await rest();
  };
  const clock = async () => {
    await screenShown(8000);
    await queuePage();
    const button = await until(() => document.querySelector('#main .queue-modes [data-mode="clock"]'), 8000);
    if (button && button.getAttribute("aria-pressed") !== "true") {
      button.click();
    }
    return until(ring, 8000);
  };
  const toolbar = () => document.querySelector(`${QUEUE_PAGE} .queue-tabs`);
  const frames = () => Object.fromEntries([["tabs", toolbar()], ["subs", toolbar().querySelector(".queue-subs")]].map(([key, node]) => {
    const box = node.getBoundingClientRect();
    return [key, [box.left, box.top, box.width, box.height].map(Math.round)];
  }));
  const real = await (await fetch("/api/state", {cache: "no-store"})).json();
  const jobsOf = (test) => (real.queue_jobs || []).filter(test).map((job) => job.id).sort();
"""
STATUS = """(async () => {@HELPERS@@KIT@
  if (!(await clock())) {
    return {error: "no dial"};
  }
  await ViewStore.set("filter.query", "");
  await rest();
  await openTaskMenu("task-filter", "kind");
  await rest();
  const kinds = all('#task-filter .task-sub-box[data-sub="kind"] .task-sub-group').map((group) => [group.dataset.group,
    all("label.task-sub-pick", group).map((label) => [label.querySelector("input").value, text(label.querySelector(".count"))])]);
  await openTaskMenu("task-filter", "status");
  await rest();
  const groups = all('#task-filter [aria-label="Task filters"] .task-filter-group').map((group) => [group.getAttribute("aria-label"),
    all("[data-filter]", group).map((label) => [label.dataset.filter, label.querySelector("input").type, label.querySelector("input").checked, text(label.querySelector(".count"))])]);
  const frame = document.querySelector("#task-filter .funnel-box").getBoundingClientRect();
  return {groups, kinds, asked: real.inbox.filter((item) => !item.answered && !item.until).length, inside: frame.left >= 0 && frame.right <= innerWidth + 1,
    tasks: real.tasks.map((row) => ({task: row.task, kind: row.kind, status: row.status, ended: row.ended, work: row.open_work.length, queue: row.queue ? row.queue.kind : null})),
    jobs: (real.queue_jobs || []).map((job) => ({id: job.id, kind: job.kind, status: job.status, held: QueueTab.held(job)})), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
RUNNING = """(async () => {@HELPERS@@KIT@
  if (!(await clock())) {
    return {error: "no dial"};
  }
  await ViewStore.set("filter.query", "");
  await rest();
  const running = jobsOf((job) => job.status === "active");
  const waiting = jobsOf((job) => job.status === "waiting" && !QueueTab.held(job));
  const before = {dial: dial(), pressed: pressed()};
  await openTaskMenu("task-filter", "status");
  await rest();
  boxOf("running").click();
  await until(() => JSON.stringify(dial()) === JSON.stringify(running), 8000);
  await rest();
  const only = {dial: dial(), running: items().every((node) => node.classList.contains("is-running")), pressed: pressed(), ticks: await ticked(), query: ViewStore.get("filter.query")};
  await closeFilter();
  chipOf("waiting").click();
  await until(() => JSON.stringify(dial()) === JSON.stringify([...running, ...waiting].sort()), 8000);
  const withWaiting = {dial: dial(), pressed: pressed(), ticks: await ticked()};
  await closeFilter();
  chipOf("running").click();
  await until(() => JSON.stringify(dial()) === JSON.stringify(waiting), 8000);
  const withoutRunning = {dial: dial(), pressed: pressed(), ticks: await ticked()};
  boxOf("waiting").click();
  await until(() => !boxOf("waiting").checked, 4000);
  boxOf("running").click();
  await until(() => JSON.stringify(dial()) === JSON.stringify(running), 8000);
  await closeFilter();
  await rest();
  return {running, waiting, before, only, withWaiting, withoutRunning, last: {dial: dial(), pressed: pressed(), query: ViewStore.get("filter.query")}};
})()"""
NARROW = """(async () => {@HELPERS@@KIT@
  if (!(await clock())) {
    return {error: "no dial"};
  }
  const running = jobsOf((job) => job.status === "active");
  await until(() => JSON.stringify(dial()) === JSON.stringify(running), 8000);
  await rest();
  return {running, dial: dial(), pressed: pressed(), query: ViewStore.get("filter.query"), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
VIEWS = """(async () => {@HELPERS@@KIT@
  const want = real.tasks.filter((row) => row.kind === "queue" && row.status === "running").map((row) => row.task).sort();
  await screenShown(8000);
  await until(() => all("#main .task-row").length, 8000);
  await rest();
  const list = all("#main .task-row").map((row) => row.dataset.task).sort();
  location.hash = "#tasks/board";
  await until(() => all("#main .kanban-card[data-task]").length, 8000);
  await rest();
  const board = all("#main .kanban-card[data-task]").map((card) => card.dataset.task).sort();
  return {want, list, board, query: ViewStore.get("filter.query")};
})()"""
TABS = """(async () => {@HELPERS@@KIT@
  if (!(await clock())) {
    return {error: "no dial"};
  }
  await ViewStore.set("filter.query", "");
  await until(() => pressed().running === "true" && pressed().waiting === "true", 4000);
  await document.fonts.ready;
  await rest();
  const card = toolbar().closest(".card").getBoundingClientRect();
  const place = (node) => {
    const box = node.getBoundingClientRect();
    return {at: [Math.round(box.left + box.width / 2), Math.round(box.top + box.height / 2)],
      inside: box.left >= card.left && box.right <= card.right && box.top >= card.top && box.bottom <= card.bottom};
  };
  return {running: place(chipOf("running")), waiting: place(chipOf("waiting")), menu: place(toolbar().querySelector("[data-pause-menu]")),
    rows: toolbarRows(toolbar()), frames: frames(), pressed: pressed()};
})()"""
CLICKED = """(async () => {@HELPERS@@KIT@
  await rest();
  return pressed();
})()"""
OPENED = """(async () => {@HELPERS@@KIT@
  const menu = await until(() => toolbar().querySelector(".queue-pause-menu"), 4000);
  if (!menu) {
    return {opened: false};
  }
  await rest();
  const box = menu.getBoundingClientRect();
  return {opened: true, frames: frames(), position: getComputedStyle(menu).position, visible: menu.checkVisibility(),
    inside: box.left >= 0 && box.right <= innerWidth + 1 && box.top >= 0 && box.bottom <= innerHeight + 1, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
TARGETS = ("running", "waiting", "menu")
LAID = {"ended": 2, "failed": 1, "running": 1, "held": 1, "waits": 1}


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@KIT@", KIT)


def expected_counts(found: dict) -> dict:
    """Args:
        found: the STATUS probe's tasks and jobs as /api/state served them.

    Returns:
        Per status the count the hub's task and queue state holds, for Waits on you the open items of its inbox.
    """
    tasks, jobs = found["tasks"], found["jobs"]
    plain = [row for row in tasks if row["kind"] != "queue"]
    return {
        "open": sum(not row["ended"] for row in plain),
        "work": sum(row["work"] > 0 for row in plain),
        "waits": found["asked"],
        "ended": sum(row["ended"] for row in tasks),
        "running": sum(job["status"] == "active" for job in jobs),
        "waiting": sum(job["status"] == "waiting" and not job["held"] for job in jobs),
        "held": sum(job["held"] for job in jobs),
        "failed": sum(row["kind"] == "queue" and row["ended"] and row["status"] == "stopped" for row in tasks),
    }


def tally(kinds: object) -> list:
    """Args:
        kinds: kind names, empty ones left out.

    Returns:
        [[kind, count as text]] sorted by kind.
    """
    return [[kind, str(count)] for kind, count in sorted(Counter(kind for kind in kinds if kind).items())]


def expected_kinds(found: dict) -> list:
    """Args:
        found: the STATUS probe's tasks and jobs.

    Returns:
        [group, [[kind, count]]] per group: every task kind, then every queue job kind, a job counted once by id.
    """
    queued = {row["task"]: row["queue"] for row in found["tasks"] if row["kind"] == "queue"}
    for job in found["jobs"]:
        queued.setdefault(f"queue/{job['id']}", job["kind"])
    return [["Tasks", tally(row["kind"] for row in found["tasks"])], ["Queue jobs", tally(queued.values())]]


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestStatusKindFilter(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        queue_kit.install(self, time.time())
        self.page_url = f"http://localhost:{self.port}/"

    def step(self, name: str, template: str, width: int = 1366, height: int = 768, view: str = "tasks/queue") -> dict:
        """Args:
            name: the step's slug in its URL and screenshot.
            template: the probe, before probe() fills it.
            width: the window width.
            height: the window height.
            view: the hash the step opens.

        Returns:
            One step of the CDP driver.
        """
        return {"width": width, "height": height, "url": f"{self.page_url}?362-{name}-{width}#{view}", "probe": probe(template), "shot": str(OUT / f"chromium-{width}-{name}.png")}

    def results(self, name: str, steps: list[dict]) -> list[dict]:
        data = self.drive(steps, None)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for result in data["results"]:
            self.assertIsInstance(result, dict, data["results"])
            self.assertNotIn("error", result, result)
        return data["results"]

    def lay_one_of_each_status(self) -> None:
        now = time.time()
        self.write_tree()
        busy = next(tree["path"] for tree in worktrees(self.httpd.hub.tree.get()) if tree["open_work"])
        waits = {"title": "git pull", "workdir": str(self.outside), "description": "waits", "check": "manual", "status": "queued", "roles": {"Operator": "R"}}
        queue = json.loads((self.council / "queue.json").read_text(encoding="utf-8"))
        broken = {**queue["entries"][0], "id": "q-9", "seq": 9, "lock": "7-9", "enqueued": now - 300, "granted": now - 290}
        self.write_council({
            REGISTER: {**read_register(self.council / REGISTER), "work/echo": {"title": "Echo", "status": "done", "worker": "Docs", "workdir": busy},
                       "operator/pull": waits, "operator/picked": {**waits, "title": PICKED, "check": "decision", "options": OPTIONS, "recommended": OPTIONS[0]["label"]}, "operator/later": {**waits, "title": "git gc"}},
            "queue.json": {**queue, "entries": [*queue["entries"], broken]},
            "queue-history.jsonl": self.jsonl([{"id": "q-9-1", "kind": "test", "start": now - 290, "end": now - 200, "exit": 2}]),
        })
        self.httpd.hub.answers.insert("operator/picked", {"sha256": digest(PICKED), "label": "Wait", "message": "m-1"})
        self.assertEqual(self.route("/api/inbox/mark", {"kind": "operator", "id": "operator/later", "until": now + 3600, "pinned": False})[0], 200)

    def check_counts(self, found: dict) -> None:
        self.assertEqual([title for title, _ in found["groups"]], ["Tasks", "Queue jobs"], found)
        boxes = [entry for _, entries in found["groups"] for entry in entries]
        self.assertEqual([entry[:3] for entry in boxes], [[status, "checkbox", False] for status in STATUSES], found)
        want = expected_counts(found)
        self.assertEqual({entry[0]: entry[3] for entry in boxes if entry[0] in want}, {status: str(count) for status, count in want.items()}, found)
        self.assertEqual({status: want[status] for status in LAID}, LAID, want)
        self.assertEqual(want["work"], want["open"] + 1, want)

    def test_status_shows_tasks_and_queue_jobs_as_counted_checkboxes_and_kind_every_kind_of_the_data(self):
        self.lay_one_of_each_status()
        for (width, _), found in zip(((1366, 768), (390, 844)), self.results("status", [self.step("filter-status", STATUS, width, height) for width, height in ((1366, 768), (390, 844))]), strict=True):
            with self.subTest(width=width):
                self.check_counts(found)
                self.assertEqual(found["kinds"], expected_kinds(found))
                self.assertIn("deploy", [kind for kind, _ in found["kinds"][1][1]], found["kinds"])
                self.assertTrue(found["inside"], found)
                self.assertFalse(found["wide"], found)

    def test_ticking_only_running_shows_only_running_jobs_and_the_clock_switches_are_the_same_setting(self):
        found, narrow, views = self.results("running", [self.step("clock-running", RUNNING), self.step("clock-running", NARROW, 390, 844), self.step("views-running", VIEWS, view="tasks/list")])
        running, waiting = found["running"], found["waiting"]
        self.assertTrue(running and waiting, found)
        self.assertEqual(found["before"]["pressed"], {"running": "true", "waiting": "true"}, found)
        self.assertEqual(found["only"], {"dial": running, "running": True, "pressed": {"running": "true", "waiting": "false"}, "ticks": ["running"], "query": "status:running"}, found)
        self.assertEqual(found["withWaiting"], {"dial": sorted([*running, *waiting]), "pressed": {"running": "true", "waiting": "true"}, "ticks": ["running", "waiting"]}, found)
        self.assertEqual(found["withoutRunning"], {"dial": waiting, "pressed": {"running": "false", "waiting": "true"}, "ticks": ["waiting"]}, found)
        self.assertEqual(found["last"], {"dial": running, "pressed": {"running": "true", "waiting": "false"}, "query": "status:running"}, found)
        self.assertEqual((narrow["dial"], narrow["pressed"], narrow["query"], narrow["wide"]), (running, {"running": "true", "waiting": "false"}, "status:running", False), narrow)
        self.assertTrue(views["want"], views)
        self.assertEqual((views["list"], views["board"], views["query"]), (views["want"], views["want"], "status:running"), views)

    def tap(self, at: list[int], template: str, width: int, height: int) -> dict:
        """Args:
            at: the viewport point a real left mouse press and release clicks.
            template: the probe after the click, before probe() fills it.
            width: the window width.
            height: the window height.

        Returns:
            One step of the CDP driver on the page the step before it opened.
        """
        return {"width": width, "height": height, "url": None, "wait": 0, "drag": [at, at], "probe": probe(template), "shot": None}

    def test_the_clock_switches_and_the_pause_menu_button_lie_inside_the_card_take_real_clicks_and_the_menu_opens_as_an_overlay(self):
        sizes = ((1366, 768), (390, 844))
        measured = self.results("tabs", [self.step("tabs", TABS, width, height) for width, height in sizes])
        for (width, _), found in zip(sizes, measured, strict=True):
            self.assertEqual({key: found[key]["inside"] for key in TARGETS}, dict.fromkeys(TARGETS, True), (width, found))
        self.assertEqual(measured[0]["rows"], 1, measured[0])
        steps = []
        for (width, height), found in zip(sizes, measured, strict=True):
            taps = [self.tap(found[key]["at"], CLICKED, width, height) for key in ("running", "waiting")]
            steps += [self.step("tabs", TABS, width, height), *taps, {**self.tap(found["menu"]["at"], OPENED, width, height), "shot": str(OUT / f"chromium-{width}-pause-menu.png")}]
        clicked = self.results("tabs-clicked", steps)
        for index, ((width, _), found) in enumerate(zip(sizes, measured, strict=True)):
            again, running, waiting, opened = clicked[4 * index : 4 * index + 4]
            with self.subTest(width=width):
                self.assertEqual(again, found)
                self.assertEqual([again["pressed"], running, waiting], [{"running": "true", "waiting": "true"}, {"running": "false", "waiting": "true"}, {"running": "false", "waiting": "false"}], found)
                self.assertTrue(opened["opened"], opened)
                self.assertEqual(opened["frames"], found["frames"], opened)
                self.assertIn(opened["position"], ("absolute", "fixed"), opened)
                self.assertTrue(opened["visible"] and opened["inside"], opened)
                self.assertFalse(opened["wide"], opened)


if __name__ == "__main__":
    unittest.main()
