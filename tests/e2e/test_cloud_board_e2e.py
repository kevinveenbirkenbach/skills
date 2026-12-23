from __future__ import annotations

import itertools
import json
import re
import shutil
import sys
import time
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_workbench_w4_e2e as w4
from cloud_support import SESSION, asks, listed, stamp, use, write_list
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots
from hub_support import signing
from kvb_orchestrator import accounts, batches
from kvb_orchestrator.cloudagents import RULES_FILE, STEP_FILE
from kvb_orchestrator.jobs import CLOUD_JOB
from test_design_standard_e2e import DESIGN

OUT = shots("cloud-board-shots")
QUESTION = "Port 80 or 443? I took 443 meanwhile."
PULL = "https://github.com/o/r/pull/44"
REDUCED = [{"name": "prefers-reduced-motion", "value": "reduce"}]
SHOWN = """
  const board = await until(() => document.querySelector("#main .cloud-board:not([hidden])"), 30000);
  if (!board) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(300);
"""
LOOK = """(async () => {@HELPERS@@DESIGN@@SHOWN@
  const shown = (node) => node.checkVisibility();
  const box = (node) => node.getBoundingClientRect();
  const lane = (node) => [node.dataset.topic, {
    state: node.dataset.state, row: text(node.querySelector(".cloud-row")), question: text(node.querySelector(".cloud-question")), subagents: all(".cloud-subs li", node).map(text),
    links: all("a", node).filter(shown).map((link) => [link.getAttribute("href"), link.target, link.rel]),
  }];
  const tree = board.querySelector(".cloud-tree");
  const inside = all("*", board).filter(shown);
  const main = document.getElementById("main");
  const tall = () => [document.documentElement, main].some((node) => node.scrollHeight > node.clientHeight + 1);
  const spare = () => {
    const row = document.querySelector("#main .spawn-tree.root .spawn-row");
    const paged = row && document.querySelector('#main [data-pager="agents/tree"]');
    return paged ? Math.floor((box(main).bottom - parseFloat(getComputedStyle(main).paddingBottom) - box(board.nextElementSibling).bottom) / box(row).height) : 0;
  };
  const reached = () => {
    const last = all(".cloud-topic", board).at(-1);
    if (!last || tree.hidden) {
      return null;
    }
    last.focus();
    const found = box(last).top >= box(tree).top - 1 && box(last).bottom <= box(tree).bottom + 1;
    last.blur();
    tree.scrollTop = 0;
    return found;
  };
  await until(() => !tall() && spare() < 2, 5000);
  return {
    spare: spare(), switches: all("button[aria-pressed]", board).filter(shown).length, notes: all(".cloud-notes li", board).map(text), warned: all('.cloud-notes li[data-tone="warn"]', board).map((node) => [text(node), Boolean(node.querySelector("svg"))]), last: reached(),
    head: text(board.querySelector(".cloud-head")), loud: all(".pill", board).map(text), lanes: Object.fromEntries(all(".cloud-lane", board).map(lane)),
    owners: all(".cloud-owners > li", board).map((node) => [node.dataset.owner, all(".cloud-lane", node).map((one) => one.dataset.topic)]),
    clouds: all('.cloud-topic use[href="#bi-cloud"]', board).length, native: all("[title]", board).filter((node) => !node.closest(".cloud-order-box")).length, images: all("img", board).length, nameless: all("button, a", board).filter((node) => !name(node)).length,
    findings: designFindings().map(({rule, key}) => `${rule}: ${key}`), over: inside.filter((node) => box(node).right > box(board).right + 1).map((node) => node.className), wide: document.documentElement.scrollWidth > innerWidth + 1 || tree.scrollWidth > tree.clientWidth + 1,
    tall: tall(), stage: box(board.nextElementSibling).height, board: box(board).height,
    moving: inside.filter((node) => getComputedStyle(node).animationName !== "none" || /[1-9]/.test(getComputedStyle(node).transitionDuration)).length, violations: window.e2eViolations || null,
  };
})()"""
FOCUS = """(async () => {@HELPERS@@SHOWN@
  const head = board.querySelector(".cloud-head");
  const taken = @TAKE@;
  if (taken) {
    taken.focus();
  }
  const at = document.activeElement;
  const lane = at.closest(".cloud-lane");
  return {open: head.getAttribute("aria-expanded"), tree: board.querySelector(".cloud-tree").getClientRects().length > 0, at: name(at), expanded: at.getAttribute("aria-expanded"),
    details: lane ? all(".cloud-details:not([hidden]) dt", lane).map(text) : null};
})()"""
LAST_ORDER = 'all(".cloud-order-box :is(button, a, summary)", board).filter((node) => node.checkVisibility()).at(-1)'
VIEW = """(async () => {@HELPERS@@SHOWN@
  const marks = () => all("#main svg .node.k-cloud");
  await until(() => marks().length, 20000);
  const labels = all("#main svg .lane-label");
  const parents = new Map(all("#main svg .ancestry-edge").map((edge) => [edge.dataset.child, edge.dataset.parent]));
  const lines = new Map(all("#main svg .cloud-line").map((line) => [["x2", "y2"], ["x1", "y1"]].map((ends) => ends.map((end) => line.getAttribute(end)).join())));
  const place = (node) => node.getAttribute("transform").match(/-?[0-9.]+/g).join();
  const height = (node) => node.getBoundingClientRect().top + node.getBoundingClientRect().height / 2;
  const owner = (node) => {
    if (parents.size) {
      return parents.get(node.dataset.agent);
    }
    const off = (label) => Math.abs(height(label) - height(node));
    const agent = labels.length ? labels.sort((one, two) => off(one) - off(two))[0] : all("#main svg .node").find((other) => place(other) === lines.get(place(node)));
    return agent ? agent.dataset.pick : null;
  };
  return {
    clouds: Object.fromEntries(marks().map((node) => [name(node), owner(node)])), signs: marks().filter((node) => node.querySelector('use[href="#bi-cloud"]')).length,
    rows: all('#main .spawn li[data-key^="cloud:"]').length, wide: document.documentElement.scrollWidth > innerWidth + 1,
    moving: marks().flatMap((node) => [node, ...all("*", node)]).filter((node) => getComputedStyle(node).animationName !== "none" || /[1-9]/.test(getComputedStyle(node).transitionDuration)).length,
  };
})()"""
PICK = """(async () => {@HELPERS@@SHOWN@
  board.querySelector(".cloud-head").click();
  const mark = await until(() => all("#main svg .node.k-cloud").find((node) => node.dataset.pick === "cloud:stage-login"), 20000);
  mark.focus();
  return {at: name(document.activeElement), tree: board.querySelector(".cloud-tree").getClientRects().length > 0};
})()"""
FIND = """(async () => {@HELPERS@@SHOWN@
  const graph = await until(() => document.querySelector("#main .graph3d[data-clouds]"), 30000);
  if (!graph) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const field = document.querySelector('#page-tools input[aria-label="Find a node"]');
  field.value = "stage-login";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  const hit = await until(() => document.querySelector("#page-tools .hits .chip"), 5000);
  const label = text(hit);
  hit.click();
  return {clouds: Number(graph.dataset.clouds), label, at: name(document.activeElement), expanded: document.activeElement.getAttribute("aria-expanded")};
})()"""
SWITCH = """(async () => {@HELPERS@@SHOWN@
  const button = all("button", board).find((node) => name(node) === "Cloud agents in every view");
  const read = () => [button.getAttribute("aria-pressed"), all("#main svg .node.k-cloud").length];
  await sleep(1500);
  const before = read();
  button.click();
  return {before, after: read()};
})()"""
READ = """(async () => {@HELPERS@@SHOWN@
  const [send, clock] = [window.fetch, Date.now];
  let [asked, fails] = [performance.getEntriesByType("resource").filter((entry) => entry.name.endsWith("/api/cloud-agents")).length, true];
  window.fetch = (...call) => {
    if (call[0] !== "/api/cloud-agents") {
      return send(...call);
    }
    asked += 1;
    return fails ? Promise.resolve(new Response("", {status: 502})) : send(...call);
  };
  const next = async (count) => {
    window.dispatchEvent(new Event("focus"));
    await until(() => asked === count, 5000);
    await sleep(800);
    return [asked, all(".cloud-lane", board).length];
  };
  const came = [asked, all(".cloud-lane", board).length];
  Date.now = () => clock() + 61000;
  const failed = await next(1);
  fails = false;
  return {came, failed, read: await next(2), rests: await next(2)};
})()"""
ANSWER = """(async () => {@HELPERS@@SHOWN@
  all(".cloud-question button", board).find((button) => text(button) === "Answer").click();
  const card = await until(() => document.querySelector('#main .match-card.front[data-card="decision:@ID@"]'), 10000);
  if (!card) {
    return {error: `${location.hash} ${text(document.getElementById("main")).slice(0, 300)}`};
  }
  const words = text(card);
  document.querySelector("#main .match-actions .match-accept").click();
  await until(() => document.querySelector("#main .match-overview"), 3000);
  document.querySelector("#main .match-release").click();
  return {hash: location.hash, words, toast: await until(() => all("#toasts .toast").map(text).find((entry) => entry.startsWith("Release")), 15000)};
})()"""


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS).replace("@DESIGN@", DESIGN).replace("@SHOWN@", SHOWN)


def timeless(words: str) -> str:
    return re.sub(r"\d+ min", "N min", words)


def lanes() -> list[dict]:
    now = time.time()
    unborn = {"state": "not started", "url": "", "step": None, "start": None, "pushed": None, "told": None, "beat": None, "branch": "", "account": "", "answerable": False}
    pull = {"number": 44, "url": PULL, "draft": True, "checks": "success"}
    return [
        listed("stage-login", state="needs you", questions=[asks(QUESTION)], step={"done": 3, "total": 5, "text": "tests the login <img src=x onerror=alert(1)>"},
               subagents=[{"state": "running", "text": "writes the tests"}, {"state": "done", "text": "maps the code"}], pull={**pull, "number": 43, "url": PULL.replace("44", "43")}),
        listed("stage-names", state="needs you", questions=[asks("Keep the old name of the setting?", way="I kept it.")], account="account-2"),
        listed("skills-board", pull=pull, subagents=[{"state": "running", "text": "draws the page"}], audit="Two helpers, nothing left", status={"state": "waiting"}, messages=messages(), package={"state": "refused", "reason": "PRIVATE.md is missing"}),
        listed("skills-review-fix", told=now - 6000, pushed=now - 300, beat=now - 300), listed("skills-perf", state="silent", silent=True, pushed=now - 9000, beat=now - 2700),
        listed("skills-audit", state="done", step={"done": 4, "total": 4, "text": "hands back"}),
        listed("core-broken", **{**unborn, "state": "start failed", "reason": "no account left"}), *[listed(f"core-plan-{number}", **unborn) for number in range(1, 7)],
    ]


def messages() -> list[dict]:
    sent = {"id": "m-0123456789ab", "kind": "say", "from": "Skills", "at": stamp(9), "read": True, "answered": True}
    return [sent, {**sent, "id": "m-0123456789ac", "kind": "handover", "from": "Hub", "at": stamp(2), "read": False, "answered": False}]


def crowd() -> list[dict]:
    """Returns:
        60 cloud agents on five accounts, among them each state an agent has
        while it runs or after it.
    """
    states = itertools.chain(["needs you", "needs an answer", "needs an answer", "silent", "silent", "at the limit", "at the limit", "handed over", "done", "done"], itertools.repeat("working"))
    questions = {"needs you": [asks("Buy the bigger plan for the test server?", id="q1", kind="money", way="I test on the small one.")], "needs an answer": [asks("Port 80 or 443?", id="q1", to="laptop", way="I took 443.")]}
    packages, bare = {"handed over": {"state": "checked", "reason": ""}, "at the limit": {"state": "asked", "reason": ""}}, {"state": "none", "reason": ""}
    owners = itertools.cycle(("skills", "stage", "core", "skills", "horizon"))
    return [
        listed(f"{owner}-job-{number:02}", state=state, silent=state == "silent", beat=time.time() - (2700 if state == "silent" else 60 * (number % 25)), account=f"account-{number % 5 + 1}", questions=questions.get(state, []),
               package=packages.get(state) or bare, messages=messages()[:number % 3], pull={"number": 100 + number, "url": f"https://github.com/o/r/pull/{100 + number}", "draft": True, "checks": ("success", "failure", "pending")[number % 3]},
               status={"state": "working"}, step={"done": number % 9, "total": 9, "text": "writes the tests of the part it was asked for and runs them once more"})
        for number, state, owner in zip(range(1, 61), states, owners, strict=False)
    ]


def shares(*weeks: float | None) -> list[dict]:
    """Args:
        weeks: the used share of the week of account-1, account-2 and so on,
            None for not measured.
    """
    return [{"label": f"account-{number}", "agents": 12, "use": None if week is None else use(week, 12, 3000), "limit_until": stamp(-3000) if week == 100 else None, "asked": stamp(4) if week == 100 else None} for number, week in enumerate(weeks, 1)]


def owned() -> dict[str, str]:
    """Returns:
        The name of each of lanes() in a view and the id of the agent it stands under: s1 is the Chair, which takes
        those of EOC too, whom this hub does not know.
    """
    owners = {"stage": ("Stage", "s2"), "skills": ("Skills", "s1"), "core": ("EOC", "s1")}
    held = [(lane, *owners[lane["owner"]]) for lane in lanes()]
    return {f"{lane['topic']}, Cloud agent of {name}, {lane['state']}": sid for lane, name, sid in held}


@needs_chromium
class TestCloudBoard(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        write_list(self.kept, lanes(), 180, "", accounts=shares(74.2, 100))
        self.around([{"name": "o/r", "main": "open", "stop": "off", "note": "the rule is missing"}, {"name": "o/gui", "main": "locked", "stop": "off", "note": ""}], "five")

    def around(self, repositories: list[dict], step: str) -> None:
        """Args:
            repositories: what the last look at the rules on GitHub found.
            step: how many cloud agents the operator lets run.
        """
        for name, data in ((RULES_FILE, {"v": 1, "at": stamp(180), "stop": "off", "error": "", "repositories": repositories}), (STEP_FILE, {"v": 1, "step": step})):
            (self.kept / "github" / name).write_text(json.dumps(data), encoding="utf-8")

    def driven(self, steps: list[dict], name: str) -> list[dict]:
        data = self.drive(steps, None, init=w4.GUARD)
        (OUT / f"{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        return data["results"]

    def look(self, width: int, height: int, name: str, media: list[dict]) -> dict:
        return {"width": width, "height": height, "url": f"{self.base}?{name}-{width}#agents/orbit", "wait": 1500, "probe": probe(LOOK), "shot": str(OUT / f"chromium-{width}-{name}.png"), "media": media}

    def fits(self, found: dict) -> None:
        self.assertNotIn("error", found, found)
        self.assertEqual((found["wide"], found["tall"], found["over"]), (False, False, []), found)
        self.assertGreater(found["stage"], found["board"])
        self.assertEqual((found["native"], found["images"], found["nameless"], w4.quiet(found["violations"])), (0, 0, 0, []))

    def test_chromium_shows_every_cloud_agent_under_its_agent_and_leaves_the_view_its_room_at_each_width(self):
        hub = self.httpd.hub
        for theme in ("light", "dark"):
            hub.settings.put({**hub.settings.get(), "theme": theme}, hub.settings.get())
            for (width, _), found in zip(base.WIDTHS, self.driven([self.look(*size, theme, []) for size in base.WIDTHS], theme), strict=True):
                with self.subTest(theme=theme, width=width):
                    self.fits(found)
                    self.assertEqual(timeless(found["head"]), "Cloud agents2 need you1 silentmain not closed in 1 repository1 start failed · 2 working · 6 not started · 1 done · data N min old")
                    self.assertEqual(found["findings"], [f'worded-button: li button.linkish "{owner}"' for owner in ("Stage", "Skills")])
                    self.assertEqual((found["loud"], found["clouds"]), (["2 need you", "1 silent", "main not closed in 1 repository", "needs you", "needs you", "silent"], len(lanes())))
                    self.assertEqual([owner for owner, _ in found["owners"]], ["Stage", "EOC", "Skills"])
                    self.assertEqual(found["owners"][2][1], ["skills-perf", "skills-board", "skills-review-fix", "skills-audit"])
        login, board = found["lanes"]["stage-login"], found["lanes"]["skills-board"]
        self.assertIn("3/5 tests the login <img src=x onerror=alert(1)>", login["row"])
        self.assertEqual((login["question"], login["subagents"]), (f"For you:{QUESTION}Answer in its session", ["running: writes the tests", "done: maps the code"]))
        self.assertIn("It went on meanwhile: I kept it.", found["lanes"]["stage-names"]["question"])
        self.assertEqual(board["links"], [[PULL, "_blank", "noopener noreferrer"], [SESSION, "_blank", "noopener noreferrer"]])
        self.assertIn("seen N min agoaccount-1 74 %2 messages, 1 not read yetpackage refused#44 draft, checks green", timeless(board["row"]))
        self.assertIn("1/2 wires the page (told N min ago)", timeless(found["lanes"]["skills-review-fix"]["row"]))
        self.assertIn("silent for N min", timeless(found["lanes"]["skills-perf"]["row"]))
        self.assertIn("no account left", found["lanes"]["core-broken"]["row"])

    def test_chromium_above_the_list_stand_the_open_rule_with_a_sign_the_step_and_each_account_with_its_share(self):
        alone, *others = shares(74.2, 100, None)
        write_list(self.kept, lanes(), 180, "", accounts=[{**alone, "by": "skills-board"}, *others], more=4)
        (found,) = self.driven([self.look(1366, 768, "notes", [])], "notes")
        self.fits(found)
        self.assertEqual(found["warned"], [["main is open in o/r (the rule is missing)", True]])
        self.assertEqual([timeless(note) for note in found["notes"][1:4]], ["main is closed in 1 repository, looked 3 h ago", "opening: at most five agents at once", "account-1 · 12 agents · 74 % of the week, measured N min ago by skills-board alone, resets in 2 d"])
        self.assertRegex(timeless(found["notes"][4]), r"^account-2 · 12 agents · full until \d+ \w+, \d\d:\d\d · asked to hand over N min ago$")
        self.assertEqual(found["notes"][5:], ["account-3 · 12 agents · not measured, so nobody asks it to hand over"])
        self.assertEqual({topic for topic, lane in found["lanes"].items() if "account-1 74 %" in lane["row"]}, {"skills-board"})
        self.assertTrue(found["head"].endswith(", 4 more pull requests not listed"), found["head"])

    def test_chromium_sixty_agents_fit_at_each_width_light_and_dark_and_the_last_one_is_reached_by_key(self):
        write_list(self.kept, crowd(), 180, "", accounts=shares(74.2, 100, 12, None, 81))
        hub = self.httpd.hub
        for theme in ("light", "dark"):
            hub.settings.put({**hub.settings.get(), "theme": theme}, hub.settings.get())
            for (width, _), found in zip(base.WIDTHS, self.driven([self.look(*size, f"crowd-{theme}", []) for size in base.WIDTHS], f"crowd-{theme}"), strict=True):
                with self.subTest(theme=theme, width=width):
                    self.fits(found)
                    self.assertEqual((len(found["lanes"]), found["last"]), (60, True))
                    self.assertEqual(timeless(found["head"]), "Cloud agents1 needs you2 silentmain not closed in 1 repository2 need an answer · 2 at the limit · 50 working · 1 handed over · 2 done · data N min old")
                    self.assertEqual(found["findings"], [f'worded-button: li button.linkish "{owner}"' for owner in ("Skills", "Stage")])

    def test_chromium_keyboard_folds_the_board_for_good_and_opens_a_lane_without_losing_the_focus(self):
        here = {"width": 1366, "height": 768, "wait": 300, "shot": None}
        take, read, past_orders = (probe(FOCUS).replace("@TAKE@", value) for value in ("head", "null", LAST_ORDER))
        started, folded, again, _, inside, opened, asked = self.driven([
            {**here, "url": f"{self.base}?keys#agents/orbit", "wait": 1500, "probe": take}, {**here, "keys": ["Enter"], "probe": read}, {**here, "url": f"{self.base}?again#agents/orbit", "wait": 1500, "probe": take},
            {**here, "keys": ["Enter"], "probe": past_orders}, {**here, "keys": ["Tab", "Tab"], "probe": read}, {**here, "keys": ["Enter"], "probe": read, "shot": str(OUT / "chromium-1366-opened.png")}, {**here, "keys": ["Tab"] * 5, "probe": read},
        ], "keys")
        self.assertEqual([(one["open"], one["tree"]) for one in (started, folded, again, inside)], [("true", True), ("false", False), ("false", False), ("true", True)])
        self.assertTrue(folded["at"].startswith("Cloud agents"), folded)
        self.assertEqual((inside["at"], inside["expanded"], inside["details"]), ("stage-login, details", "false", []))
        self.assertEqual((opened["at"], opened["expanded"]), ("stage-login, details", "true"))
        self.assertEqual(opened["details"], ["Now", "Goal", "Model", "Account", "Started", "Last push", "Status", "Messages", "Package", "Repository", "Branch", "Audit", "Session"])
        self.assertEqual(asked["at"], "Ask stage-login to hand over")

    def test_chromium_the_organigram_and_the_spawn_tree_give_the_open_board_its_room_and_take_it_back_once_it_folds(self):
        folder = self.projects / "-repo" / "s1" / "subagents"
        for number, suffix in itertools.product(range(40), ("meta.json", "jsonl")):
            shutil.copy(folder / f"agent-def.{suffix}", folder / f"agent-more{number}.{suffix}")
        here = {"width": 1366, "height": 768, "wait": 300, "shot": None}
        take, read = (probe(FOCUS).replace("@TAKE@", value) for value in ("head", "null"))
        for view in ("hierarchy", "tree"):
            with self.subTest(view=view):
                look = {**self.look(1366, 768, view, []), "url": f"{self.base}?{view}#agents/{view}"}
                opened, _, _, folded = self.driven([look, {**here, "probe": take}, {**here, "keys": ["Enter"], "probe": read}, {**here, "wait": 1500, "probe": look["probe"]}], view)
                self.assertNotIn("error", opened, opened)
                self.assertEqual([(one["tall"], one["wide"]) for one in (opened, folded)], [(False, False)] * 2)
                self.assertGreater(folded["stage"], opened["stage"])
                self.assertTrue(all(one["spare"] < 2 for one in (opened, folded)), (opened["spare"], folded["spare"]))

    def test_chromium_each_view_shows_every_cloud_agent_under_its_agent_at_each_width_and_none_moves_under_reduced_motion(self):
        hub = self.httpd.hub
        for theme, sizes, media in (("light", base.WIDTHS, []), ("dark", base.WIDTHS[1:2], REDUCED)):
            hub.settings.put({**hub.settings.get(), "theme": theme}, hub.settings.get())
            views = list(itertools.product(("orbit", "chord", "swimlane", "tree"), sizes))
            steps = [{**self.look(*size, f"cloud-{view}-{theme}", media), "url": f"{self.base}?{theme}-{view}-{size[0]}#agents/{view}", "probe": probe(VIEW)} for view, size in views]
            for (view, (width, _)), found in zip(views, self.driven(steps, f"views-{theme}"), strict=True):
                with self.subTest(theme=theme, view=view, width=width):
                    self.assertNotIn("error", found, found)
                    self.assertEqual((found["clouds"], found["signs"], found["wide"]), (owned(), len(lanes()), False))
                    self.assertEqual(found["rows"], sum(1 + len(lane["subagents"]) for lane in lanes()) if view == "tree" else 0)
                    self.assertTrue(not media or found["moving"] == 0, found)

    def test_chromium_the_3d_graph_holds_every_cloud_agent_and_its_search_opens_one_on_the_board(self):
        (found,) = self.driven([{**self.look(1366, 768, "cloud-3d", []), "url": f"{self.base}?3d#agents/3d", "probe": probe(FIND)}], "cloud-3d")
        self.assertEqual(found, {"clouds": len(lanes()), "label": "stage-login · Cloud agent of Stage, needs you", "at": "stage-login, details", "expanded": "true"})

    def test_chromium_enter_on_a_cloud_agent_in_a_view_unfolds_the_board_on_its_lane(self):
        here = {"width": 1366, "height": 768, "wait": 300, "shot": None}
        mark, opened = self.driven([{**here, "url": f"{self.base}?pick#agents/orbit", "wait": 1500, "probe": probe(PICK)}, {**here, "keys": ["Enter"], "probe": probe(FOCUS).replace("@TAKE@", "null")}], "pick")
        self.assertEqual(mark, {"at": "stage-login, Cloud agent of Stage, needs you", "tree": False})
        self.assertEqual((opened["open"], opened["tree"], opened["at"], opened["expanded"]), ("true", True, "stage-login, details", "true"))

    def test_chromium_the_switch_takes_the_cloud_agents_out_of_the_views_and_this_browser_keeps_the_choice(self):
        off, on = self.driven([{**self.look(1366, 768, name, []), "probe": probe(SWITCH), "shot": None} for name in ("off", "on")], "switch")
        every = len(lanes())
        self.assertEqual((off, on), ({"before": ["true", every], "after": ["false", 0]}, {"before": ["false", 0], "after": ["true", every]}))

    def test_chromium_the_page_comes_with_the_list_and_a_minute_later_reads_it_again_until_an_answer_arrives(self):
        (found,) = self.driven([{**self.look(1366, 768, "read", []), "probe": probe(READ), "shot": None}], "read")
        every = len(lanes())
        self.assertEqual(found, {"came": [0, every], "failed": [1, every], "read": [2, every], "rests": [2, every]})

    def test_chromium_a_cloud_agent_github_is_silent_on_says_since_when_and_the_line_counts_it(self):
        write_list(self.kept, [listed("stage-login"), listed("skills-perf", unread=True, read=time.time() - 720), listed("skills-plan", unread=True, pushed=None)], 0, "")
        self.around([], "one")
        (found,) = self.driven([self.look(390, 844, "silent", [])], "silent")
        self.fits(found)
        self.assertEqual(timeless(found["head"]), "Cloud agents3 working · data N min old, 2 without an answer from GitHub")
        rows = {topic: timeless(lane["row"]) for topic, lane in found["lanes"].items()}
        self.assertNotIn("no answer", rows["stage-login"])
        self.assertIn("no answer from GitHub for N minseen N min ago", rows["skills-perf"])
        self.assertIn("no answer from GitHub yet", rows["skills-plan"])

    def test_chromium_nothing_moves_under_reduced_motion_and_a_hub_without_a_list_says_so(self):
        (found,) = self.driven([self.look(1366, 768, "calm", REDUCED)], "calm")
        self.fits(found)
        self.assertEqual(found["moving"], 0)
        write_list(self.kept, [], 0, "")
        (none,) = self.driven([self.look(1366, 768, "none", [])], "none")
        self.fits(none)
        self.assertEqual((timeless(none["head"]), none["lanes"], none["switches"]), ("Cloud agentsmain not closed in 1 repositorydata N min old", {}, 0))
        (self.kept / "github" / RULES_FILE).unlink()
        (empty,) = self.driven([{**self.look(1366, 768, "empty", []), "probe": '({boards: document.querySelectorAll("#main .cloud-board:not([hidden])").length})', "shot": None}], "empty")
        self.assertEqual(empty, {"boards": 0})
        (self.kept / "github" / "cloud-agents.json").write_text("{", encoding="utf-8")
        (broken,) = self.driven([self.look(390, 844, "broken", [])], "broken")
        self.fits(broken)
        self.assertEqual((broken["head"], broken["lanes"]), ("Cloud agentsno list from the GitHub timer of this host", {}))
        self.assertEqual((found["switches"], broken["switches"]), (1, 0))


@needs_chromium
class TestCloudAnswer(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def test_chromium_the_answer_button_brings_the_card_up_and_one_passkey_hands_the_signed_words_to_the_runner(self):
        OUT.mkdir(parents=True, exist_ok=True)
        moment = {"day": 1, "time": "09:00"}
        self.httpd.hub.accounts.ledger.add({"provider": "Anthropic", "email": "one@example.org", "reset": moment, "resubscribe": "", "autorenew": True, "limit": None, "note": "account-1"})
        self.write_council({accounts.SESSION_ACCOUNTS: json.dumps({"session": "s1", "email": "one@example.org"}) + "\n"})
        write_list(self.kept, [listed("stage-login", state="needs you", questions=[asks(QUESTION)])], 180, "")
        (card,) = [item for item in self.snapshot()["inbox"] if item["kind"] == "decision"]
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?answer#agents/orbit", "wait": 1500, "probe": probe(ANSWER).replace("@ID@", card["id"]), "shot": str(OUT / "chromium-1366-answer.png")}
        with unittest.mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator())
            self.settle(lambda: any(job.get("kind") == CLOUD_JOB for job in self.httpd.hub.jobs.listed()))
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["hash"], "#tasks/match")
        self.assertIn(QUESTION, found["words"])
        (job,) = self.httpd.hub.jobs.listed()
        self.assertEqual(job["item"], signing.choice_item("cloud/stage-login", card["id"], QUESTION, "Yes", ""))


if __name__ == "__main__":
    unittest.main()
