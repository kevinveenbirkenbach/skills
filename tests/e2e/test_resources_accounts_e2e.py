from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_resources_view_e2e as res
import test_workbench_w4_e2e as w4
from hub_case import HubCase
from kvb_orchestrator import accounts, accountuse, calibration
from kvb_orchestrator.viewstore import VIEW

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-028-shots")))
EMAIL = "one@example.org"
KIT = """
  const box = () => document.querySelector("#main .res-accounts");
  const rows = () => all("#main .res-accounts tbody tr").map((row) => [row.dataset.account === "" ? "" : "account", all("td", row).map((cell) => text(cell))]);
  const sheet = () => document.getElementById("sheet");
  const button = (root, label) => all("button", root).find((node) => name(node) === label || text(node) === label);
  const wide = () => ({wide: document.documentElement.scrollWidth > innerWidth + 1});
  const cellIn = (row, field) => box().querySelector(`${row} [data-cell="${field}"]`);
  const enter = (node) => node.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true, cancelable: true}));
  const typeIn = async (row, field, values) => {
    if (!cellIn(row, field).hasAttribute("data-editing")) {
      cellIn(row, field).click();
    }
    const inputs = await until(() => cellIn(row, field) && all("input, select", cellIn(row, field)).length ? all("input, select", cellIn(row, field)) : null, 4000);
    values.forEach((value, index) => {
      inputs[index].value = value;
    });
    enter(inputs[0]);
    return Boolean(await until(() => !cellIn(row, field) || !cellIn(row, field).hasAttribute("data-editing"), 5000));
  };
"""
ADD = """(async () => {@HELPERS@@READ@@KIT@
  if (!(await until(() => box() && rows().length === 1, 15000))) {
    return {error: text(box()) || text(document.getElementById("main"))};
  }
  const before = rows();
  button(box(), "Add account").click();
  await until(() => cellIn("tr[data-draft]", "provider") && cellIn("tr[data-draft]", "provider").querySelector("input"), 4000);
  const renewalInputs = all('[aria-label*="Renewal"]', box()).length;
  const dialog = !sheet().hidden;
  await typeIn("tr[data-draft]", "provider", ["Anthropic"]);
  await typeIn("tr[data-draft]", "reset", ["4", "18:30"]);
  await typeIn("tr[data-draft]", "limit", ["1000"]);
  cellIn("tr[data-draft]", "autorenew").querySelector("button").click();
  await until(() => text(cellIn("tr[data-draft]", "autorenew")) === "yes", 4000);
  await typeIn("tr[data-draft]", "email", ["@EMAIL@"]);
  const added = Boolean(await until(() => !box().querySelector("tr[data-draft]") && rows().length === 2, 5000));
  const afterAdd = rows();
  const heads = all("#main .res-accounts thead th").map((cell) => text(cell));
  const row = "tr[data-account]:not([data-account=''])";
  cellIn(row, "limit").click();
  const limitInput = await until(() => cellIn(row, "limit").querySelector("input"), 4000);
  const prefilled = [text(cellIn(row, "provider")), cellIn(row, "email").childNodes[0].textContent, limitInput.value, text(cellIn(row, "autorenew"))];
  await typeIn(row, "limit", [""]);
  const edited = Boolean(await until(() => rows()[0] && rows()[0][1][10].startsWith("–"), 5000));
  const afterEdit = rows();
  await pickPanel("accounts", false);
  const off = {panels: panelsShown(), picks: picks()};
  await pickPanel("accounts", true);
  await until(() => rows().length === 2, 4000);
  const on = {panels: panelsShown(), picks: picks()};
  return {before, renewalInputs, dialog, heads, added, afterAdd, prefilled, edited, afterEdit, off, on, page: wide(), violations: window.e2eViolations || null};
})()"""
REMOVE = """(async () => {@HELPERS@@READ@@KIT@
  const pencils = all("button", box()).filter((node) => name(node).startsWith("Edit ")).length;
  button(box(), "Remove @EMAIL@").click();
  const armed = Boolean(await until(() => button(box(), "Confirm removing @EMAIL@"), 4000));
  button(box(), "Confirm removing @EMAIL@").click();
  const removed = Boolean(await until(() => rows().length === 1, 5000));
  return {pencils, armed, removed, after: rows(), page: wide(), violations: window.e2eViolations || null};
})()"""
BAR = """
  const bar = (id) => document.querySelector(`#main .res-accounts [data-usage="${id || "@ONE@"}"]`);
  const valueOf = (node) => Number(node.getAttribute("aria-valuenow"));
  const tenth = (value) => Math.round(value * 10) / 10;
  const settled = (value) => until(() => {
    const node = bar();
    return node && valueOf(node) === value ? node : null;
  }, 6000);
  const useCell = () => cellIn('tr[data-account="@ONE@"]', "usage");
  const byHand = async (value, answer) => {
    useCell().dispatchEvent(new MouseEvent("dblclick", {bubbles: true, cancelable: true}));
    const field = await until(() => useCell().querySelector("input"), 4000);
    field.value = value;
    enter(field);
    const store = await until(() => (sheet().hidden ? null : sheet().querySelector("[data-use-store]")), 4000);
    (answer ? store : button(sheet(), "Cancel")).click();
    await until(() => sheet().hidden, 6000);
  };
  const ratio = (node) => (100 * node.querySelector(".acc-fill").getBoundingClientRect().width) / node.getBoundingClientRect().width;
  const weekOf = (node) => parseFloat(node.style.getPropertyValue("--week"));
  const read = (node) => ({share: valueOf(node), ratio: ratio(node), fill: node.style.getPropertyValue("--fill"), expected: UsageBar.paceColor(UsageBar.pace(valueOf(node), weekOf(node))),
    pace: node.dataset.pace, paceExpected: UsageBar.paceName(UsageBar.pace(valueOf(node), weekOf(node))), title: node.title,
    tick: (100 * (node.querySelector(".acc-week").getBoundingClientRect().left + 1 - node.getBoundingClientRect().left)) / node.getBoundingClientRect().width, week: weekOf(node)});
  const pointer = (node, type, x, y) => node.dispatchEvent(new PointerEvent(type, {bubbles: true, cancelable: true, pointerId: 1, button: 0, isPrimary: true, pointerType: "mouse", clientX: x, clientY: y}));
  const toggle = () => document.querySelector("#main .res-accounts [data-forecast-toggle]");
  const marks = () => all('#main .res-accounts [data-usage]:not([data-usage="@THREE@"])').map((node) => [node.dataset.usage, all("[data-forecast]", node).map((mark) => [mark.dataset.forecast, mark.title])]);
  const unlimited = () => Boolean(document.querySelector('#main .res-accounts tr[data-account="@THREE@"] [data-usage]')) && !document.querySelector('#main .res-accounts [data-usage="@THREE@"] [data-forecast]');
"""
USAGE = """(async () => {@HELPERS@@KIT@@BAR@
  if (!(await until(() => bar() && toggle(), 15000))) {
    return {error: text(box()) || text(document.getElementById("main"))};
  }
  await rest();
  const first = bar();
  const shown = {...read(first), role: first.getAttribute("role"), range: [first.getAttribute("aria-valuemin"), first.getAttribute("aria-valuemax")], unlimited: unlimited()};
  const rect = bar().getBoundingClientRect();
  const y = rect.top + rect.height / 2;
  pointer(bar(), "pointerdown", rect.left + rect.width * 0.1, y);
  pointer(document, "pointermove", rect.left + rect.width * 0.4, y);
  pointer(document, "pointerup", rect.left + rect.width * 0.4, y);
  await rest();
  const dragged = valueOf(bar());
  await byHand("40", false);
  await rest();
  const dropped = valueOf(bar());
  await byHand("40", true);
  const landed = await settled(40);
  const typed = landed ? read(landed) : null;
  const stored = (await (await fetch("/api/accounts", {cache: "no-store"})).json()).calibrations;
  const before = {pressed: toggle().getAttribute("aria-pressed"), marks: marks()};
  toggle().click();
  await until(() => toggle().getAttribute("aria-pressed") === "true" && marks().every(([, found]) => found.length === 1), 6000);
  const on = {pressed: toggle().getAttribute("aria-pressed"), marks: marks()};
  bar().scrollIntoView({block: "center", inline: "center"});
  return {shown, dragged, dropped, typed, stored, before, on, page: wide(), violations: window.e2eViolations || null};
})()"""
RELOAD = """(async () => {@HELPERS@@KIT@@BAR@
  if (!(await until(() => bar() && toggle() && marks().every(([, found]) => found.length === 1), 15000))) {
    return {error: text(box()) || text(document.getElementById("main"))};
  }
  bar().scrollIntoView({block: "center", inline: "center"});
  const after = {...read(bar()), pressed: toggle().getAttribute("aria-pressed"), marks: marks()};
  toggle().click();
  const off = Boolean(await until(() => toggle().getAttribute("aria-pressed") === "false" && marks().every(([, found]) => found.length === 0), 6000));
  return {after, off, page: wide(), violations: window.e2eViolations || null};
})()"""
PACE_KIT = """
  const chip = () => document.getElementById("account-chip");
  const chipToggle = () => document.querySelector("#main .strip-panel [data-account-chip-toggle]");
  const showButton = (show) => document.querySelector(`#main .res-accounts [data-usage-show="${show}"]`);
  const usageHead = () => text(document.querySelector("#main .res-accounts [data-usage-head]"));
  const usageValue = () => text(document.querySelector('#main .res-accounts tr[data-account="@ONE@"] [data-usage-value]'));
  const blue = () => all("#main .res-accounts tr.acc-active").map((row) => row.dataset.account);
  const chipRead = () => ({hidden: chip().hidden, text: text(chip()), pace: chip().dataset.pace || null});
"""
PACE = """(async () => {@HELPERS@@KIT@@BAR@@PACE_KIT@
  if (!(await until(() => bar() && showButton("used"), 15000))) {
    return {error: text(box()) || text(document.getElementById("main"))};
  }
  await rest();
  const initial = {chip: chipRead(), head: usageHead(), value: usageValue(), blue: blue(), pressed: showButton("used").getAttribute("aria-pressed")};
  await byHand("40", true);
  const landed = await settled(40);
  const calibrated = landed ? {...read(landed), value: usageValue(), valuetext: landed.getAttribute("aria-valuetext")} : null;
  const estimates = (await (await fetch("/api/accounts", {cache: "no-store"})).json()).estimates;
  showButton("remaining").click();
  await until(() => usageHead() === "Remaining", 6000);
  const remaining = {head: usageHead(), value: usageValue(), fill: bar().style.getPropertyValue("--fill"), pressed: showButton("remaining").getAttribute("aria-pressed")};
  const onResources = Boolean(document.querySelector("#main .res-accounts [data-account-chip-toggle]"));
  location.hash = "#rules/strip";
  const chipSwitch = await until(chipToggle, 6000);
  if (!chipSwitch) {
    return {error: "no account chip switch under Controls › Strip"};
  }
  chipSwitch.click();
  await until(() => !chip().hidden, 6000);
  const shown = {...chipRead(), onResources};
  chip().click();
  await until(() => window.location.hash.startsWith("#resources") && box() && !box().closest("[hidden]"), 6000);
  return {initial, calibrated, estimates, remaining, shown, opened: window.location.hash, page: wide(), violations: window.e2eViolations || null};
})()"""
PACE_RELOAD = """(async () => {@HELPERS@@KIT@@BAR@@PACE_KIT@
  if (!(await until(() => bar() && usageHead() && !chip().hidden, 15000))) {
    return {error: text(box()) || text(document.getElementById("main"))};
  }
  return {head: usageHead(), value: usageValue(), chip: chipRead(), share: valueOf(bar()), page: wide(), violations: window.e2eViolations || null};
})()"""
DAY_TIME = r"(Sun|Mon|Tue|Wed|Thu|Fri|Sat) [0-2][0-9]:[0-5][0-9]"


def read_by_the_host(folder: Path, shares: dict[str, tuple[float, float]], reset: dict) -> None:
    """Args:
        folder: the resources folder of the kept root.
        shares: per address its percent two hours ago and a minute ago.
        reset: the weekly moment of each of them, in local time.
    """
    now = int(time.time())
    end = calibration.last_reset(reset, now + accountuse.WEEK)
    (folder / "account-use.json").write_text(json.dumps({
        "version": 1, "checked": now, "account": accountuse.key_of(EMAIL), "error": "", "until": 0,
        "accounts": {accountuse.key_of(email): {"readings": [[now - 7260, first, end], [now - 60, last, end]], "models": []} for email, (first, last) in shares.items()},
    }), encoding="utf-8")


def probe(template: str, ids: dict[str, str] | None = None) -> str:
    names = {"@HELPERS@": base.HELPERS, "@READ@": res.READ, "@KIT@": KIT, "@BAR@": BAR, "@PACE_KIT@": PACE_KIT, "@EMAIL@": EMAIL, **(ids or {})}
    for key, value in names.items():
        template = template.replace(key, value)
    return template


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestResourcesAccounts(HubCase):
    drive = base.OrchestratorE2ECase.drive
    sample = w4.TestWorkbenchResources.sample

    def setUp(self):
        HubCase.setUp(self)
        OUT.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        self.start = now - now % 60 - w4.ROWS * 60
        folder = self.kept / "resources"
        folder.mkdir()
        (folder / "samples.jsonl").write_text(self.jsonl([self.sample(index) for index in range(w4.ROWS)]), encoding="utf-8")
        tokens = [
            {"t": now - 60, "agent": "Skills", "model": "claude-opus-5-5", "input": 40, "output": 2, "cache_read": 0, "cache_write": 0, "account": EMAIL},
            {"t": now - 60, "agent": "Stage", "model": "claude-haiku-4-5", "input": 3, "output": 0, "cache_read": 0, "cache_write": 0},
        ]
        (folder / "tokens.jsonl").write_text(self.jsonl(tokens), encoding="utf-8")
        self.council.mkdir(parents=True, exist_ok=True)
        (self.council / accounts.SESSION_ACCOUNTS).write_text(json.dumps({"session": "s1", "email": EMAIL}) + "\n", encoding="utf-8")
        self.base = f"http://{self.host}/"

    def steps(self, browser: str) -> list[dict]:
        steps = []
        for width, height in base.WIDTHS:
            shot = OUT / f"{browser}-{width}"
            steps += [
                {"width": width, "height": height, "url": f"{self.base}?{width}#resources", "probe": probe(ADD), "shot": f"{shot}-accounts.png"},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(REMOVE), "shot": f"{shot}-accounts-removed.png"},
            ]
        return steps

    def check(self, data: dict, browser: str) -> None:
        results = iter(data["results"])
        shown = [["resources-hardware", False], ["resources-tokens", False], ["resources-combined", True], ["resources-thermal", True]]
        for width, _ in base.WIDTHS:
            add, remove = next(results), next(results)
            with self.subTest(browser=browser, width=width):
                self.assertNotIn("error", add, add)
                self.assertEqual([(kind, cells[-4]) for kind, cells in add["before"]], [("", "45")])
                self.assertTrue(add["added"], add)
                self.assertFalse(add["dialog"])
                (kind, cells), (rest, other) = add["afterAdd"]
                self.assertEqual((kind, rest), ("account", ""))
                self.assertEqual((cells[0], cells[1]), ("✓", "Anthropic"))
                self.assertTrue(cells[2].startswith(EMAIL) and cells[2].endswith("active"), cells[2])
                self.assertEqual(add["renewalInputs"], 0)
                self.assertEqual(add["heads"][:4], ["Active", "Provider", "Email", "Next reset"])
                self.assertFalse([head for head in add["heads"] if "Renewal" in head], add["heads"])
                self.assertEqual((cells[5], cells[6], cells[7], cells[8], cells[9], cells[10]), ("yes", "1000", "42", "42", "42", "4 % · 42estimated 1 minute agono forecast yet"))
                self.assertEqual(add["heads"][10], "Used")
                self.assertEqual(other[-4], "3")
                self.assertEqual(add["prefilled"], ["Anthropic", EMAIL, "1000", "yes"])
                self.assertTrue(add["edited"], add)
                self.assertEqual(add["afterEdit"][0][1][10], "–not read yetno forecast yet")
                self.assertEqual(add["off"]["panels"], [*shown, ["resources-accounts", True], ["resources-usage", True], ["resources-github", True]])
                self.assertEqual(add["off"]["picks"][-3:], [["accounts", False, False], ["usage", False, False], ["github", False, False]])
                self.assertEqual(add["on"]["panels"], [*shown, ["resources-accounts", False], ["resources-usage", True], ["resources-github", True]])
                self.assertEqual(add["page"], {"wide": False})
                self.assertEqual(w4.quiet(add["violations"]), [])
                self.assertEqual((remove["pencils"], remove["armed"]), (0, True), remove)
                self.assertTrue(remove["removed"], remove)
                self.assertEqual([(kind, cells[-4]) for kind, cells in remove["after"]], [("", "45")])
                self.assertEqual(remove["page"], {"wide": False})
                self.assertEqual(w4.quiet(remove["violations"]), [])
        self.assertEqual(self.httpd.hub.view_store.get(), VIEW)
        self.assertEqual(self.httpd.hub.accounts.ledger.listed(), [])

    def test_chromium_adds_edits_and_removes_an_account_and_picks_the_panel_at_three_widths(self):
        data = self.drive(self.steps("chromium"), None, init=w4.GUARD)
        (OUT / "chromium-resources-accounts.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        self.check(data, "chromium")

    def test_firefox_adds_edits_and_removes_an_account_and_picks_the_panel_at_three_widths(self):
        data = self.drive(self.steps("firefox"), None, "bidi.mjs", os.environ.get("FIREFOX", "firefox"), init=w4.GUARD)
        (OUT / "firefox-resources-accounts.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.check(data, "firefox")


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAccountUsageBar(HubCase):
    drive = base.OrchestratorE2ECase.drive
    sample = w4.TestWorkbenchResources.sample

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        self.start = now - now % 60 - w4.ROWS * 60
        folder = self.kept / "resources"
        folder.mkdir()
        (folder / "samples.jsonl").write_text(self.jsonl([self.sample(index) for index in range(w4.ROWS)]), encoding="utf-8")
        tokens = [
            {"t": now - 60, "agent": "Skills", "model": "claude-opus-5-5", "input": 40, "output": 2, "cache_read": 0, "cache_write": 0, "account": EMAIL},
            {"t": now - 60, "agent": "Stage", "model": "claude-opus-5-5", "input": 900, "output": 0, "cache_read": 0, "cache_write": 0, "account": "two@example.org"},
        ]
        (folder / "tokens.jsonl").write_text(self.jsonl(tokens), encoding="utf-8")
        self.council.mkdir(parents=True, exist_ok=True)
        (self.council / accounts.SESSION_ACCOUNTS).write_text(json.dumps({"session": "s1", "email": EMAIL}) + "\n", encoding="utf-8")
        reset = {"day": (datetime.datetime.now(datetime.UTC).astimezone().isoweekday() % 7 + 3) % 7, "time": "12:00"}
        stored = {"provider": "Anthropic", "reset": reset, "resubscribe": "", "autorenew": True, "note": ""}
        ledger = self.httpd.hub.accounts.ledger
        self.ids = {
            f"@{name}@": ledger.add(accounts.valid_account({**stored, "email": email, "limit": limit}))["id"]
            for name, email, limit in (("ONE", EMAIL, 1000), ("TWO", "two@example.org", 1000), ("THREE", "three@example.org", None))
        }
        read_by_the_host(folder, {EMAIL: (4, 4.2), "two@example.org": (85, 95)}, reset)
        self.base = f"http://{self.host}/"

    def steps(self, browser: str) -> list[dict]:
        steps = []
        for width, height in base.WIDTHS:
            shot = OUT / f"{browser}-{width}"
            url = f"{self.base}?{width}#resources"
            steps += [
                {"width": width, "height": height, "url": url, "probe": probe(USAGE, self.ids), "shot": f"{shot}-usage.png"},
                {"width": width, "height": height, "url": f"{self.base}?{width}-reload#resources", "probe": probe(RELOAD, self.ids), "shot": f"{shot}-usage-reloaded.png"},
            ]
        return steps

    def check(self, data: dict, browser: str) -> None:
        results = iter(data["results"])
        one, two = self.ids["@ONE@"], self.ids["@TWO@"]
        for index, (width, _) in enumerate(base.WIDTHS):
            usage, reload = next(results), next(results)
            with self.subTest(browser=browser, width=width):
                self.assertNotIn("error", usage, usage)
                shown = usage["shown"]
                self.assertEqual((shown["role"], shown["range"], shown["unlimited"]), ("meter", ["0", "100"], True))
                self.assertEqual(shown["share"], 40 if index else 4.2)
                self.assertLessEqual(abs(shown["ratio"] - shown["share"]), 1, shown)
                self.assertEqual(shown["fill"], shown["expected"])
                self.assertEqual((usage["dragged"], usage["dropped"]), (shown["share"], shown["share"]), "a drag or a cancelled question changed the value")
                self.assertEqual(usage["typed"]["share"], 40, usage)
                self.assertLessEqual(abs(usage["typed"]["ratio"] - 40), 1, usage)
                self.assertEqual(usage["typed"]["fill"], usage["typed"]["expected"])
                self.assertEqual(usage["stored"][one]["share"], 40)
                self.assertEqual(usage["before"], {"pressed": "false", "marks": [[one, []], [two, []]]})
                self.assertEqual(usage["on"]["pressed"], "true")
                (first, (mine,)), (second, (full,)) = usage["on"]["marks"]
                self.assertEqual((first, mine[0], second, full[0]), (one, "reset", two, "full"))
                self.assertRegex(mine[1], rf"^[0-9]+ % expected at the reset, {DAY_TIME}$")
                self.assertRegex(full[1], rf"^100 % at {DAY_TIME}$")
                self.assertEqual(usage["page"], {"wide": False})
                self.assertEqual(w4.quiet(usage["violations"]), [])
                self.assertNotIn("error", reload, reload)
                after = reload["after"]
                self.assertEqual((after["share"], after["pressed"]), (40, "true"))
                self.assertLessEqual(abs(after["ratio"] - 40), 1, after)
                self.assertEqual([found[0][0] for _, found in after["marks"]], ["reset", "full"])
                self.assertTrue(reload["off"], reload)
                self.assertEqual(reload["page"], {"wide": False})
                self.assertEqual(w4.quiet(reload["violations"]), [])
        self.assertFalse(self.httpd.hub.settings.get()["forecast"])
        file = self.state / calibration.CALIBRATION
        self.assertEqual(stat.S_IMODE(file.stat().st_mode), 0o600)
        self.assertEqual(json.loads(file.read_text(encoding="utf-8"))[one]["share"], 40)
        self.assertIsNone(re.search(r"@[A-Z]+@", json.dumps(data["results"])))

    def test_chromium_sets_the_use_by_hand_never_by_a_drag_and_switches_the_forecast_at_three_widths(self):
        data = self.drive(self.steps("chromium"), None, init=w4.GUARD)
        (OUT / "chromium-account-usage.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        self.check(data, "chromium")

    def test_firefox_sets_the_use_by_hand_never_by_a_drag_and_switches_the_forecast_at_three_widths(self):
        data = self.drive(self.steps("firefox"), None, "bidi.mjs", os.environ.get("FIREFOX", "firefox"), init=w4.GUARD)
        (OUT / "firefox-account-usage.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.check(data, "firefox")


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAccountPace(TestAccountUsageBar):
    def setUp(self):
        super().setUp()
        self.httpd.hub.accounts.ledger.change(self.ids["@ONE@"], {"limit": None})

    def steps(self, browser: str) -> list[dict]:
        width, height = base.WIDTHS[0]
        shot = OUT / f"{browser}-{width}"
        return [
            {"width": width, "height": height, "url": f"{self.base}?{width}#resources", "probe": probe(PACE, self.ids), "shot": f"{shot}-pace.png"},
            {"width": width, "height": height, "url": f"{self.base}?{width}-reload#resources", "probe": probe(PACE_RELOAD, self.ids), "shot": f"{shot}-pace-reloaded.png"},
        ]

    def check(self, data: dict, browser: str) -> None:
        pace, reload = data["results"]
        one, two = self.ids["@ONE@"], self.ids["@TWO@"]
        with self.subTest(browser=browser):
            self.assertNotIn("error", pace, pace)
            self.assertEqual(pace["initial"], {"chip": {"hidden": True, "text": "", "pace": None}, "head": "Used", "value": "4 %", "blue": [one], "pressed": "true"})
            calibrated = pace["calibrated"]
            self.assertEqual((calibrated["share"], calibrated["value"]), (40, "40 % · 42"), calibrated)
            self.assertEqual(pace["estimates"], {one: 105})
            self.assertIn("105 tokens estimated", calibrated["valuetext"])
            self.assertEqual(calibrated["fill"], calibrated["expected"])
            self.assertEqual(calibrated["pace"], calibrated["paceExpected"])
            self.assertLessEqual(abs(calibrated["tick"] - calibrated["week"]), 1, calibrated)
            self.assertRegex(calibrated["title"], r"^used 40 %, week [0-9]+ %: [0-9]+ points (ahead|behind)$")
            self.assertEqual(pace["remaining"], {"head": "Remaining", "value": "60 % · 63", "fill": calibrated["fill"], "pressed": "true"})
            self.assertEqual((pace["shown"]["hidden"], pace["shown"]["pace"], pace["shown"]["onResources"]), (False, calibrated["pace"], False))
            self.assertEqual(pace["shown"]["text"], "40 %", pace["shown"])
            self.assertTrue(pace["opened"].startswith("#resources"), pace["opened"])
            self.assertEqual(pace["page"], {"wide": False})
            self.assertEqual(w4.quiet(pace["violations"]), [])
            self.assertNotIn("error", reload, reload)
            self.assertEqual((reload["head"], reload["value"], reload["chip"]["hidden"], reload["share"]), ("Remaining", "60 % · 63", False, 40))
            self.assertEqual(w4.quiet(reload["violations"]), [])
        self.assertEqual(self.httpd.hub.settings.get()["accounts"], {"show": "remaining", "chip": True, "view": "table", "span": "month"})
        self.assertNotIn(two, pace["estimates"])

    def test_chromium_calibrates_without_a_limit_flips_used_and_remaining_and_shows_the_pace_and_the_header_chip(self):
        data = self.drive(self.steps("chromium"), None, init=w4.GUARD)
        (OUT / "chromium-account-pace.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        self.check(data, "chromium")

    test_chromium_sets_the_use_by_hand_never_by_a_drag_and_switches_the_forecast_at_three_widths = None
    test_firefox_sets_the_use_by_hand_never_by_a_drag_and_switches_the_forecast_at_three_widths = None


if __name__ == "__main__":
    unittest.main()
