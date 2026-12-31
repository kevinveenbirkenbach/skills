from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB, NAV
from test_hub_shortcuts import KEYBOARD, KEYBOARD_PROBE, SHORTCUTS, node

SCREENS = HUB / "templates" / "page-screens.js"
SCOPED = "const keyScope = () => Shortcuts.scopeOf(ui.screen, ui.views[ui.screen]);"
TRANSITION_PROBE = """
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync(process.argv[1], "utf8");
const unhandled = [];
process.on("unhandledRejection", (error) => unhandled.push(error.name));
const settle = () => new Promise((resolve) => setImmediate(resolve));
function switched(name, moves, seen) {
  const error = new Error(`transition ${name}`);
  error.name = name;
  const started = [];
  const window = {location: {hash: "#agents/chord"}, history: {replaceState: () => null}, innerWidth: 1280, innerHeight: 800};
  vm.runInNewContext(`${code}\\napply();`, {
    Nav: {TABS: [], route: () => ({screen: "agents", view: "chord"})}, homePins: () => [], ui: {views: {}}, drawn: {screen: true}, calm: {matches: false}, h: () => null,
    window,
    document: {visibilityState: seen, getElementById: () => ({append: () => null}), startViewTransition(update) {
      started.push(typeof update);
      Object.assign(window, moves.window);
      Object.assign(this, moves.document);
      return {ready: Promise.reject(error), finished: Promise.resolve(), updateCallbackDone: Promise.resolve()};
    }},
  });
  return started;
}
(async () => {
  const started = switched(process.argv[2], JSON.parse(process.argv[3]), process.argv[4]);
  for (let round = 0; round < 5; round += 1) {
    await settle();
  }
  console.log(JSON.stringify({started, unhandled}));
})().catch((error) => console.log(JSON.stringify({crash: String(error)})));
"""

NAV_PROBE = """
const N = require(process.argv[1]);
const Shortcuts = require(process.argv[1].replace(/nav\\.js$/, "shortcuts.js"));
const hashes = ["", "#stream", "#stream/inbox", "#stream/rules", "#stream/nope", "#agents/chord", "#agents/3d", "#agents", "#agents/nope",
  "#artifacts/tree", "#artifacts/orbit", "#graph", "#graph/swimlane", "#graph/orbit", "#tree", "#bogus", "#agents%2Fswimlane",
  "#agents/hierarchy", "#artifacts/hierarchy", "#graph/hierarchy", "#tree/hierarchy", "#stream/radio", "#radio",
  "#tasks", "#tasks/board", "#tasks/rasci", "#tasks/orbit", "#agents/board", "#tasks/hierarchy", "#tasks/gantt", "#tasks/burn", "#agents/gantt", "#tasks/3d",
  "#tasks/operator", "#tasks%2Foperator", "#stream/operator", "#agents/operator"];
console.log(JSON.stringify({
  tabs: N.TABS.map(([id, label]) => ({id, label, icon: N.ICONS[id] || null, tip: Shortcuts.hint(Shortcuts.goOf(id), label), screen: N.route(N.hashOf(id, null)).screen, tab: N.tabOf(id)})),
  taskRoutes: N.TASK_VIEWS.map(([id]) => [id, N.route(N.hashOf("tasks", id))]),
  views: N.VIEWS.map(([id, label]) => [id, label]),
  taskViews: N.TASK_VIEWS.map(([id, label]) => [id, label]),
  agents: N.viewsOf("agents").map(([id, label]) => [id, label]),
  artifacts: N.viewsOf("artifacts").map(([id, label]) => [id, label]),
  tasks: N.viewsOf("tasks").map(([id, label]) => [id, label]),
  icon: N.ICONS.hierarchy,
  routes: hashes.map((hash) => N.route(hash)),
  hashes: [["stream", null], ["inbox", null], ["rules", null], ["agents", "chord"], ["artifacts", "3d"], ["tasks", "board"]].map(([screen, view]) => N.hashOf(screen, view)),
  tabOf: ["stream", "inbox", "rules", "agents", "artifacts", "tasks"].map((screen) => N.tabOf(screen)),
}));
"""


def built_screens() -> set[str]:
    """Returns:
        Every screen id the screen switch of page-screens.js builds.
    """
    switch = re.search(r"return \{([^{}]*)\}\[ui\.screen\]\(\)", SCREENS.read_text(encoding="utf-8"))
    assert switch, "screen switch"
    return set(re.findall(r"(\w+): \w+", switch.group(1)))


def tab_problems(tabs: list[dict], built: set[str]) -> list[str]:
    """Args:
        tabs: per top tab of Nav.TABS its id, label, icon, tooltip, the screen its hash routes to and its tab.
        built: built_screens().

    Returns:
        Every tab without a label, a tooltip or a bi- icon, whose hash or tab lead elsewhere, or whose screen nothing builds.
    """
    found = []
    for tab in tabs:
        name = tab["id"]
        if not tab["label"].strip() or not tab["tip"].startswith(tab["label"]):
            found.append(f"{name}: no label or tooltip")
        if not re.fullmatch(r"bi-[a-z0-9-]+", tab["icon"] or ""):
            found.append(f"{name}: no icon")
        if (tab["screen"], tab["tab"]) != (name, name):
            found.append(f"{name}: routes to {tab['screen']}")
        if name not in built:
            found.append(f"{name}: no screen builds it")
    return found


class TestNavModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", NAV_PROBE, str(NAV)], capture_output=True, text=True, timeout=60, check=True)
        cls.data = json.loads(done.stdout)

    def test_every_top_tab_routes_to_its_screen_with_an_icon_and_a_tooltip_and_no_inbox_tab_exists(self):
        self.assertEqual(tab_problems(self.data["tabs"], built_screens()), [])
        self.assertNotIn("inbox", [tab["id"] for tab in self.data["tabs"]])

    def test_negative_control_a_tab_without_icon_screen_or_route_is_caught(self):
        ghost = {"id": "ghost", "label": "Ghost", "icon": None, "tip": "Ghost", "screen": "stream", "tab": "stream"}
        self.assertEqual(tab_problems([*self.data["tabs"], ghost], built_screens()), ["ghost: no icon", "ghost: routes to stream", "ghost: no screen builds it"])

    def test_artifacts_share_the_agent_views_beside_the_packages_and_every_task_view_routes_to_itself(self):
        self.assertEqual(self.data["artifacts"], [*self.data["views"], ["packages", "Packages"]])
        self.assertEqual(self.data["tasks"], self.data["taskViews"])
        self.assertIn("queue", [view for view, _ in self.data["taskViews"]])
        self.assertEqual(self.data["taskRoutes"], [[view, {"screen": "tasks", "view": view, "redirect": None}] for view, _ in self.data["taskViews"]])

    def test_only_agents_add_the_hierarchy_after_3d(self):
        self.assertEqual(self.data["agents"][-2:], [["3d", "3D"], ["hierarchy", "Hierarchy"]])
        self.assertEqual(self.data["icon"], "bi-diagram-2")

    def test_hashes_route_and_the_old_ones_redirect(self):
        stream = {"screen": "stream", "view": None, "redirect": None}
        self.assertEqual(self.data["routes"], [
            stream,
            stream,
            {"screen": "inbox", "view": None, "redirect": "#tasks/operator"},
            {"screen": "rules", "view": None, "redirect": "#rules"},
            stream,
            {"screen": "agents", "view": "chord", "redirect": None},
            {"screen": "agents", "view": "3d", "redirect": None},
            {"screen": "agents", "view": None, "redirect": None},
            {"screen": "agents", "view": None, "redirect": None},
            {"screen": "artifacts", "view": "tree", "redirect": None},
            {"screen": "artifacts", "view": "orbit", "redirect": None},
            {"screen": "agents", "view": "orbit", "redirect": "#agents/orbit"},
            {"screen": "agents", "view": "swimlane", "redirect": "#agents/swimlane"},
            {"screen": "agents", "view": "orbit", "redirect": "#agents/orbit"},
            {"screen": "artifacts", "view": "tree", "redirect": "#artifacts/tree"},
            stream,
            {"screen": "agents", "view": "swimlane", "redirect": None},
            {"screen": "agents", "view": "hierarchy", "redirect": None},
            {"screen": "artifacts", "view": None, "redirect": None},
            {"screen": "agents", "view": "hierarchy", "redirect": "#agents/hierarchy"},
            {"screen": "artifacts", "view": "tree", "redirect": "#artifacts/tree"},
            {"screen": "radio", "view": None, "redirect": "#radio"},
            {"screen": "radio", "view": None, "redirect": None},
            {"screen": "tasks", "view": None, "redirect": None},
            {"screen": "tasks", "view": "board", "redirect": None},
            {"screen": "tasks", "view": "rasci", "redirect": None},
            {"screen": "tasks", "view": None, "redirect": None},
            {"screen": "agents", "view": None, "redirect": None},
            {"screen": "tasks", "view": None, "redirect": None},
            {"screen": "tasks", "view": "gantt", "redirect": None},
            {"screen": "tasks", "view": "burn", "redirect": None},
            {"screen": "agents", "view": None, "redirect": None},
            {"screen": "tasks", "view": "3d", "redirect": None},
            {"screen": "inbox", "view": None, "redirect": None},
            {"screen": "inbox", "view": None, "redirect": None},
            stream,
            {"screen": "agents", "view": None, "redirect": None},
        ])

    def test_every_screen_has_its_own_hash_and_tab_and_operator_tasks_live_under_tasks(self):
        self.assertEqual(self.data["hashes"], ["#stream", "#tasks/operator", "#rules", "#agents/chord", "#artifacts/3d", "#tasks/board"])
        self.assertEqual(self.data["tabOf"], ["stream", "tasks", "rules", "agents", "artifacts", "tasks"])


DATA_TAB_PROBE = r"""
const dir = process.argv[1];
const Nav = require(`${dir}/nav.js`);
const Shortcuts = require(`${dir}/shortcuts.js`);
console.log(JSON.stringify({
  controls: Nav.subViews("rules").map(({id}) => id),
  top: {ids: Nav.TABS.map(([id]) => id), data: [Nav.TABS.find(([id]) => id === "data"), Nav.ICONS.data, Nav.hashOf("data", null), Nav.tabOf("data"), Shortcuts.goOf("data")]},
  audit: [Nav.hashOf("audit", null), Nav.tabOf("audit")],
  routes: ["#data", "#stream/audit", "#stream/rules", "#stream/schedules", "#stream/radio", "#audit"].map((hash) => Nav.route(hash, 0)),
  queue: {routes: ["#tasks/queue", "#rules/queue", "#rules/queue?open=panel:stream/queue"].map((hash) => Nav.route(hash, 0)), controls: Nav.subViews("rules").map(({id}) => id),
    tasks: Nav.subViews("tasks").find(({id}) => id === "queue"), match: Nav.subViews("tasks").find(({id}) => id === "match"), first: Nav.subViews("tasks")[0].id},
}));
"""


class TestDataTabAndOldHashes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", DATA_TAB_PROBE, str(NAV.parent)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)

    def test_data_is_a_top_tab_with_the_database_icon_its_own_hash_and_a_go_shortcut(self):
        self.assertEqual(self.data["top"]["data"], [["data", "Data"], "bi-database", "#data", "data", "go-data"])
        self.assertEqual(self.data["routes"][0], {"screen": "data", "view": None, "redirect": None})

    def test_controls_no_longer_holds_a_data_tab(self):
        self.assertNotIn("data", self.data["controls"])
        self.assertIn("diffs", self.data["controls"])

    def test_the_top_menu_has_no_audit_icon_and_audit_lives_under_stream(self):
        self.assertNotIn("audit", self.data["top"]["ids"])
        self.assertEqual(self.data["audit"], ["#stream/audit", "stream"])

    def test_old_hashes_still_route_and_the_moved_ones_redirect(self):
        self.assertEqual(self.data["routes"][1:], [
            {"screen": "audit", "view": None, "redirect": None},
            {"screen": "rules", "view": None, "redirect": "#rules"},
            {"screen": "rules", "view": "schedules", "redirect": "#rules/schedules"},
            {"screen": "radio", "view": None, "redirect": "#radio"},
            {"screen": "stream", "view": None, "redirect": None},
        ])


class TestQueueUnderTasks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", DATA_TAB_PROBE, str(NAV.parent)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)["queue"]

    def test_tasks_queue_is_a_leaf_of_tasks_with_its_own_hash_and_icon(self):
        self.assertEqual(self.data["routes"][0], {"screen": "tasks", "view": "queue", "redirect": None})
        tasks = self.data["tasks"]
        self.assertEqual((tasks["route"], tasks["leaf"], tasks["screen"], tasks["view"]), ("#tasks/queue", True, "tasks", "queue"))
        self.assertTrue(tasks["icon"].startswith("bi-"))

    def test_controls_no_longer_holds_the_queue(self):
        self.assertNotIn("queue", self.data["controls"])
        self.assertIn("schedules", self.data["controls"])

    def test_match_leads_the_menu_of_tasks_and_opens_its_own_screen(self):
        match = self.data["match"]
        self.assertEqual(self.data["first"], "match")
        self.assertEqual((match["route"], match["leaf"], match["screen"], match["view"], match["filter"]), ("#tasks/match", True, "match", None, None))

    def test_the_old_controls_hash_redirects_to_tasks_queue_keeping_an_open_key(self):
        self.assertEqual(self.data["routes"][1], {"screen": "tasks", "view": "queue", "redirect": "#tasks/queue"})
        self.assertEqual(self.data["routes"][2], {"screen": "tasks", "view": "queue", "redirect": "#tasks/queue", "open": "panel:stream/queue"})

    def test_on_tasks_queue_the_queue_keys_win_and_the_tasks_keys_still_reach(self):
        data = node(KEYBOARD_PROBE, str(SHORTCUTS), str(KEYBOARD))
        self.assertEqual([step["calls"] for step in data["queueView"]], [["click queue apply"], ["click queue settings"], ["focus search"]])
        self.assertEqual(data["pressApply"]["calls"], ["click live"])

    def test_negative_control_a_key_lookup_by_screen_alone_sends_the_queue_keys_to_the_board(self):
        source = KEYBOARD.read_text(encoding="utf-8")
        self.assertIn(SCOPED, source)
        with tempfile.TemporaryDirectory() as scratch:
            copy = Path(scratch) / KEYBOARD.name
            copy.write_text(source.replace(SCOPED, "const keyScope = () => ui.screen;"), encoding="utf-8")
            data = node(KEYBOARD_PROBE, str(SHORTCUTS), str(copy))
        self.assertEqual([step["calls"] for step in data["queueView"]], [["click live"], [], ["focus search"]])


class TestScreenTransition(unittest.TestCase):
    def unhandled(self, name: str, moves: dict, seen: str) -> list[str]:
        """Args:
            name: the name of the error the browser rejects the transition with.
            moves: what changes of window and of document before it does.
            seen: the visibility of the page as the switch begins.
        """
        done = subprocess.run(["node", "-e", TRANSITION_PROBE, str(SCREENS), name, json.dumps(moves), seen], capture_output=True, text=True, timeout=60, check=True)
        found = json.loads(done.stdout)
        self.assertEqual(found["started"], ["function"])
        return found["unhandled"]

    def test_a_view_transition_skipped_by_the_next_switch_or_a_busy_machine_stays_quiet_and_other_failures_still_surface(self):
        self.assertEqual((self.unhandled("AbortError", {}, "visible"), self.unhandled("TimeoutError", {}, "visible")), ([], []))
        self.assertEqual(self.unhandled("InvalidStateError", {}, "visible"), ["InvalidStateError"])

    def test_a_view_transition_a_resized_window_or_a_hidden_page_skips_stays_quiet(self):
        hidden, shown = {"document": {"visibilityState": "hidden"}}, {"document": {"visibilityState": "visible"}}
        for seen, moves in (("visible", {"window": {"innerWidth": 390}}), ("visible", {"window": {"innerHeight": 600}}), ("visible", hidden), ("hidden", {}), ("hidden", shown)):
            with self.subTest(seen=seen, moves=moves):
                self.assertEqual(self.unhandled("InvalidStateError", moves, seen), [])
                self.assertEqual(self.unhandled("TypeError", moves, seen), ["TypeError"])


if __name__ == "__main__":
    unittest.main()
