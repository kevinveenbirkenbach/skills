from __future__ import annotations

import array
import base64
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from firefox_kit import firefox_fault
from hub_case import HubCase
from hub_engines import wav_bytes
from hub_support import ASK, NAV, PAGE, iso
from kvb_orchestrator.register import AGENT_ORDER


def nav_table(name: str) -> list[list[str]]:
    """Args:
        name: a one-line JSON array constant of nav.js, such as TABS, VIEWS or TASK_VIEWS.

    Returns:
        Its [id, label] rows in the order the navigation draws them.
    """
    return json.loads(re.search(rf"const {name} = (\[.*?\]);\n", NAV.read_text(encoding="utf-8")).group(1))


def land_orders(case: HubCase) -> None:
    """Args:
        case: a hub test whose FakeScripts stand in for rasci.py; from now on its `rasci.py agents order` run also
            writes the order into the council the way rasci.py does, so the state the page loads right after shows it
            signed.
    """
    run = case.scripts.run

    def landing(script: str, args: list[str]) -> dict:
        if args[:2] == ["agents", "order"]:
            (case.council / AGENT_ORDER).write_text(json.dumps({"agents": args[2].split(",")}), encoding="utf-8")
        return run(script, args)

    case.scripts.run = landing


OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "orchestrator-phase4-shots")))
WIDTHS = ((1920, 1080), (1366, 768), (390, 844))
SHIPPED = [{"path": "app.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -1 +1,2 @@\n x = 1\n+y = 2\n", "note": ""}]
NAV_TABS = nav_table("TABS")
NAV_VIEWS = nav_table("VIEWS")
NAV_TASK_VIEWS = nav_table("TASK_VIEWS")
VIEWS = tuple(view for view, _ in NAV_VIEWS)
TASK_VIEWS = ("list", "board", "rasci", "gantt", "burn", "3d")
SCREENS = ["home", "stream", "tasks/operator", "tasks/match", "rules", "radio", *(f"{tab}/{view}" for tab in ("agents", "artifacts") for view in VIEWS), "agents/hierarchy", *(f"tasks/{view}" for view in TASK_VIEWS), "resources"]
SUBS: list[str] = []
TABS = [label for _, label in NAV_TABS]
FRESH = """() => {
  if (window.origin !== "null" && location.protocol === "http:" && !location.search.includes("keep-typed")) {
    localStorage.removeItem("kvb-orchestrator.drafts");
  }
}"""
HELPERS = """
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const until = async (check, ms) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      const found = check();
      if (found) {
        return found;
      }
      await sleep(200);
    }
    return null;
  };
  const all = (selector, root) => [...(root || document).querySelectorAll(selector)];
  const untilPaged = async (check, ms) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      const found = check();
      if (found) {
        return found;
      }
      const turns = all('#main .leaf-pager .leaf-pager-turn:not(:disabled)');
      const next = turns.find((node) => node.getAttribute("aria-label") === "Next page");
      const back = all('#main .leaf-pager .leaf-pager-turn[aria-label="Previous page"]:not(:disabled)');
      (next || back[0] || {click: () => null}).click();
      if (!next) {
        for (let left = 50; left > 0 && all('#main .leaf-pager .leaf-pager-turn[aria-label="Previous page"]:not(:disabled)').length; left -= 1) {
          all('#main .leaf-pager .leaf-pager-turn[aria-label="Previous page"]:not(:disabled)')[0].click();
        }
      }
      await sleep(200);
    }
    return null;
  };
  const inboxTurn = (label) => document.querySelector(`#main .leaf-pager[data-pager="tasks/operator"] .leaf-pager-turn[aria-label="${label}"]:not(:disabled)`);
  const inboxShown = async (find, ms) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      const row = find();
      if (row && !row.hidden) {
        return row;
      }
      const first = row && row.parentElement.querySelector(":scope > li:not([hidden])");
      const turn = first && inboxTurn(Number(row.dataset.index) > Number(first.dataset.index) ? "Next page" : "Previous page");
      if (turn) {
        turn.click();
      }
      await sleep(200);
    }
    return null;
  };
  const pagedAll = async (read) => {
    const found = new Map();
    const take = () => read().forEach((item) => found.set(JSON.stringify(item), item));
    const turn = (key, label) => document.querySelector(`#main .leaf-pager[data-pager="${CSS.escape(key)}"] .leaf-pager-turn[aria-label="${label}"]:not(:disabled)`);
    const keys = () => new Set(all("#main .leaf-pager[data-pager]").map((node) => node.dataset.pager));
    const rewind = async (key) => {
      for (let left = 50; left > 0 && turn(key, "Previous page"); left -= 1) {
        turn(key, "Previous page").click();
        await sleep(60);
      }
    };
    for (const key of keys()) {
      await rewind(key);
    }
    take();
    for (const key of keys()) {
      for (let left = 50; left > 0 && turn(key, "Next page"); left -= 1) {
        turn(key, "Next page").click();
        await sleep(120);
        take();
      }
      await rewind(key);
    }
    return [...found.values()];
  };
  const untilAsync = async (check, ms) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      const found = await check();
      if (found) {
        return found;
      }
      await sleep(200);
    }
    return null;
  };
  const boardTurn = (prefix, label) => document.querySelector(`#main .leaf-pager[data-pager^="${prefix}"] .leaf-pager-turn[aria-label="${label}"]:not(:disabled)`);
  const laneTurn = (label) => boardTurn("board-lanes:", label);
  const boardPages = async (read) => {
    const rewind = async (prefix) => {
      for (let left = 30; left > 0 && boardTurn(prefix, "Previous page"); left -= 1) {
        boardTurn(prefix, "Previous page").click();
        await sleep(80);
      }
    };
    const cellKeys = () => all('#main .leaf-pager[data-pager^="board:"]').map((node) => node.dataset.pager);
    const cells = async () => {
      const back = cellKeys().filter((key) => boardTurn(key, "Previous page"));
      for (const key of back) {
        await rewind(key);
      }
      await sleep(back.length ? 400 : 0);
      const reads = [read()];
      for (const key of cellKeys()) {
        for (let left = 30; left > 0 && boardTurn(key, "Next page"); left -= 1) {
          boardTurn(key, "Next page").click();
          await sleep(400);
          reads.push(read());
        }
        await rewind(key);
      }
      return reads;
    };
    await rewind("board-lanes:");
    const pages = await cells();
    for (let left = 30; left > 0 && laneTurn("Next page"); left -= 1) {
      laneTurn("Next page").click();
      await sleep(400);
      pages.push(...(await cells()));
    }
    await rewind("board-lanes:");
    return pages;
  };
  const boardTasks = async () => [...new Set((await boardPages(() => all("#main .kanban-card").map((node) => node.dataset.task))).flat())].sort();
  const text = (node) => (node ? node.textContent.trim() : null);
  const name = (node) => (node ? node.getAttribute("aria-label") || text(node) : null);
  const wholeEntry = async (row) => {
    if (!row || row.dataset.row === undefined) {
      return row || null;
    }
    const key = row.dataset.row;
    const whole = () => all("#main [data-row]").find((node) => node.dataset.row === key && (node.matches(".row-card, .row-pane") || node.querySelector(":scope > .row-whole"))) || null;
    if (!whole()) {
      const line = all("#main [data-row]").find((node) => node.dataset.row === key);
      (line.querySelector(":scope > .row-head") || line).click();
    }
    return until(whole, 5000);
  };
  const rowHint = (row) => row.dataset.hint || row.getAttribute("title") || row.dataset.fullTitle || "";
  const rowBlocked = (row) => {
    const part = row ? row.querySelector(":scope > .row-head > .row-kind, :scope > .msg-meta") : null;
    return part ? part.getAttribute("data-tip") || "" : "";
  };
  const rowView = async (view) => {
    const button = await until(() => document.querySelector(`#page-tools .row-switch [data-view="${view}"]`), 8000);
    if (button && button.getAttribute("aria-pressed") !== "true") {
      button.click();
    }
    return until(() => document.querySelector(`#main .rows-box[data-view="${view}"]`), 8000);
  };
  const streamShowsAll = async () => {
    const chip = await until(() => all("#main .chip").find((node) => text(node) === "only waiting"), 8000);
    if (chip && chip.getAttribute("aria-pressed") === "true") {
      chip.click();
      await sleep(1500);
    }
  };
  const toolbarRows = (bar = document.querySelector('#main [role="toolbar"][aria-label="Tasks"]')) => {
    const boxes = bar ? [...bar.children].filter((node) => node.getClientRects().length).map((node) => node.getBoundingClientRect()).sort((a, b) => a.top - b.top) : [];
    let [rows, bottom] = [0, -Infinity];
    for (const box of boxes) {
      if (box.top >= bottom - 1) {
        rows += 1;
        bottom = box.bottom;
      } else {
        bottom = Math.max(bottom, box.bottom);
      }
    }
    return rows;
  };
  const pressKey = async (key) => {
    document.body.dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true, cancelable: true}));
    await sleep(60);
  };
  const cursorTo = async (ref) => {
    const row = () => document.querySelector(`#main .inbox-list > li[data-ref="${ref}"]`);
    const cursor = () => document.querySelector("#main .inbox-list > li.cursor");
    for (let steps = 0; steps < 50 && row() && cursor() !== row(); steps += 1) {
      await pressKey(Number(row().dataset.index) > Number(cursor() ? cursor().dataset.index : -1) ? "j" : "k");
    }
    return Boolean(row() && cursor() === row());
  };
  const selectRow = async (ref) => {
    await cursorTo(ref);
    await pressKey("x");
    await sleep(200);
  };
  const taskLayout = () => all("#main .graph.tasks > *").map((node) => (node.matches('[role="toolbar"]') ? "toolbar" : node.matches('[aria-label="Task filters"]') ? "chips" : "body"));
  const openTaskMenu = async (id, cat = "") => {
    const menu = await until(() => document.getElementById(id), 8000);
    if (menu && !menu.open) {
      menu.querySelector(":scope > summary").click();
      await sleep(150);
    }
    const tab = menu && cat ? await until(() => menu.querySelector(`.funnel-cat[data-cat="${cat}"]`), 4000) : null;
    if (tab && tab.getAttribute("aria-selected") !== "true") {
      tab.click();
      await until(() => menu.querySelector(`.funnel-pane[data-cat="${cat}"]:not([data-idle])`), 4000);
    }
    return menu;
  };
  const unfiltered = async () => {
    await ViewStore.set("filter.query", "");
    await sleep(300);
  };
  const withMenusOpen = (node, read) => {
    const opened = [];
    for (let menu = node ? node.closest("details") : null; menu; menu = menu.parentElement ? menu.parentElement.closest("details") : null) {
      if (!menu.open) {
        menu.open = true;
        opened.push(menu);
      }
    }
    const found = read();
    opened.forEach((menu) => {
      menu.open = false;
    });
    return found;
  };
  const screenShown = async (ms) => {
    const shown = await until(() => {
      if (typeof Nav !== "object") {
        return false;
      }
      const route = Nav.route(location.hash);
      const leaf = `${route.screen}/${route.view}`;
      const panels = [leaf, ...(typeof Panels === "object" ? Panels.registered().filter((entry) => entry.kind === Panels.PANEL && entry.origin === `#${leaf}`).map((entry) => entry.id) : [])];
      const view = !route.view || Boolean(document.querySelector(route.screen === "rules" ? `#controls-${route.view.split("/").join("-")}:not([hidden])` : leaf === "resources/overview" ? "#main .res-panels" : panels.map((id) => `#main [data-panel="${id}"]`).join(", ")));
      return document.getElementById("main").getAttribute("aria-labelledby") === `tab-${route.screen}` && view;
    }, ms);
    await sleep(0).then(() => until(() => !document.activeViewTransition, 4000));
    return Boolean(shown);
  };
  const controlsTab = async (id) => {
    const leaf = await until(() => typeof Nav === "object" && Nav.leafOf("rules", id), 8000);
    const parts = leaf ? leaf.split("/") : [];
    for (let depth = 1; depth <= parts.length; depth += 1) {
      const button = await until(() => document.getElementById(`sub-rules-${parts.slice(0, depth).join("-")}`), 8000);
      if (!button) {
        return null;
      }
      button.click();
      await sleep(depth < parts.length ? 50 : 0);
    }
    return leaf ? until(() => document.querySelector(`#controls-${parts.join("-")}:not([hidden])`), 8000) : null;
  };
  const QUEUE_PAGE = "#main .tasks-body > .queue-tab";
  const queuePage = async () => {
    if (location.hash !== "#tasks/queue") {
      location.hash = "#tasks/queue";
    }
    return until(() => document.querySelector(QUEUE_PAGE), 8000);
  };
  const shownTab = () => (typeof Nav === "object" ? Nav.tabOf(Nav.route(location.hash, 0).screen) : "");
  const flyoutViews = (tab) => all(`#flyout-${tab || shownTab()} button[data-sub-view]`);
  const pickView = async (tab, id) => {
    const button = await until(() => document.getElementById(`sub-${tab}-${id}`), 8000);
    if (button) {
      button.click();
      await sleep(300);
    }
    return button;
  };
  const radioPage = async () => {
    if (location.hash !== "#radio") {
      location.hash = "#radio";
    }
    return until(() => document.querySelector("#main .radio-page"), 8000);
  };
  const radioDevice = async () => {
    await radioPage();
    const menu = await until(() => document.querySelector("#page-tools details.radio-device-menu"), 8000);
    if (menu && !menu.open) {
      menu.querySelector(":scope > summary").click();
      await sleep(150);
    }
    return menu ? menu.querySelector(".radio-device-box") : null;
  };
  const beatsAtRest = () => document.getAnimations().filter((motion) => motion.animationName === "lub-dub-glow").forEach((motion) => {
    motion.pause();
    motion.currentTime = 0;
  });
"""
OVERLAP = """
  const shown = (node) => node.getClientRects().length > 0 && node.getBoundingClientRect().width > 0;
  const words = (label) => [...label.childNodes].filter((node) => node.nodeType === 3).map((node) => node.textContent).join("").trim();
  const called = (node) => node.getAttribute("aria-label") || (node.closest("label") ? words(node.closest("label")) : "") || text(node) || node.type;
  const clashes = (root) => {
    const boxes = all("input, select, textarea, button", root).filter(shown).map((node) => ({node, box: node.getBoundingClientRect()}));
    const found = [];
    boxes.forEach((a, index) => boxes.slice(index + 1).forEach((b) => {
      const x = Math.min(a.box.right, b.box.right) - Math.max(a.box.left, b.box.left);
      const y = Math.min(a.box.bottom, b.box.bottom) - Math.max(a.box.top, b.box.top);
      if (x > 0.5 && y > 0.5) {
        found.push(`${called(a.node)} × ${called(b.node)}`);
      }
    }));
    const framed = (node) => (getComputedStyle(node).display === "contents" ? framed(node.parentElement) : node);
    const outside = boxes.filter(({box}) => box.right > framed(root).getBoundingClientRect().right + 0.5).map(({node}) => called(node));
    return {found, outside};
  };
"""
FITS = "tall: document.documentElement.scrollHeight > window.innerHeight, wide: document.documentElement.scrollWidth > window.innerWidth + 1"
GRAPH_HOOK = """() => {
  let made = null;
  Object.defineProperty(window, "ForceGraph3D", {
    configurable: true,
    get: () => made && ((options) => {
      const graph = made(options);
      window.e2eGraphs = [...(window.e2eGraphs || []), graph];
      return graph;
    }),
    set: (value) => {
      made = value;
    },
  });
}"""


def tone(seconds: int, rate: int) -> bytes:
    frames = array.array("h", (int(6000 * math.sin(2 * math.pi * 440 * n / rate)) for n in range(seconds * rate)))
    return wav_bytes(1, 2, rate, frames.tobytes())


UNLABELLED = """
  const unlabelled = (root, skip) => all("svg.bi", root).filter((svg) => !svg.closest(".sprite") && !(skip && skip.contains(svg))).map((svg) => svg.parentElement).filter((owner) => !owner.closest('[aria-hidden="true"]') && !text(owner) && !((owner.getAttribute("title") || owner.getAttribute("data-tip")) && owner.getAttribute("aria-label"))).map((owner) => owner.outerHTML.slice(0, 160));
"""
LABELS = UNLABELLED + """
  const wide = () => document.documentElement.scrollWidth > window.innerWidth + 1;
  const rowOf = (words) => all("#main .inbox-list > li").find((li) => li.textContent.includes(words));
  const askOf = (command) => all("#main .inbox-list > li.k-ask").find((li) => text(li.querySelector(".command code")) === command);
  const press = (root, label) => all("button", root).find((button) => name(button) === label).click();
  const out = () => document.querySelector("#main .console .console-out");
  const atEnd = () => out().scrollTop + out().clientHeight >= out().scrollHeight - 12;
  const line = () => text(document.querySelector("#main .console .console-status"));
"""
CHOICE_CHANNELS = ["post", "call", "newsletter", "broadcast", "pan-pan", "security", "mayday"]


def labelled(probe: dict) -> dict:
    return {key: probe[key] for key in ("unlabelled", "broken")}


class OrchestratorE2ECase(HubCase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.seed()

    def request(self, title: str, notes: str) -> str:
        """Returns:
            The id of a review requested with SHIPPED as its diff, which the
            page draws and recomputes the digest its grant signs from (239).
        """
        result = self.tool("review_request", {**self.arguments(title, notes, self.page("bundle.html", PAGE)), "diff": SHIPPED})
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def seed(self) -> None:
        now = time.time()
        self.root = self.write_tree()
        feature = f"{self.root}/worktrees/github.com/me/demo/feature"
        self.claim("s1", "Skills session")
        self.write_council({
            "work/s2/claim.json": {"office": "work/s2", "session": "s2", "runtime": "claude", "name": "Stage", "since": iso(now - 7200), "beat": now - 2000, "work": "x"},
            "chair/claim.json": {"office": "chair", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 7200), "beat": now, "work": "allocate"},
            "identity/oidc/claim.json": {"office": "identity/oidc", "session": "s2", "runtime": "claude", "name": "Stage", "since": iso(now - 7200), "beat": now - 2000, "work": "oidc line"},
            "rasci.json": {
                "work/stage": {"title": "Stage line", "status": "running", "worker": "Stage (this session)", "roles": {"Stage (this session)": "RA"}},
                "work/feature": {
                    "title": "Show the merge flow in the hub", "status": "running", "worker": "Skills session", "objective": "The operator sees where a branch flows", "workdir": feature, "prio": 1,
                    "roles": {"Skills session": "RA", "Operator": "C", "Docs": "I"}, "key_results": [{"text": "Flow in the tree", "met": True}, {"text": "Flow in Tasks", "met": False}],
                    "estimates": {"Skills": {"value": 8, "complexity": 3, "at": iso(now - 600)}},
                },
                "work/docs": {"title": "Update the README", "status": "blocked", "worker": "Docs", "branch": "main", "roles": {"Docs": "R", "Maintainer": "A", "Skills": "S"}, "estimates": {"Docs": {"value": 3, "complexity": 2}}},
                "work/old": {"title": "Old line", "status": "done", "worker": "Stage", "end": iso(now - 86400), "roles": {"Stage": "RA"}},
                "operator/push": {"title": "git push", "workdir": "/repo", "status": "done", "roles": {"Operator": "R"}},
            },
            "queue.json": {"seq": 3, "entries": [{"id": "gate-3", "kind": "gate", "task": "work/feature", "workdir": feature, "session": "s1", "name": "Skills", "status": "waiting", "enqueued": now - 120, "cmd": "make test"}]},
            "radio-silence.json": {"since": now - 60, "until": now + 3600, "by": "Docs", "text": "disk full"},
            "news.jsonl": self.jsonl([
                {"ts": now - 600, "from": "Skills", "to": ["Stage"], "text": "rebase please", "class": "post", "v": 2},
                {"ts": now - 500, "from": "Stage", "to": ["Skills"], "text": "gate red", "class": "call", "v": 2},
                {"ts": now - 400, "from": "Maintainer", "to": [], "text": "main is green", "class": "newsletter", "v": 2},
                {"ts": now - 300, "from": "Maintainer", "to": [], "text": "rotate keys", "class": "security", "v": 2},
                {"ts": now - 60, "from": "Docs", "to": [], "text": "MAYDAY disk full", "class": "mayday", "v": 2},
            ]),
        })
        self.subagents(now)
        self.request("feat: orchestrator", "")
        self.create_ask({**ASK, "timeout": 3600})
        self.base = f"http://{self.host}/"

    def subagents(self, now: float) -> None:
        def line(ts: float) -> dict:
            return {"type": "user", "sessionId": "s1", "timestamp": iso(ts), "message": {"role": "user", "content": "x"}}

        folder = self.projects / "-repo" / "s1" / "subagents"
        folder.mkdir(parents=True)
        (self.projects / "-repo" / "s1.jsonl").write_text(self.jsonl([line(now - 3600), line(now - 30)]), encoding="utf-8")
        for ident, finished in (("abc", True), ("def", False)):
            (folder / f"agent-{ident}.meta.json").write_text(json.dumps({"agentType": "Explore", "description": f"look {ident}", "spawnDepth": 1, "finished": finished}), encoding="utf-8")
            (folder / f"agent-{ident}.jsonl").write_text(self.jsonl([line(now - 1800), line(now - 60)]), encoding="utf-8")

    def drive(self, steps: list[dict], authenticator: dict | None, driver: str = "cdp.mjs", binary: str = os.environ.get("CHROMIUM", "chromium"), init: str | None = None) -> dict:
        if driver == "bidi.mjs" and (fault := firefox_fault(binary)):
            self.skipTest(fault)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump({"steps": steps, "authenticator": authenticator, "init": f"() => {{ ({FRESH})(); ({'() => null' if init is None else init})(); }}"}, handle)
        self.addCleanup(os.unlink, handle.name)
        others = threading.enumerate()
        done = subprocess.run(["node", str(HERE / driver), binary, handle.name], capture_output=True, text=True, timeout=900, check=False)
        # Exception: server_close() leaves the hub's daemon answers running; one the closed browser left writes into the folder the clean-up removes.
        for answer in (thread for thread in threading.enumerate() if thread not in others and "process_request_thread" in thread.name):
            answer.join(60)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        return json.loads(done.stdout)

    def beside(self, work: Callable[[], None]) -> None:
        stop = threading.Event()

        def loop() -> None:
            while not stop.wait(0.2):
                work()

        thread = threading.Thread(target=loop, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        self.addCleanup(stop.set)

    def shot(self, name: str) -> str:
        return str(OUT / f"chromium-{name}.png")

    def authenticator(self) -> dict:
        signer = self.pin()
        private = "".join(line for line in signer.pem.read_text(encoding="utf-8").splitlines() if not line.startswith("-----"))
        return {"credentialId": base64.b64encode(signer.raw_id).decode(), "privateKey": private, "rpId": "localhost"}

    def speaks(self, cues: tuple[str, ...]) -> None:
        hub = self.httpd.hub
        spoken = tone(6, 8000)

        def synthesize(body: bytes, admit: Callable[[str], None]) -> bytes:
            word = json.loads(body)["text"]
            if word in cues:
                row = {"ts": time.time(), "from": "Stage", "to": [], "text": f"Disk almost full ({word})\nsecond line", "class": "security", "v": 2}
                with (self.council / "news.jsonl").open("a", encoding="utf-8") as handle:
                    handle.write(self.jsonl([row]))
            return spoken

        patch = mock.patch.object(hub.speech, "synthesize", synthesize)
        patch.start()
        self.addCleanup(patch.stop)
