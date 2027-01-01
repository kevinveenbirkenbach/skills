from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import harbour_kit as kit
import hub_e2e_kit as base
import queue_fake
from _queue_session import start_time
from hub_support import REPO_ROOT, RUNNER_ONCE
from kvb_orchestrator import harbour_steer, skill_scripts
from kvb_orchestrator.records import digest
from kvb_orchestrator.register import REGISTER, read_register
from kvb_orchestrator.skill_scripts import OPERATOR_SCRIPT
from test_hub_harbour_steer_routes import scanned
from test_hub_queue_controls import QUEUE
from test_hub_queue_overlay import ROWS

OUT = Path(os.environ.get("E2E_OUT") or Path(tempfile.gettempdir()) / "hub-317-harbour-steer-shots")
REPO = "github.com/me/demo"
FRESH = "github.com/me/fresh-pier"
JOB = {"kind": "gate", "agent": "Ann", "session": "e2e-ann", "task": "e2e-t1", "reason": "", "eta_s": None, "override": False, "class": "feature", "cmd": "make test"}
LENS = {
    "nodes": [{"id": "e2e-ann", "kind": "session", "label": "Ann"}, {"id": "e2e-ext", "kind": "session", "label": "Visitor", "scope": "external"}],
    "presence": {"e2e-ann": "working"},
    "tasks": [{"task": "e2e-t1", "worker": "Ann", "repo": REPO, "ended": None, "kind": "work"}],
    "jobs": [
        {**JOB, "id": "gate-11", "status": "active", "position": None},
        {**JOB, "id": "gate-12", "status": "waiting", "position": 1},
        {**JOB, "id": "gate-13", "status": "waiting", "position": 2},
        {**JOB, "id": "gate-14", "status": "waiting", "position": 3, "barrier": True},
    ],
}
INIT = """() => {
  const lens = @LENS@;
  const pass = window.fetch.bind(window);
  window.harbourSent = [];
  window.fetch = async (input, init) => {
    const url = new URL(String(typeof input === "string" ? input : input.url), location.href).pathname;
    const response = await pass(input, init);
    if (init && init.method === "POST") {
      const parsed = (raw) => {
        try {
          return JSON.parse(raw);
        } catch {
          return null;
        }
      };
      window.harbourSent.push({path: url, status: response.status, body: parsed(init.body), answer: parsed(await response.clone().text())});
    }
    if (!lens || !url.startsWith("/api/state")) {
      return response;
    }
    const real = await response.json();
    const graph = real.graph || {};
    const merged = {...real, graph: {...graph, everyone: [...(graph.everyone || graph.nodes || []), ...lens.nodes]}, presence: {...(real.presence || {}), ...lens.presence},
      tasks: [...(real.tasks || []), ...lens.tasks], queue_jobs: lens.jobs};
    return new Response(JSON.stringify(merged), {status: 200, headers: {"Content-Type": "application/json"}});
  };
  const spy = window.setInterval(() => {
    if (typeof HarbourRegistry === "object") {
      window.clearInterval(spy);
      HarbourRegistry.register("event", {id: "e2e-steer-scene", on: "scene", run: ({scene}) => {
        window.harbourSeen = scene;
      }});
    }
  }, 5);
}"""
KIT = kit.FRAME + """
  const screen = () => document.querySelector("#main .harbour-screen");
  const stage = () => document.querySelector("#main .harbour-stage");
  const spotOf = (id) => document.querySelector(`#main .harbour-spot[data-entity="${CSS.escape(id)}"]`);
  const entity = (id) => (window.harbourSeen && window.harbourSeen.entities.find((one) => one.id === id)) || null;
  const settled = quiet;
  const ready = async (id) => {
    await screenShown(8000);
    const seeded = await until(() => spotOf(id) && entity(id), 25000);
    await settled();
    return Boolean(seeded);
  };
  const centre = (node) => {
    const box = node.getBoundingClientRect();
    return [box.left + box.width / 2, box.top + box.height / 2];
  };
  const sent = (path) => window.harbourSent.filter((one) => one.path === path);
  const menuItems = () => all('.ctx-menu:not([hidden]) [role="menuitem"]');
  const labelOf = (node) => (node ? text(node.querySelector(".ctx-label")) : null);
  const inMenu = () => Boolean(document.activeElement && document.activeElement.closest(".ctx-menu"));
  const toasts = () => all("#toasts .toast").map(text);
  const aim = async (id) => {
    const spot = spotOf(id);
    spot.focus();
    await settled();
    const button = document.querySelector("#page-tools [data-harbour-build]");
    const fold = button.closest("details:not([open])");
    if (fold) {
      fold.querySelector(":scope > summary").click();
      await until(() => button.checkVisibility(), 2000);
    }
    button.focus();
    return {focus: screen().dataset.focus, active: document.activeElement === button};
  };
  const pick = async (start) => {
    const items = await until(() => (menuItems().length && inMenu() ? menuItems() : null), 6000);
    const node = (items || []).find((one) => (labelOf(one) || "").startsWith(start)) || null;
    if (node) {
      node.focus();
    }
    return {label: labelOf(node), labels: (items || []).map(labelOf), focused: document.activeElement === node};
  };
  const pointer = (node, type, [x, y]) => node.dispatchEvent(new PointerEvent(type, {pointerId: 1, isPrimary: true, button: 0, buttons: type === "pointerup" ? 0 : 1,
    clientX: x, clientY: y, bubbles: true, cancelable: true, composed: true}));
  const drag = (node, from, to) => {
    pointer(node, "pointerdown", from);
    pointer(document.body, "pointermove", [(from[0] + to[0]) / 2, (from[1] + to[1]) / 2]);
    pointer(document.body, "pointermove", to);
    pointer(document.body, "pointerup", to);
  };
  const posts = async (path, count) => {
    const found = await until(() => (sent(path).length >= count ? sent(path) : null), 15000);
    await rest();
    return found ? {posts: found.map((one) => ({status: one.status, body: one.body, answer: one.answer}))} : {error: `fewer than ${count} posts to ${path}`};
  };
"""
AIM = """(async () => {@HELPERS@@KIT@
  if (!(await ready(@ID@))) {
    return {error: "no harbour scene"};
  }
  return aim(@ID@);
})()"""
PICK = """(async () => {@HELPERS@@KIT@
  return pick(@LABEL@);
})()"""
POSTED = """(async () => {@HELPERS@@KIT@
  return posts(@PATH@, @COUNT@);
})()"""
TOASTED = """(async () => {@HELPERS@@KIT@
  const toast = await until(() => toasts().find((line) => line.includes(@TEXT@)), 8000);
  return toast ? {toast, paths: window.harbourSent.map((one) => one.path)} : {error: `no toast ${@TEXT@}`};
})()"""
BENCH = """(async () => {@HELPERS@@KIT@
  const sheet = await until(() => document.querySelector("#sheet:not([hidden]) [data-agent-start-sheet]"), 8000);
  if (!sheet) {
    return {error: "no agent start dialog"};
  }
  const reason = sheet.querySelector("[data-reason]");
  return {title: text(document.querySelector("#sheet .sheet-head h2")), reason: reason ? text(reason) : null, tasks: all("[data-agent-task] option:not([disabled])", sheet).map((node) => node.value),
    toasts: toasts(), paths: window.harbourSent.map((one) => one.path)};
})()"""
FIELD = """(async () => {@HELPERS@@KIT@
  const field = await until(() => (document.activeElement && document.activeElement.matches("[data-harbour-new-pier]") ? document.activeElement : null), 6000);
  if (!field) {
    return {error: "no focused name field"};
  }
  field.select();
  return {field: true};
})()"""
TYPED = """(async () => {@HELPERS@@KIT@
  navigator.credentials.get = () => Promise.reject(new DOMException("The passkey dialog was cancelled.", "NotAllowedError"));
  const field = document.querySelector("[data-harbour-new-pier]");
  return {value: field ? field.value : null};
})()"""
BUILT = """(async () => {@HELPERS@@KIT@
  const added = await posts(@PATH@, 1);
  const site = await until(() => (spotOf(@SITE@) && spotOf(@SITE@).dataset.building === "true" ? spotOf(@SITE@) : null), 25000);
  const task = added.posts && added.posts[0].answer ? added.posts[0].answer.task : "";
  const asked = await until(() => sent("/api/sign").find((one) => one.body && (one.body.items || []).some((item) => item.id === task)), 15000);
  const cancelled = await until(() => toasts().find((line) => line.includes("not signed")), 8000);
  return {...added, building: Boolean(site), drag: site ? site.dataset.drag || null : "no site", asked: asked ? asked.body.items : null, cancelled: cancelled || null,
    approved: sent("/api/inbox/approve").length};
})()"""
DRAGGED = """(async () => {@HELPERS@@KIT@
  if (!(await ready("hold:gate-14"))) {
    return {error: "no harbour scene"};
  }
  const moved = {};
  for (const id of [@PIER@, "station:forge"]) {
    const before = entity(id).box.x;
    const node = spotOf(id);
    const [x, y] = centre(node);
    const count = sent(@MOVE@).length;
    drag(node, [x, y], [x + 40, y]);
    const post = await until(() => sent(@MOVE@)[count], 8000);
    const after = await until(() => (entity(id) && entity(id).box.x !== before ? entity(id).box.x : null), 8000);
    moved[id] = {before, after, status: post && post.status, body: post && post.body};
    await settled();
  }
  const crate = spotOf("job:gate-13");
  drag(crate, centre(crate), centre(spotOf("job:gate-12")));
  const queued = await posts("/api/queue", 1);
  const signs = sent("/api/sign").length;
  const figure = entity("agent:e2e-ann");
  if (spotOf("agent:e2e-ann").dataset.shown !== "true") {
    const [wx, wy] = centre(spotOf("agent:e2e-ann"));
    const scale = HARBOUR_SPRITES.levels[figure.level].home;
    stage().dispatchEvent(new WheelEvent("wheel", {clientX: wx, clientY: wy, deltaY: Math.log(scale / painting().cam.scale) / Math.log(HarbourInput.factorOf(1, 0)), deltaMode: 0, bubbles: true, cancelable: true}));
    await until(() => spotOf("agent:e2e-ann").dataset.shown === "true", 6000);
    await settled();
  }
  const box = spotOf("job:gate-13");
  drag(box, centre(box), centre(spotOf("agent:e2e-ann")));
  const asked = await until(() => sent("/api/sign").slice(signs).find((one) => one.body && (one.body.items || []).some((item) => item.kind === "task")), 15000);
  const assigned = asked ? asked.body.items.map((item) => ({kind: item.kind, id: item.id, argv: item.argv})) : {toasts: toasts(), under: document.elementsFromPoint(...centre(spotOf("agent:e2e-ann"))).map((node) => (node.dataset && (node.dataset.spot || node.dataset.agent || node.dataset.drop)) || String(node.className)).slice(0, 6), signs: sent("/api/sign").slice(signs).map((one) => one.body)};
  const unmoved = sent("/api/queue").length;
  const worker = spotOf("agent:e2e-ann");
  const twin = document.createElement("span");
  twin.dataset.agent = worker.dataset.agent;
  twin.textContent = "twin";
  worker.parentElement.append(twin);
  const menuOf = async (node) => {
    const [x, y] = centre(node);
    node.dispatchEvent(new MouseEvent("contextmenu", {clientX: x, clientY: y, button: 2, bubbles: true, cancelable: true}));
    await until(() => menuItems().length, 4000);
    const element = all('.ctx-menu:not([hidden]) [role="menuitem"][data-scope="element"]').map(labelOf);
    document.body.click();
    await until(() => !menuItems().length, 4000);
    return element;
  };
  const right = {harbour: await menuOf(worker), hub: await menuOf(twin)};
  twin.remove();
  return {moved, queued, assigned, unmoved, right};
})()"""
ROW = """(async () => {@HELPERS@@KIT@
  await queuePage();
  const card = (id) => document.querySelector(`#main .queue-tab .queue-card[data-job="${id}"]`);
  if (!(await until(() => card("q-13") && card("q-14"), 8000))) {
    return {error: "no queue cards"};
  }
  card("q-13").click();
  const barrier = await until(() => document.querySelector('.queue-action[data-action="barrier"]:not([data-lift])'), 6000);
  barrier.click();
  await posts("/api/queue", 3);
  const moves = new DataTransfer();
  card("q-14").dispatchEvent(new DragEvent("dragstart", {dataTransfer: moves, bubbles: true}));
  card("q-13").dispatchEvent(new DragEvent("dragover", {dataTransfer: moves, bubbles: true, cancelable: true}));
  card("q-13").dispatchEvent(new DragEvent("drop", {dataTransfer: moves, bubbles: true, cancelable: true}));
  return posts("/api/queue", 4);
})()"""
PULLED = """(async () => {@HELPERS@@KIT@
  const crane = spotOf("queue:railway");
  const [x, y] = centre(crane);
  drag(crane, [x, y], [x, y + 40]);
  return posts("/api/queue", @COUNT@);
})()"""
ROW_PAUSE = """(async () => {@HELPERS@@KIT@
  await queuePage();
  const button = await until(() => document.querySelector('#main .queue-tab [data-pause="pause"]'), 8000);
  if (!button) {
    return {error: "no pause button"};
  }
  const label = button.getAttribute("aria-label");
  const glyphOnly = !text(button).trim();
  button.click();
  return {...(await posts("/api/queue", @COUNT@)), label, glyphOnly};
})()"""


def probe(template: str, **values: object) -> str:
    filled = template.replace("@HELPERS@", base.HELPERS).replace("@KIT@", KIT).replace("@PIER@", json.dumps(f"repo:{REPO}")).replace("@MOVE@", json.dumps(harbour_steer.MOVE_ROUTE))
    for key, value in values.items():
        filled = filled.replace(f"@{key}@", json.dumps(value))
    return filled


def step(name: str, template: str, **extra: object) -> dict:
    """Args:
        name: the step's slug in its screenshot.
        template: the probe, filled by probe().
        extra: driver keys over a 1366 x 768 step without navigation.

    Returns:
        One step of the CDP driver.
    """
    return {"width": 1366, "height": 768, "probe": template, "shot": str(OUT / f"chromium-steer-{name}.png"), "gesture": True, **extra}


def through(name: str, spot: str, label: str, outcome: str) -> list[dict]:
    """Args:
        name: the slug of the three steps.
        spot: the entity id the focus walks to.
        label: the start of the build menu entry Enter runs.
        outcome: the probe that awaits what the entry did.

    Returns:
        The keyboard path: focus on the spot and the build tool, a real Enter opens the menu with the spot's entries, the
        entry takes the focus, a real Enter runs it.
    """
    return [step(f"{name}-aim", probe(AIM, ID=spot)), step(f"{name}-menu", probe(PICK, LABEL=label), keys=["Enter"]), step(f"{name}-run", outcome, keys=["Enter"])]


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class SteerCase(base.OrchestratorE2ECase):
    lens: dict | None = LENS

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.page_url = f"http://localhost:{self.port}/"
        scanned(self)
        real = skill_scripts.Scripts(skills=REPO_ROOT / "skills", council=self.council, home=self.state.parent)
        fake = self.scripts.run
        self.scripts.run = lambda script, args: real.run(script, args) if (script, args[:1]) == (OPERATOR_SCRIPT, ["add"]) else fake(script, args)

    def results(self, name: str, steps: list[dict]) -> list[dict]:
        first = {**steps[0], "url": f"{self.page_url}?317-steer-{name}#harbour"}
        data = self.drive([first, *steps[1:]], self.authenticator(), init=INIT.replace("@LENS@", json.dumps(self.lens)))
        (OUT / f"chromium-steer-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for result in data["results"]:
            self.assertIsInstance(result, dict, data["results"])
            self.assertNotIn("error", result, result)
        return data["results"]

    def jobs(self, kind: str) -> list[list[str]]:
        return [job["argv"] for job in self.httpd.hub.jobs.listed() if job.get("kind") == kind]

    def offsets(self) -> dict:
        (mine,) = harbour_steer.stored(self.council)["moved"].values()
        return mine


class TestHarbourSteer(SteerCase):
    def test_chromium_drags_a_pier_a_hall_and_a_crate_and_offers_the_hubs_own_menu_for_an_agent(self):
        (found,) = self.results("drag", [step("drag", probe(DRAGGED))])
        pier, hall = found["moved"][f"repo:{REPO}"], found["moved"]["station:forge"]
        for moved, kind, name in ((pier, "piers", REPO), (hall, "halls", "forge")):
            self.assertEqual((moved["status"], moved["body"]["kind"], moved["body"]["name"], moved["body"]["expect"]), (200, kind, name, None), moved)
            self.assertGreater(moved["body"]["dx"], 0)
            self.assertAlmostEqual(moved["after"] - moved["before"], moved["body"]["dx"], places=2)
        self.assertEqual(self.offsets(), {"piers": {REPO: pier["body"]["dx"]}, "halls": {"forge": hall["body"]["dx"]}})
        self.assertEqual([post["body"]["items"] for post in found["queued"]["posts"]], [[{"kind": "queue", "argv": ["move", "gate-13", "--before", "gate-12"]}]])
        self.assertEqual(self.jobs("queue"), [["move", "gate-13", "--before", "gate-12"]])
        self.assertEqual(found["assigned"], [{"kind": "task", "id": "e2e-t1", "argv": ["set", "e2e-t1", "--worker", "Ann"]}])
        self.assertEqual(found["unmoved"], 1)
        self.assertTrue(found["right"]["harbour"], found["right"])
        self.assertEqual(found["right"]["harbour"], found["right"]["hub"])

    def test_chromium_reaches_hold_lift_lever_a_pier_move_and_a_guest_by_real_keys(self):
        steps = [
            *through("hold", "job:gate-12", "Lower a boom", probe(POSTED, PATH="/api/queue", COUNT=1)),
            *through("lift", "hold:gate-14", "Lift the boom", probe(POSTED, PATH="/api/queue", COUNT=2)),
            *through("lever", "queue:railway", "Pull the lever", probe(POSTED, PATH="/api/queue", COUNT=3)),
            *through("pier", f"repo:{REPO}", "Move the pier right", probe(POSTED, PATH=harbour_steer.MOVE_ROUTE, COUNT=1)),
            step("guest-aim", probe(AIM, ID="guest:e2e-ext")),
            step("guest-menu", probe(PICK, LABEL="New pier"), keys=["Enter"]),
        ]
        results = self.results("keys", steps)
        hold, lift, lever, pier, guest = results[2], results[5], results[8], results[11], results[13]
        self.assertTrue(results[1]["label"].startswith("Lower a boom") and results[1]["focused"], results[1])
        self.assertEqual([post["body"]["items"][0]["argv"] for post in lift["posts"]], [["barrier", "gate-12"], ["barrier", "gate-14", "--lift"]])
        self.assertEqual([post["status"] for post in hold["posts"] + lift["posts"][1:]], [202, 202])
        self.assertEqual((lever["posts"][2]["status"], lever["posts"][2]["body"]["items"]), (202, [{"kind": "queue", "argv": ["pause"]}]))
        self.assertEqual(sorted(self.jobs("queue")), [["barrier", "gate-12"], ["barrier", "gate-14", "--lift"], ["pause"]])
        self.assertEqual((pier["posts"][0]["status"], pier["posts"][0]["body"]["kind"], pier["posts"][0]["body"]["name"]), (200, "piers", REPO))
        self.assertEqual(self.offsets()["piers"], {REPO: pier["posts"][0]["body"]["dx"]})
        self.assertTrue(guest["labels"], guest)
        self.assertFalse(any("Assign" in (label or "") for label in guest["labels"]), guest)

    def test_chromium_builds_by_real_keys_an_upgrade_a_new_pier_row_whose_cancelled_passkey_leaves_it_waiting_and_a_workbench_that_opens_the_start_dialog(self):
        steps = [
            *through("upgrade", f"repo:{REPO}", "Upgrade commit", probe(POSTED, PATH="/api/gates", COUNT=1)),
            *through("pier", f"repo:{REPO}", "New pier", probe(FIELD)),
            step("pier-typed", probe(TYPED), type=FRESH),
            step("pier-built", probe(BUILT, PATH=harbour_steer.PIER_ROUTE, SITE=f"repo:{FRESH}"), keys=["Enter"]),
            *through("bench", f"repo:{REPO}", "New workbench", probe(BENCH)),
        ]
        results = self.results("build", steps)
        upgrade, typed, built, bench = results[2], results[6], results[7], results[10]
        (signed,) = upgrade["posts"]
        argv = signed["body"]["items"][0]["argv"]
        self.assertEqual((signed["status"], argv[:2], argv[3].endswith(f"/repos/{REPO}"), argv[4:8]), (202, ["rule", "set"], True, ["--branch", "main", "--action", "commit"]), signed)
        self.assertEqual(argv[-1], results[1]["label"].split("→")[-1].strip())
        self.assertEqual(self.jobs("gate"), [argv])
        self.assertEqual(typed["value"], FRESH)
        (added,) = built["posts"]
        task = added["answer"]["task"]
        rows = read_register(self.council / REGISTER)
        holders = [one for one, row in rows.items() if row.get("title") == harbour_steer.command_of(FRESH) and row.get("status") not in ("done", "stopped")]
        self.assertEqual((added["status"], added["body"], holders), (201, {"repo": FRESH}, [task]), added)
        self.assertEqual((built["building"], built["drag"]), (True, None), built)
        self.assertEqual([(item["kind"], item["id"], item["verb"], item["sha256"]) for item in built["asked"]], [("operator", task, "approve", digest(harbour_steer.command_of(FRESH)))])
        self.assertTrue(built["cancelled"], built)
        self.assertEqual((built["approved"], rows[task]["status"]), (0, "queued"))
        self.assertEqual([path for path in bench["paths"] if path in ("/api/queue", "/api/gates", harbour_steer.PIER_ROUTE)], ["/api/gates", harbour_steer.PIER_ROUTE])
        self.assertEqual(self.jobs("queue"), [])
        self.assertEqual(bench["title"], "New workbench")
        self.assertFalse(any("not sent" in line for line in bench["toasts"]), bench)
        self.assertFalse(any(path.startswith("/api/agent-start") for path in bench["paths"]), bench)
        self.assertTrue(bench["reason"] or bench["tasks"], bench)


class TestHarbourQueueTwins(SteerCase):
    lens = None

    def setUp(self):
        super().setUp()
        self.home = self.outside / "home"
        config = self.home / ".claude" / "agents-council" / "config.json"
        config.parent.mkdir(parents=True)
        config.write_text((REPO_ROOT / "skills" / "kvb-org-organize" / "config.default.json").read_text(encoding="utf-8"), encoding="utf-8")
        now = time.time()
        entry = {"kind": "test", "task": "work/alpha", "need_gb": 0, "hotfix": None, "workdir": "/w1", "session": "s1", "name": "s1", "pid": os.getpid(), "pid_start": start_time(os.getpid()),
                 "child": None, "child_start": None, "status": "waiting", "granted": None, "cmd": "true"}
        self.write_council({"queue.json": {"seq": 3, "entries": [{**entry, "id": f"q-{n}", "seq": n - 11, "enqueued": now - 100 + n} for n in (12, 13, 14)]}})
        shape = next(row for row in ROWS if row["status"] == "waiting")
        rows = [{**shape, "id": f"q-{n}", "position": n - 11, "class": "feature", "override": False, "barrier": False} for n in (12, 13, 14)]
        script = queue_fake.fake_queue(self.state.parent / "fake-skills", queue_fake.FAKE_QUEUE, rows)
        (script.parent / "learned.json").write_text(json.dumps(queue_fake.LEARNED), encoding="utf-8")
        (script.parent / "priority.json").write_text("[]", encoding="utf-8")
        self.httpd.hub.queue_order.script = script

    def run_queue(self) -> None:
        trust = ["--approvers", str(self.approvers), "--replay", str(self.replay / "runner.json"), "--state", str(self.state)]
        flags = ["--queue", str(QUEUE), "--council", str(self.council), "--rasci", str(REPO_ROOT / "skills" / "kvb-org-rasci" / "scripts" / "rasci.py")]
        command = [sys.executable, str(RUNNER_ONCE), str(self.masking), "--port", str(self.port), "--interval", "0.1", *trust, *flags, "--once"]
        done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "HOME": str(self.home)})
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_chromium_signs_the_harbours_hold_and_step_as_row_modes_barrier_and_drag_and_the_real_queue_takes_them(self):
        steps = [
            *through("hold", "job:q-13", "Lower a boom", probe(POSTED, PATH="/api/queue", COUNT=1)),
            *through("step", "job:q-14", "One slot earlier", probe(POSTED, PATH="/api/queue", COUNT=2)),
            step("row", probe(ROW)),
        ]
        results = self.results("twins", steps)
        harbour, row = results[5]["posts"], results[6]["posts"][2:]
        self.assertEqual([post["status"] for post in harbour + row], [202] * 4)
        self.assertEqual([post["body"]["items"] for post in harbour], [post["body"]["items"] for post in row])
        self.assertEqual([post["body"]["items"][0]["argv"] for post in harbour], [["barrier", "q-13"], ["move", "q-14", "--before", "q-13"]])
        self.run_queue()
        self.assertEqual([job["status"] for job in self.httpd.hub.jobs.listed()], ["done"] * 4)
        entries = {entry["id"]: entry for entry in json.loads((self.council / "queue.json").read_text(encoding="utf-8"))["entries"]}
        self.assertIn("barrier", entries["q-13"])
        self.assertEqual(entries["q-14"]["moved"]["before"], "q-13")
        self.assertNotIn("barrier", entries["q-12"])

    def test_chromium_signs_the_lever_entry_its_pull_and_row_modes_pause_button_as_one_item_and_the_real_queue_pauses(self):
        steps = [
            *through("lever", "queue:railway", "Pull the lever", probe(POSTED, PATH="/api/queue", COUNT=1)),
            step("pull", probe(PULLED, COUNT=2)),
            step("row-pause", probe(ROW_PAUSE, COUNT=3)),
        ]
        results = self.results("lever", steps)
        posts = results[4]["posts"]
        self.assertEqual([post["status"] for post in posts], [202] * 3)
        self.assertEqual([post["body"]["items"] for post in posts], [[{"kind": "queue", "argv": ["pause"]}]] * 3)
        self.assertEqual((results[4]["label"], results[4]["glyphOnly"]), ("Pause", True))
        self.run_queue()
        self.assertEqual([job["status"] for job in self.httpd.hub.jobs.listed()], ["done"] * 3)
        held = json.loads((self.council / "queue.json").read_text(encoding="utf-8"))["pause"]
        self.assertEqual((held["by"], "until" in held), ("Operator", False))


if __name__ == "__main__":
    unittest.main()
