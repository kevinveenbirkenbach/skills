from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_workbench_w4_e2e as w4
from hub_case import HubCase
from kvb_orchestrator.mastercleanup import PLAN, REQUEST

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-198-shots")))


def entry(item_id: str, risk: str, signed: bool) -> dict:
    return {"id": item_id, "area": "cache", "name": f"item-{risk}", "risk": risk, "owner": "kvb-cleanup", "breaks": "the cache", "signed": signed, "fingerprint": item_id[0] * 64,
            "command": ["true"], "cwd": "/", "size_bytes": 2048, "operator": False, "earliest": None}


ITEMS = [entry("a" * 16, "low", True), entry("b" * 16, "medium", True), entry("c" * 16, "high", True)]
PROBE = """(async () => {@HELPERS@
  const button = await until(() => document.getElementById("master-open"), 8000);
  if (!button) {
    return {error: "no master icon"};
  }
  button.click();
  const box = (risk) => document.querySelector(`.master-item[data-risk="${risk}"] input[type=checkbox]`);
  if (!(await until(() => box("high"), 8000))) {
    return {error: "no master sheet"};
  }
  const ticked = ["low", "medium", "high"].map((risk) => box(risk).checked);
  const level = button.dataset.level;
  box("high").click();
  const red = button.dataset.level;
  box("high").click();
  navigator.credentials.get = () => Promise.reject(new DOMException("The operator canceled.", "NotAllowedError"));
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (["/api/sign", "/api/master"].includes(String(path))) {
      posted.push([String(path), JSON.parse(init.body).items.map((item) => item.kind || "pick")]);
    }
    return send(path, init);
  };
  const apply = [...document.querySelectorAll("#sheet button")].find((node) => node.textContent.trim() === "Apply");
  apply.click();
  await until(() => posted.length, 5000);
  await sleep(800);
  return {ticked, level, red, posted, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
LOOK_PROBE = """(async () => {@HELPERS@
  const button = await until(() => document.getElementById("master-open"), 8000);
  if (!button || !(await until(() => button.dataset.level === "@LEVEL@", 8000))) {
    return {error: "no @LEVEL@ master icon", level: button && button.dataset.level};
  }
  const paint = (color) => {
    const swatch = document.createElement("span");
    swatch.style.color = color;
    document.body.append(swatch);
    const found = getComputedStyle(swatch).color;
    swatch.remove();
    return found;
  };
  const red = button.style.getPropertyValue("--master-red").trim();
  const style = getComputedStyle(button);
  const frames = [...document.styleSheets].flatMap((sheet) => [...sheet.cssRules]).filter((rule) => rule instanceof CSSKeyframesRule && rule.name === style.animationName);
  return {
    color: style.color, settings: getComputedStyle(document.getElementById("settings-open")).color,
    orange: paint("var(--warn)"), mixed: paint(`color-mix(in srgb, var(--warn), var(--bad) ${red})`), red,
    animation: style.animationName, duration: style.animationDuration,
    frames: frames.flatMap((rule) => [...rule.cssRules].flatMap((frame) => [...frame.style])),
    ring: getComputedStyle(button, "::after").content, calm: document.documentElement.classList.contains("calm"), title: button.title,
  };
})()"""
LIMITS = {
    "cpu": {"lower": 70, "upper": 90, "stop": 95, "mayday": 99},
    "ram": {"lower": 70, "upper": 85, "stop": 92, "mayday": 97},
    "swap": {"lower": 20, "upper": 60, "stop": 85, "mayday": 90},
    "disk": {"lower": 70, "upper": 85, "stop": 95, "mayday": 98},
    "psi": {"lower": 1, "upper": 10, "stop": 30, "mayday": 60},
}
READINGS = {"neutral": (60, 70, 50), "relevant": (60, 87, 50), "danger": (60, 70, 87)}
PLANNING_PROBE = """(async () => {@HELPERS@
  const button = await until(() => document.getElementById("master-open"), 8000);
  if (!button) {
    return {error: "no master icon"};
  }
  button.click();
  const list = await until(() => document.querySelector("#sheet .master-list"), 8000);
  const plan = await until(() => document.querySelector('#sheet button[aria-label="Plan"]'), 8000);
  if (!list || !plan) {
    return {error: "no master sheet or no Plan button"};
  }
  plan.click();
  await sleep(0);
  const early = {text: list.textContent, spin: Boolean(list.querySelector(".master-planning .master-planner .wait-spin")), alert: Boolean(list.querySelector("[role=alert]")),
    planners: [...list.querySelectorAll(".master-planner")].map((node) => node.getAttribute("aria-label"))};
  const table = await until(() => list.querySelector(".master-table"), 25000);
  if (!table) {
    return {error: "no table after the plan", early, text: list.textContent};
  }
  const owners = [...table.querySelectorAll("tbody.master-owner")].map((group) => [group.dataset.owner, group.querySelector(".master-owner-head").textContent.trim()]);
  const rows = [...table.querySelectorAll("tr.master-item")].map((row) => [...row.children].map((cell) => cell.className));
  const anchors = [...document.querySelectorAll("#sheet nav.master-links a")];
  const gap = anchors.length === 2 ? anchors[1].getBoundingClientRect().left - anchors[0].getBoundingClientRect().right : null;
  return {early, owners, rows, links: anchors.map((link) => link.getAttribute("aria-label")), gap, spinAfter: Boolean(list.querySelector(".wait-spin")), text: list.textContent, apply: [...document.querySelectorAll("#sheet button")].find((node) => node.textContent.trim() === "Apply").disabled};
})()"""
FETCHES = """() => {
  window.e2eFetches = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    window.e2eFetches.push([String((init && init.method) || "GET").toUpperCase(), String(path)]);
    return send(path, init);
  };
}"""
OPEN_PROBE = """(async () => {@HELPERS@
  const button = await until(() => document.getElementById("master-open"), 8000);
  if (!button) {
    return {error: "no master icon"};
  }
  await sleep(500);
  const before = window.e2eFetches.length;
  button.click();
  const table = await until(() => document.querySelector("#sheet .master-list .master-table"), 8000);
  if (!table) {
    return {error: "no master table", text: text(document.getElementById("sheet"))};
  }
  await sleep(@WATCH@);
  const plan = document.querySelector('#sheet button[aria-label="Plan"]');
  const opened = window.e2eFetches.slice(before).filter(([, path]) => path.startsWith("/api/master"));
  const spin = Boolean(document.querySelector("#sheet .master-list .wait-spin"));
  if (!@CLICK@) {
    return {opened, spin, plan: plan ? {icon: plan.querySelector("use").getAttribute("href"), title: plan.title} : null};
  }
  const mark = window.e2eFetches.length;
  plan.click();
  const spun = Boolean(document.querySelector("#sheet .master-list .master-planning .wait-spin"));
  await until(() => window.e2eFetches.slice(mark).some(([method, path]) => method === "POST" && path === "/api/master/plan"), 5000);
  await sleep(300);
  return {opened, spin, spun, clicked: window.e2eFetches.slice(mark).filter(([, path]) => path.startsWith("/api/master"))};
})()"""
AGE_PROBE = """(async () => {@HELPERS@
  const button = await until(() => document.getElementById("master-open"), 8000);
  if (!button) {
    return {error: "no master icon"};
  }
  await sleep(500);
  const age = () => {
    const node = document.querySelector("#sheet .master-list .master-age");
    const time = node ? node.querySelector("time") : null;
    return time ? {text: text(time), ts: Number(time.dataset.ts), title: node.dataset.tip, oneLine: time.getClientRects().length === 1 && node.scrollWidth <= node.clientWidth + 1} : null;
  };
  const mark = window.e2eFetches.length;
  const opens = [];
  for (let round = 0; round < 2; round += 1) {
    button.click();
    opens.push(await until(() => document.querySelector("#sheet .master-list .master-table") && age(), 8000));
    const close = document.querySelector('#sheet:not([hidden]) .sheet-head button[aria-label="Close"]');
    if (close) {
      close.click();
    }
    await sleep(300);
  }
  const opened = window.e2eFetches.slice(mark).filter(([, path]) => path.startsWith("/api/master"));
  button.click();
  const plan = await until(() => document.querySelector('#sheet button[aria-label="Plan"]'), 8000);
  const before = await until(age, 8000);
  if (!plan || !before) {
    return {error: "no Plan button or no age", opens, text: text(document.getElementById("sheet"))};
  }
  const clickedAt = Date.now() / 1000;
  const clickMark = window.e2eFetches.length;
  plan.click();
  const fresh = await until(() => {
    const now = age();
    return now && now.ts !== before.ts ? now : null;
  }, 25000);
  return {opens, opened, before, fresh, clickedAt, clicked: window.e2eFetches.slice(clickMark).filter(([method, path]) => method === "POST" && path.startsWith("/api/master"))};
})()"""
OWNED = [
    {**entry("e" * 16, "low", False), "name": "uv", "size_bytes": 4096},
    {**entry("f" * 16, "medium", True), "area": "sudo", "name": "journal", "operator": True, "breaks": "old journal", "size_bytes": 1024},
    {**entry("g" * 16, "medium", True), "area": "pkgmgr", "name": "worktree:/r/.worktrees/done", "owner": "kvb-pkgmgr-gc", "breaks": "merged and clean", "size_bytes": 2048},
    {**entry("h" * 16, "high", True), "area": "volume", "name": "gone_data", "owner": "i8-cleanup", "breaks": "the volume's data", "size_bytes": 8192},
]
ICON_PROBE = """(async () => {@HELPERS@
  const button = await until(() => document.getElementById("master-open"), 8000);
  if (!button) {
    return {error: "no master icon"};
  }
  button.click();
  const table = await until(() => document.querySelector("#sheet .master-table"), 8000);
  if (!table) {
    return {error: "no master table"};
  }
  const sheet = document.getElementById("sheet");
  const head = (risk) => table.querySelector(`.master-riskhead[data-risk="${risk}"]`);
  const boxes = (risk) => [...table.querySelectorAll(`.master-item[data-risk="${risk}"] input[type=checkbox]`)].map((box) => box.checked);
  const bar = () => {
    const outer = sheet.querySelector(".master-bar").getBoundingClientRect().width;
    return {ratio: outer ? sheet.querySelector(".master-bar-fill").getBoundingClientRect().width / outer : null, number: sheet.querySelector(".master-total").textContent};
  };
  const group = (owner) => table.querySelector(`tbody.master-owner[data-owner="${owner}"]`);
  const fold = (owner) => ({rows: [...group(owner).querySelectorAll(".master-item")].map((row) => row.getClientRects().length > 0), expanded: group(owner).querySelector(".master-owner-toggle").getAttribute("aria-expanded")});
  const heads = ["low", "medium", "high"].map((risk) => ({risk, title: head(risk).title, label: head(risk).getAttribute("aria-label"), text: head(risk).textContent.trim(), pressed: head(risk).getAttribute("aria-pressed")}));
  const cells = [...table.querySelectorAll("tr.master-item .master-risk")].map((cell) => {
    const image = cell.querySelector("[role=img]");
    return {named: Boolean(image && image.getAttribute("aria-label")), dot: Boolean(cell.querySelector(".master-dot"))};
  });
  const sudo = table.querySelector(".master-sudo");
  const start = {medium: boxes("medium"), low: boxes("low"), bar: bar()};
  head("medium").focus();
  head("medium").click();
  const off = {medium: boxes("medium"), low: boxes("low"), bar: bar(), pressed: head("medium").getAttribute("aria-pressed"), focused: document.activeElement === head("medium")};
  head("medium").click();
  const on = {medium: boxes("medium"), bar: bar()};
  const toggle = group("kvb-pkgmgr-gc").querySelector(".master-owner-toggle");
  const folds = {start: fold("kvb-pkgmgr-gc"), high: fold("i8-cleanup")};
  toggle.click();
  folds.closed = fold("kvb-pkgmgr-gc");
  toggle.click();
  folds.reopened = fold("kvb-pkgmgr-gc");
  const apply = [...sheet.querySelectorAll("button")].find((node) => node.textContent.trim() === "Apply");
  const links = [...sheet.querySelectorAll(".master-links a")].map((link) => ({text: link.textContent.trim(), label: link.getAttribute("aria-label"), title: link.title, icon: Boolean(link.querySelector("svg")),
    sibling: link.closest(".actions") === apply.parentElement, row: Math.abs(link.getBoundingClientRect().top - apply.getBoundingClientRect().top) < 24}));
  return {heads, cells, start, off, on, folds, links, legend: sheet.textContent.includes("start ticked"),
    sudo: sudo ? {title: sudo.title, label: sudo.getAttribute("aria-label"), state: sudo.closest(".master-state").textContent.trim()} : null,
    wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMasterCleanup(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        self.base = f"http://{self.host}/"

    def test_chromium_the_ticks_leave_the_icon_alone_and_apply_asks_for_the_signature(self):
        OUT.mkdir(parents=True, exist_ok=True)
        (self.httpd.hub.master_spool.root / PLAN).write_text(json.dumps({"generated_at": 1.0, "items": ITEMS, "warnings": []}), encoding="utf-8")
        step = {"width": 1366, "height": 900, "url": f"{self.base}#tasks/match", "wait": 1500, "probe": PROBE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-master-cleanup.png")}
        data = self.drive([step], None, init=w4.GUARD)
        (OUT / "chromium-master-cleanup.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["ticked"], [True, True, False])
        self.assertEqual((found["level"], found["red"]), ("neutral", "neutral"))
        self.assertEqual(found["posted"], [["/api/sign", ["master", "master"]]])
        self.assertFalse(found["wide"], found)

    def open_sheet(self, click: bool) -> dict:
        """Args:
            click: whether the probe clicks the Plan button after the sheet opened.

        Returns:
            OPEN_PROBE's result over a stored plan an hour old, which a plan request would renew.
        """
        OUT.mkdir(parents=True, exist_ok=True)
        stored = self.httpd.hub.master_spool.root / PLAN
        stored.write_text(json.dumps({"generated_at": 1.0, "items": ITEMS, "warnings": []}), encoding="utf-8")
        old = time.time() - 3600
        os.utime(stored, (old, old))
        probe = OPEN_PROBE.replace("@HELPERS@", base.HELPERS).replace("@CLICK@", "true" if click else "false").replace("@WATCH@", "3000")
        step = {"width": 1366, "height": 900, "url": f"{self.base}#tasks/match", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-master-open-{'plan' if click else 'read'}.png")}
        data = self.drive([step], None, init=FETCHES)
        (OUT / f"chromium-master-open-{'plan' if click else 'read'}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def test_chromium_opening_the_sheet_only_gets_the_stored_plan_and_requests_no_plan(self):
        found = self.open_sheet(click=False)
        self.assertIn(["GET", "/api/master"], found["opened"], found)
        self.assertEqual({method for method, _ in found["opened"]}, {"GET"}, found)
        self.assertNotIn(["POST", "/api/master/plan"], found["opened"], found)
        self.assertFalse(found["spin"], found)
        self.assertFalse((self.httpd.hub.master_spool.root / REQUEST).exists())
        self.assertEqual(found["plan"]["icon"], "#bi-arrow-clockwise", found)
        self.assertTrue(found["plan"]["title"].startswith("Plan"), found)

    def test_chromium_the_plan_button_posts_the_plan_request_and_spins(self):
        found = self.open_sheet(click=True)
        self.assertNotIn(["POST", "/api/master/plan"], found["opened"], found)
        self.assertIn(["POST", "/api/master/plan"], found["clicked"], found)
        self.assertTrue(found["spun"], found)
        self.assertTrue((self.httpd.hub.master_spool.root / REQUEST).is_file())

    def test_chromium_opening_twice_runs_nothing_and_shows_the_plans_age_and_plan_runs_once_and_resets_it(self):
        OUT.mkdir(parents=True, exist_ok=True)
        spool = self.httpd.hub.master_spool
        stored = spool.root / PLAN
        stored.write_text(json.dumps({"generated_at": time.time() - 3 * 3600, "items": ITEMS, "warnings": []}), encoding="utf-8")
        old = time.time() - 3600
        os.utime(stored, (old, old))
        seen = []
        stop = threading.Event()

        def host() -> None:
            last = None
            while not stop.wait(0.2):
                request = spool.root / REQUEST
                stamp = request.stat().st_mtime_ns if request.is_file() else None
                if stamp is not None and stamp != last:
                    last = stamp
                    seen.append(time.time())
                    time.sleep(1)
                    stored.write_text(json.dumps({"generated_at": time.time(), "items": ITEMS, "warnings": []}), encoding="utf-8")

        threading.Thread(target=host, daemon=True).start()
        step = {"width": 1366, "height": 900, "url": f"{self.base}#tasks/match", "wait": 1500, "probe": AGE_PROBE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-master-age.png")}
        try:
            data = self.drive([step], None, init=FETCHES)
        finally:
            stop.set()
        (OUT / "chromium-master-age.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual([(entry or {}).get("text") for entry in found["opens"]], ["3 hours ago", "3 hours ago"], found)
        self.assertTrue(all(entry["oneLine"] and entry["title"] for entry in found["opens"]), found)
        self.assertEqual({method for method, _ in found["opened"]}, {"GET"}, found)
        self.assertEqual(found["before"]["text"], "3 hours ago", found)
        self.assertEqual(found["clicked"], [["POST", "/api/master/plan"]], found)
        self.assertIsNotNone(found["fresh"], found)
        self.assertEqual(found["fresh"]["text"], "just now", found)
        self.assertEqual(len(seen), 1, seen)
        self.assertGreaterEqual(seen[0], found["clickedAt"] - 1)

    def look(self, level: str) -> list[dict]:
        """Args:
            level: a key of READINGS; the hub's newest host sample then holds its disk, RAM and swap percent.

        Returns:
            LOOK_PROBE at 1366 and 390 px, then at 1366 px under prefers-reduced-motion, each with a screenshot.
        """
        disk, ram, swap = READINGS[level]
        self.write_council({"limits.json": LIMITS})
        folder = self.kept / "resources"
        folder.mkdir(exist_ok=True)
        row = {"t": time.time(), "disks": [{"mount": "/", "used": disk, "total": 100}], "ram": ram, "swap": swap, "cpu": 5.0}
        (folder / "samples.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
        probe = LOOK_PROBE.replace("@HELPERS@", base.HELPERS).replace("@LEVEL@", level)
        steps = [{"width": width, "height": height, "url": f"{self.base}?{level}-{width}-{index}#tasks/match", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-master-{level}-{width}.png"), **extra}
                 for index, (width, height, extra) in enumerate(((1366, 900, {}), (390, 844, {}), (1366, 900, {"media": [{"name": "prefers-reduced-motion", "value": "reduce"}]})))]
        data = self.drive(steps, None, init=w4.GUARD)
        (OUT / f"chromium-master-{level}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        for found in data["results"]:
            self.assertNotIn("error", found, found)
            self.assertEqual(found["ring"], "none", found)
        return data["results"]

    def test_chromium_neutral_looks_like_the_settings_button_without_ring_or_animation(self):
        OUT.mkdir(parents=True, exist_ok=True)
        for found in self.look("neutral"):
            self.assertEqual(found["color"], found["settings"], found)
            self.assertEqual(found["animation"], "none", found)
            self.assertIn("· click opens the master cleanup", found["title"])

    def test_chromium_relevant_is_orange_and_still(self):
        OUT.mkdir(parents=True, exist_ok=True)
        for found in self.look("relevant"):
            self.assertEqual(found["color"], found["orange"], found)
            self.assertNotEqual(found["color"], found["settings"], found)
            self.assertEqual(found["animation"], "none", found)
            self.assertEqual(found["title"], "RAM 87 % (upper 85 %) · click opens the master cleanup")

    def test_chromium_danger_mixes_orange_to_red_and_pulses_calmly_until_reduced_motion(self):
        OUT.mkdir(parents=True, exist_ok=True)
        wide, narrow, calm = self.look("danger")
        for found in (wide, narrow, calm):
            self.assertEqual((found["red"], found["color"]), ("40%", found["mixed"]), found)
            self.assertNotEqual(found["color"], found["orange"], found)
            self.assertEqual(found["title"], "Swap 87 % (stop 85 %) · click opens the master cleanup")
        for found in (wide, narrow):
            self.assertEqual((found["animation"], found["duration"], found["calm"]), ("master-pulse", "2.5s", False), found)
            self.assertEqual(set(found["frames"]), {"opacity"}, found)
        self.assertTrue(calm["calm"], calm)
        self.assertEqual(calm["animation"], "none", calm)

    def test_chromium_opening_without_a_plan_spins_until_the_host_plans_then_shows_the_grouped_table(self):
        OUT.mkdir(parents=True, exist_ok=True)
        spool = self.httpd.hub.master_spool
        plan = {"generated_at": 1.0, "warnings": [], "items": [*ITEMS, {"id": "d" * 16, "risk": "low", "fingerprint": "d" * 64}]}
        answered = threading.Event()

        def host() -> None:
            while not (spool.root / REQUEST).is_file() and not answered.wait(0.2):
                pass
            time.sleep(1)
            (spool.root / PLAN).write_text(json.dumps(plan), encoding="utf-8")

        threading.Thread(target=host, daemon=True).start()
        step = {"width": 1366, "height": 900, "url": f"{self.base}#tasks/match", "wait": 1500, "probe": PLANNING_PROBE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-master-planning.png")}
        try:
            data = self.drive([step], None, init=w4.GUARD)
        finally:
            answered.set()
        (OUT / "chromium-master-planning.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertTrue(found["early"]["spin"], found)
        self.assertEqual(found["early"]["planners"], ["The host plans"], found)
        self.assertNotIn("planning", found["early"]["text"].lower())
        self.assertFalse(found["early"]["alert"], found)
        self.assertEqual(found["owners"], [["kvb-cleanup", "kvb-cleanup · 3 items · 6.0 KiB"], ["", "– · 1 item · –"]])
        self.assertEqual({tuple(row) for row in found["rows"]}, {("master-tick", "master-risk", "master-name", "master-state", "master-size")})
        self.assertNotIn("null", found["text"])
        self.assertFalse(found["spinAfter"], found)
        self.assertEqual(found["links"], ["Branch delete sheet", "Queue cleanup schedule"])
        self.assertGreater(found["gap"], 0)
        self.assertFalse(found["apply"])

    def test_chromium_the_sheet_speaks_in_icons_toggles_risk_classes_collapses_owners_and_bars_the_ticked_size(self):
        OUT.mkdir(parents=True, exist_ok=True)
        (self.httpd.hub.master_spool.root / PLAN).write_text(json.dumps({"generated_at": 1.0, "items": OWNED, "warnings": []}), encoding="utf-8")
        probe = ICON_PROBE.replace("@HELPERS@", base.HELPERS)
        steps = [{"width": width, "height": height, "url": f"{self.base}?icons{width}#tasks/match", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-master-icons-{width}.png")} for width, height in ((1366, 900), (390, 844))]
        data = self.drive(steps, None, init=w4.GUARD)
        (OUT / "chromium-master-icons.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        wide, narrow = data["results"]
        for found in (wide, narrow):
            self.assertNotIn("error", found, found)
            self.assertFalse(found["legend"], found)
            self.assertEqual([(head["risk"], head["text"], head["pressed"]) for head in found["heads"]], [("low", "", "true"), ("medium", "", "true"), ("high", "", "false")], found)
            self.assertTrue(all(head["label"] and head["risk"].capitalize() in head["title"] and "ticked" in head["title"] for head in found["heads"]), found)
            self.assertEqual({(cell["named"], cell["dot"]) for cell in found["cells"]}, {(True, False)}, found)
            self.assertEqual((found["sudo"]["title"], found["sudo"]["label"], found["sudo"]["state"]), ("runs in your terminal (sudo)", "runs in your terminal (sudo)", "old journal"), found)
            self.assertEqual((found["start"]["medium"], found["off"]["medium"], found["on"]["medium"]), ([True, True], [False, False], [True, True]), found)
            self.assertEqual((found["off"]["low"], found["off"]["pressed"], found["off"]["focused"]), ([True], "false", True), found)
            self.assertAlmostEqual(found["start"]["bar"]["ratio"], 7168 / 15360, delta=0.03)
            self.assertAlmostEqual(found["off"]["bar"]["ratio"], 4096 / 15360, delta=0.03)
            self.assertEqual((found["start"]["bar"]["number"], found["on"]["bar"]["number"]), ("7.0 KiB", "7.0 KiB"), found)
            self.assertEqual(found["off"]["bar"]["number"], "4.0 KiB", found)
            self.assertEqual((found["folds"]["start"], found["folds"]["closed"], found["folds"]["reopened"]), ({"rows": [True], "expanded": "true"}, {"rows": [False], "expanded": "false"}, {"rows": [True], "expanded": "true"}), found)
            self.assertEqual(found["folds"]["high"], {"rows": [False], "expanded": "false"}, found)
            self.assertEqual([(link["text"], link["label"], link["icon"], link["sibling"]) for link in found["links"]], [("", "Branch delete sheet", True, True), ("", "Queue cleanup schedule", True, True)], found)
            self.assertTrue(all(link["title"].startswith(link["label"]) for link in found["links"]), found)
            self.assertFalse(found["wide"], found)
        self.assertTrue(all(link["row"] for link in wide["links"]), wide)


if __name__ == "__main__":
    unittest.main()
