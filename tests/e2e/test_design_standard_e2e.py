from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_support import NAV

OUT = Path(os.environ.get("E2E_OUT") or Path(tempfile.gettempdir()) / "hub-306-shots")
WIDTHS = ((900, 900), (1440, 900))
FIXTURE_VIEW = "#tasks/list"
RULES = ("name-wraps", "overflow", "worded-button", "no-tooltip", "steers")
STEER_VIEW = "#resources/machine"
LEAVES = """
const N = require(process.argv[1]);
const tabs = N.TABS.flatMap(([tab]) => {
  const leaves = N.leaves(tab);
  return leaves.length ? leaves.map((leaf) => (tab === "stream" ? `#stream/${leaf}` : N.hashOf(tab, leaf))) : [`#${tab}`];
});
console.log(JSON.stringify([...new Set([...tabs, ...Object.keys(N.PANES).map((pane) => N.hashOf(pane, null))])]));
"""
DESIGN = r"""
  const NAMES = ".who, .match-who, .match-name, .agent-name, .org-name, .org-who, .org-holder, .master-name, .station-name, .cal-name, .task-id, .kanban-title, .branch-name, .flow-name, .path, .art-path, .fw-path, .review-file, .file-entry .name, .claude-rule-file, .data-store-name, .mic-chip-name";
  const CARDS = "li, tr, .card, [class*='-card'], .box, .home-tile, .popup-box, .sheet-box, .menu-box, dialog";
  const HOLDERS = `li, tr, [role="row"], [role="toolbar"], #page-tools, ${CARDS}`;
  const BUTTONS = 'button, summary, a.btn, [role="button"]';
  const CONTROLS = `${BUTTONS}, input:not([type="hidden"]), select, textarea, [role="tab"], [role="switch"], [role="checkbox"], [role="menuitem"], [role="option"]`;
  const SKIP = '#toasts, #tip, .sprite, [aria-hidden="true"]';
  const VIEW = "#main, #page-tools";
  const STEERS = 'input:not([type="hidden"]), select, textarea, button[class*="save"], [aria-label^="Save"]';
  const SHOWS = ["resources"];
  const graphemes = new Intl.Segmenter(undefined, {granularity: "grapheme"});
  const clipped = new Map();
  const clips = (node) => {
    if (!clipped.has(node)) {
      clipped.set(node, getComputedStyle(node).overflowX !== "visible");
    }
    return clipped.get(node);
  };
  const visible = (node) => node.getClientRects().length > 0 && node.checkVisibility({visibilityProperty: true}) && !node.closest(SKIP);
  const mask = (value) => String(value || "").replace(/\s+/g, " ").trim().replace(/\d+/g, "#").slice(0, 32);
  const tagOf = (node) => node.tagName.toLowerCase() + [...node.classList].filter((one) => !/^(cursor|picked|open|active|current|ended|fade|is-|has-)/.test(one)).slice(0, 2).map((one) => `.${one}`).join("");
  const keyOf = (node, label) => {
    const fixture = node.closest("[data-fixture]");
    if (fixture) {
      return `fixture:${fixture.dataset.fixture}`;
    }
    const holder = node.parentElement ? node.parentElement.closest(HOLDERS) : null;
    return `${holder ? `${tagOf(holder)} ` : ""}${tagOf(node)}${label === undefined ? "" : ` "${mask(label)}"`}`;
  };
  const lineCount = (node) => {
    const range = document.createRange();
    range.selectNodeContents(node);
    const rects = [...range.getClientRects()].filter((rect) => rect.width > 0.5 && rect.height > 0.5).sort((a, b) => a.top - b.top);
    let [count, bottom] = [0, -Infinity];
    for (const rect of rects) {
      if (rect.top >= bottom - 2) {
        count += 1;
        bottom = rect.bottom;
      } else {
        bottom = Math.max(bottom, rect.bottom);
      }
    }
    return count;
  };
  const burst = (node) => {
    const box = node.getBoundingClientRect();
    if (box.width < 0.5) {
      return null;
    }
    const card = node.parentElement ? node.parentElement.closest(CARDS) : null;
    let [cardCut, viewCut] = [false, false];
    for (let up = node.parentElement; up && up !== document.documentElement; up = up.parentElement) {
      if (clips(up)) {
        cardCut = cardCut || Boolean(card && (up === card || card.contains(up)));
        viewCut = viewCut || up.getBoundingClientRect().right <= innerWidth + 1;
      }
    }
    if (card && !cardCut && box.right > card.getBoundingClientRect().right + 1) {
      return "card";
    }
    return !viewCut && box.right > innerWidth + 1 ? "viewport" : null;
  };
  const shownText = (node) => String(node.innerText === undefined ? node.textContent : node.innerText).replace(/\s+/g, " ").trim();
  const iconed = (node) => node instanceof SVGElement || Boolean(node.querySelector("svg, img, canvas, .avatar, .bi, [class*='icon']")) || /\p{Extended_Pictographic}/u.test(shownText(node));
  const tipped = (node) => ["data-tip", "aria-label", "aria-labelledby", "title", "data-full-title"].some((attribute) => (node.getAttribute(attribute) || "").trim()) || Boolean(node.querySelector(":scope > title"));
  const designFindings = () => {
    const found = new Map();
    const add = (rule, node, key) => {
      const area = node && !node.closest(VIEW) ? "frame" : "view";
      found.set(`${rule}|${area}|${key}`, {rule, area, key});
    };
    all(NAMES).filter((node) => visible(node) && text(node) && lineCount(node) > 1).forEach((node) => add("name-wraps", node, keyOf(node)));
    const reported = new Set();
    all("*", document.body).forEach((node) => {
      if ((node.closest("svg") && node.tagName.toLowerCase() !== "svg") || !visible(node)) {
        return;
      }
      if (reported.has(node.parentElement)) {
        reported.add(node);
        return;
      }
      const edge = burst(node);
      if (edge) {
        reported.add(node);
        add("overflow", node, `${keyOf(node)} past the ${edge}`);
      }
    });
    if (document.documentElement.scrollWidth > innerWidth + 1) {
      add("overflow", null, "the view scrolls horizontally");
    }
    const main = document.getElementById("main");
    if (main.scrollWidth > main.clientWidth + 1) {
      add("overflow", null, "#main is wider than its frame");
    }
    all(BUTTONS).filter((node) => visible(node) && node.parentElement && node.parentElement.closest(HOLDERS)).forEach((node) => {
      const words = shownText(node);
      if ([...graphemes.segment(words)].length > 1 && /[\p{L}\p{N}]/u.test(words) && !iconed(node)) {
        add("worded-button", node, keyOf(node, words));
      }
    });
    all(CONTROLS).filter((node) => visible(node) && !tipped(node)).forEach((node) => add("no-tooltip", node, keyOf(node, shownText(node) || node.getAttribute("type") || node.getAttribute("placeholder") || "")));
    if (typeof Nav === "object" && SHOWS.includes(Nav.route(location.hash, 0).screen)) {
      all(VIEW).flatMap((root) => all(STEERS, root)).filter((node) => visible(node) && !node.closest("[data-view-choice]")).forEach((node) => add("steers", node, keyOf(node, node.getAttribute("aria-label") || node.getAttribute("type") || shownText(node))));
    }
    return [...found.values()];
  };
"""
FIXTURE = """
  const icon = '<svg class="bi" width="16" height="16" viewBox="0 0 16 16"><circle cx="8" cy="8" r="6"></circle></svg>';
  const row = (inner, extra) => `<li${extra || ""}>${inner}</li>`;
  const fixture = document.createElement("ul");
  fixture.innerHTML = [
    row('<span class="who" data-fixture="wrapped-name">Fixture agent with a very long name</span>'),
    row('<div data-fixture="overflow-row"></div>'),
    row('<button type="button" class="btn" data-fixture="worded-button" data-tip="Prune" aria-label="Prune">Prune</button>', ' role="toolbar"'),
    row(`<button type="button" class="btn" data-fixture="untipped-control">${icon}</button>`),
  ].join("");
  fixture.style.cssText = "list-style:none;margin:0;padding:0;overflow:visible";
  fixture.querySelectorAll("li").forEach((item) => {
    item.style.overflow = "visible";
  });
  fixture.querySelector('[data-fixture="wrapped-name"]').style.cssText = "display:inline-block;width:80px;white-space:normal;overflow:visible";
  fixture.querySelector('[data-fixture="overflow-row"]').style.cssText = "width:4000px;height:4px";
  document.getElementById("main").prepend(fixture);
  await sleep(150);
"""
PROBE = """(async () => {@HELPERS@@DESIGN@
  const shown = Boolean(await until(() => {
    if (typeof Nav !== "object") {
      return false;
    }
    const route = Nav.route(location.hash);
    return document.getElementById("main").getAttribute("aria-labelledby") === `tab-${route.screen}`;
  }, 8000));
  await until(() => {
    if (!shown) {
      return true;
    }
    const route = Nav.route(location.hash);
    const panel = route.screen === "rules" ? `#controls-${String(route.view).split("/").join("-")}:not([hidden])` : `#main [data-panel="${route.screen}/${route.view}"]`;
    return !route.view || document.querySelector(panel);
  }, 3000);
  await until(() => !(text(document.querySelector("#main .space-note")) || "").startsWith("Loading") && !all("#main .empty h2").some((title) => text(title).endsWith("…")), 8000);
  await sleep(800);
  @FIXTURE@
  return {shown, hash: location.hash, findings: await pagedAll(designFindings), revealed: window.e2eRevealed || null};
})()"""
FIXTURES = {"wrapped-name": "name-wraps", "overflow-row": "overflow", "worded-button": "worded-button", "untipped-control": "no-tooltip"}
REVEAL = """
  if (shown && SHOWS.includes(Nav.route(location.hash, 0).screen)) {
    const overview = document.querySelector("#page-tools .res-overview, #main .res-overview");
    if (overview && overview.getAttribute("aria-pressed") === "false") {
      overview.click();
    }
    const picks = () => all("#page-tools input[data-pick], #main input[data-pick]");
    picks().filter((box) => !box.checked).forEach((box) => {
      box.checked = true;
      box.dispatchEvent(new Event("change", {bubbles: true}));
    });
    const details = document.querySelector("#page-tools .res-metric-open, #main .res-metric-open");
    if (details && details.getAttribute("aria-pressed") !== "true") {
      details.click();
    }
    await until(() => document.querySelector("#main .res-metric:not([hidden])") && !document.querySelector("#main .res-panels > section.res-panel:not(.res-metric)[hidden]"), 4000);
    await sleep(600);
    window.e2eRevealed = {picks: picks().map((box) => [box.dataset.pick, box.checked]), metric: Boolean(document.querySelector("#main .res-metric:not([hidden])"))};
  }
"""
STEER_FIXTURE = """
  const steering = document.createElement("input");
  steering.type = "range";
  steering.dataset.fixture = "steering-input";
  steering.setAttribute("aria-label", "Fixture band");
  steering.setAttribute("data-tip", "Fixture band");
  document.getElementById("main").prepend(steering);
  await sleep(150);
"""
NAME_LINK = "deliberate: a name link reads as the agent or task name it opens"
CMD_CHIP = "deliberate: the command chip of 215 shows the command itself, whole on hover and click"
DIFF_HEAD = "deliberate: a diff head names its file and line counts, a click folds the file"
MATCH_HEAD = "deliberate: the Match card head stacks the big face over the one-line .match-name and the age"
ALLOWED: tuple[tuple[str, str, str, str], ...] = (
    ("name-wraps", "tasks-match", "article.card.match-card div.match-who", MATCH_HEAD),
    ("no-tooltip", "rules-schedules", "section.card code.cmd-chip \"systemctl --user start kvb-sched\"", CMD_CHIP),
    ("no-tooltip", "stream-all", "li.entry.k-ask code.cmd-chip.approve \"make deploy\"", CMD_CHIP),
    ("no-tooltip", "stream-all", "li.entry.k-review summary.diff-head \"M app.py +# -#\"", DIFF_HEAD),
    ("no-tooltip", "stream-arbeit", "li.entry.k-ask code.cmd-chip.approve \"make deploy\"", CMD_CHIP),
    ("no-tooltip", "stream-arbeit", "li.entry.k-review summary.diff-head \"M app.py +# -#\"", DIFF_HEAD),
    ("no-tooltip", "stream-fuer-dich", "li.entry.k-ask code.cmd-chip.approve \"make deploy\"", CMD_CHIP),
    ("no-tooltip", "stream-fuer-dich", "li.entry.k-review summary.diff-head \"M app.py +# -#\"", DIFF_HEAD),
    ("no-tooltip", "tasks-match", "li summary.diff-head \"● M app.py 🧾 +# -#\"", DIFF_HEAD),
    ("no-tooltip", "tasks-operator", "li.item.entry code.cmd-chip.approve \"make deploy\"", CMD_CHIP),
    ("no-tooltip", "tasks-operator", "li.item.entry summary.diff-head \"M app.py +# -#\"", DIFF_HEAD),
    ("worded-button", "agents-hierarchy", "li button.linkish.agent-link \"Docs\"", NAME_LINK),
    ("worded-button", "agents-hierarchy", "li button.linkish.agent-link \"Skills session\"", NAME_LINK),
    ("worded-button", "agents-hierarchy", "li button.linkish.agent-link \"Stage\"", NAME_LINK),
    ("worded-button", "agents-tree", "li button.linkish \"Docs\"", NAME_LINK),
    ("worded-button", "agents-tree", "li button.linkish \"Explore: look abc\"", NAME_LINK),
    ("worded-button", "agents-tree", "li button.linkish \"Explore: look def\"", NAME_LINK),
    ("worded-button", "agents-tree", "li button.linkish \"Maintainer\"", NAME_LINK),
    ("worded-button", "agents-tree", "li button.linkish \"Skills\"", NAME_LINK),
    ("worded-button", "agents-tree", "li button.linkish \"Stage\"", NAME_LINK),
    ("worded-button", "rules-schedules", "section.card code.cmd-chip \"systemctl --user start kvb-sched\"", CMD_CHIP),
    ("worded-button", "stream-all", "li.entry.k-ask code.cmd-chip.approve \"make deploy\"", CMD_CHIP),
    ("worded-button", "stream-all", "li.entry.k-review summary.diff-head \"M app.py +# -#\"", DIFF_HEAD),
    ("worded-button", "stream-arbeit", "li.entry.k-ask code.cmd-chip.approve \"make deploy\"", CMD_CHIP),
    ("worded-button", "stream-arbeit", "li.entry.k-review summary.diff-head \"M app.py +# -#\"", DIFF_HEAD),
    ("worded-button", "stream-fuer-dich", "li.entry.k-ask code.cmd-chip.approve \"make deploy\"", CMD_CHIP),
    ("worded-button", "stream-fuer-dich", "li.entry.k-review summary.diff-head \"M app.py +# -#\"", DIFF_HEAD),
    ("worded-button", "tasks-list", "li.task-row button.linkish \"Old line\"", NAME_LINK),
    ("worded-button", "tasks-list", "li.task-row button.linkish \"Show the merge flow in the hub\"", NAME_LINK),
    ("worded-button", "tasks-list", "li.task-row button.linkish \"Stage line\"", NAME_LINK),
    ("worded-button", "tasks-list", "li.task-row button.linkish \"Update the README\"", NAME_LINK),
    ("worded-button", "tasks-list", "li.task-row button.linkish \"git push\"", NAME_LINK),
    ("worded-button", "tasks-list", "li.task-row button.linkish \"make test\"", NAME_LINK),
    ("worded-button", "tasks-operator", "li.item.entry button.linkish.headline \"Bash\"", NAME_LINK),
    ("worded-button", "tasks-operator", "li.item.entry button.linkish.headline \"feat: orchestrator\"", NAME_LINK),
    ("worded-button", "tasks-operator", "li.item.entry code.cmd-chip.approve \"make deploy\"", CMD_CHIP),
    ("worded-button", "tasks-operator", "li.item.entry summary.diff-head \"M app.py +# -#\"", DIFF_HEAD),
    ("worded-button", "tasks-rasci", "tr button.linkish \"Old line\"", NAME_LINK),
    ("worded-button", "tasks-rasci", "tr button.linkish \"Show the merge flow in the hub\"", NAME_LINK),
    ("worded-button", "tasks-rasci", "tr button.linkish \"Stage line\"", NAME_LINK),
    ("worded-button", "tasks-rasci", "tr button.linkish \"Update the README\"", NAME_LINK),
    ("worded-button", "tasks-rasci", "tr button.linkish \"git push\"", NAME_LINK),
    ("worded-button", "tasks-rasci", "tr button.linkish \"make test\"", NAME_LINK),
)


def probe(fixture: str) -> str:
    """Args:
        fixture: the script that plants fixture elements before the check
            runs, "" for none.
    """
    return PROBE.replace("@HELPERS@", base.HELPERS).replace("@DESIGN@", DESIGN).replace("@FIXTURE@", fixture)


def caught(result: dict) -> dict[str, set[str]]:
    """Returns:
        Per planted fixture the rules whose findings name it.
    """
    found: dict[str, set[str]] = {}
    for finding in result["findings"]:
        if finding["key"].startswith("fixture:"):
            found.setdefault(finding["key"].split(" ")[0].removeprefix("fixture:"), set()).add(finding["rule"])
    return found


def leaf_routes() -> list[str]:
    """
    Returns:
        The hash of every leaf view of the navigation tree in nav.js, a tab without sub-views being its own leaf, plus
        the panes (Operator inbox, Match, Audit) the tree reaches through filters.
    """
    done = subprocess.run(["node", "-e", LEAVES, str(NAV)], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


def slug(route: str) -> str:
    return route.lstrip("#").replace("/", "-")


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestDesignStandard(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def walk(self, width: int, height: int, routes: list[str], fixture: str) -> list[dict]:
        steps = [{"width": width, "height": height, "url": f"{self.base}?{width}-{slug(route)}{route}", "wait": 1500, "probe": probe(fixture),
                  "shot": str(OUT / f"chromium-306-{width}-{slug(route)}{'-fixture' if fixture else ''}.png")} for route in routes]
        data = self.drive(steps, None)
        (OUT / f"chromium-306-{width}{'-fixture' if fixture else ''}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        return data["results"]

    def test_every_leaf_view_at_900_and_1440_keeps_names_on_one_line_inside_its_frame_with_symbol_buttons_and_tooltips(self):
        routes = leaf_routes()
        self.assertGreater(len(routes), 10, routes)
        found: dict[tuple[str, str, str], list[int]] = {}
        for width, height in WIDTHS:
            for route, result in zip(routes, self.walk(width, height, routes, ""), strict=True):
                with self.subTest(width=width, view=route):
                    self.assertNotIn("error", result or {"error": "no result"}, result)
                    self.assertTrue(result["shown"], result)
                for finding in result.get("findings", []):
                    view = "frame" if finding["area"] == "frame" else slug(route)
                    found.setdefault((finding["rule"], view, finding["key"]), []).append(width)
        (OUT / "chromium-306-findings.json").write_text(json.dumps(sorted([*key, widths] for key, widths in found.items()), indent=1), encoding="utf-8")
        allowed = {(rule, view, key) for rule, view, key, _ in ALLOWED}
        self.assertEqual(sorted(f"{rule} @ {view}: {key} {widths}" for (rule, view, key), widths in found.items() if (rule, view, key) not in allowed), [])
        self.assertEqual(sorted(entry for entry in allowed if entry not in found), [], "ALLOWED names an exception the views no longer show: delete it")

    def test_allowed_names_a_known_rule_and_a_reason_per_exception(self):
        for rule, view, key, reason in ALLOWED:
            with self.subTest(rule=rule, view=view, key=key):
                self.assertIn(rule, RULES)
                self.assertTrue(view and key and reason.strip())

    def test_a_wrapped_name_an_overflowing_row_a_worded_button_and_a_control_without_tooltip_are_each_caught(self):
        width, height = WIDTHS[-1]
        result = self.walk(width, height, [FIXTURE_VIEW], FIXTURE)[0]
        self.assertNotIn("error", result or {"error": "no result"}, result)
        self.assertEqual(caught(result), {name: {rule} for name, rule in FIXTURES.items()})

    def test_an_input_under_resources_is_caught_as_steering_and_the_same_input_under_another_tab_is_not(self):
        for width, height in WIDTHS:
            with self.subTest(width=width):
                planted, elsewhere = self.walk(width, height, [STEER_VIEW, FIXTURE_VIEW], REVEAL + STEER_FIXTURE)
                for result in (planted, elsewhere):
                    self.assertNotIn("error", result or {"error": "no result"}, result)
                    self.assertTrue(result["shown"], result)
                self.assertEqual(caught(planted), {"steering-input": {"steers"}})
                self.assertEqual(caught(elsewhere), {})

    def test_the_resources_leaves_with_every_panel_and_the_metric_card_shown_hold_no_steering_control(self):
        routes = [route for route in leaf_routes() if route.startswith("#resources")]
        self.assertIn(STEER_VIEW, routes)
        for width, height in WIDTHS:
            for route, result in zip(routes, self.walk(width, height, routes, REVEAL), strict=True):
                with self.subTest(width=width, view=route):
                    self.assertNotIn("error", result or {"error": "no result"}, result)
                    if route != STEER_VIEW:
                        picks = result["revealed"]["picks"]
                        self.assertGreater(len(picks), 1, result["revealed"])
                        self.assertEqual(([kind for kind, on in picks if not on], result["revealed"]["metric"]), ([], True), result["revealed"])
                    self.assertEqual([finding for finding in result["findings"] if finding["rule"] == "steers"], [])


if __name__ == "__main__":
    unittest.main()
