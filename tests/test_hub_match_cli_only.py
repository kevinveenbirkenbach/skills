from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest

from hub_case import HubCase
from hub_support import HUB

TEMPLATES = HUB / "templates"
MODULES = ("kanban-marks.js", "kanban.js", "github.js", "taskquery.js", "githubmatch.js", "view-store.js", "funnel.js", "cardtint.js", "expiry.js", "page-expiry.js")
MATCH_NAMES = (
    "MATCH_KINDS", "MATCH_STAMPS", "MATCH_PAGE", "HIDDEN_CARDS", "lapsedCard", "acceptsRunning", "DROP_KINDS", "droppable", "needsAction", "greyStamp", "CLI_HINT", "cliStamp",
    "MATCH_SHOWS", "SHOW_GROUPS", "SHOW_STATES", "showState", "SHARED_CARD_KEYS", "sharedShown", "shownCard", "waitsHidden", "matchWidget", "matchHidden", "cardKey", "decisionOf",
    "showSplit", "showCounts", "matchFunnelItems", "unreleasable",
)
SCREEN_NAMES = ("tasksBadgeWords", "queueRunCount", "drawTasksPill", "drawStatus")
REGISTERED = re.compile(r"^  Funnel\.section\(MATCH_PAGE, .*\);$", re.MULTILINE)
WHY = "Blocked in CLI: the hub runner cancelled it, as its reason says CLI ONLY; copy its command and run it with operator.py run in your terminal."
PROBE = r"""
const vm = require("vm");
const sandbox = {
  RELEASE: "release",
  STORE: {hiddenCards: "kvb-orchestrator.match-hidden-cards"},
  storage: {},
  document: {getElementById: () => ({hidden: true, alarm: "", replaceChildren: () => null, textContent: JSON.stringify({funnel: {widgets: {}}})})},
  window: {setTimeout: () => 0},
  setTimeout: () => 0,
  clearTimeout: () => null,
  matchView: {cards: null, order: [], decisions: new Map(), history: [], dom: null},
  taskView: {q: ""},
  taskQueryContext: () => ({me: "Operator", stale: () => false, running: () => false}),
  agentRowShown: () => true,
  refusedIds: new Map(),
  expiredWords: () => "expired 20:41, 3 minutes ago",
  drawMatch: () => null,
  copies: [],
  out: {},
  icon: (name) => ({tag: "svg", name}),
  drawAgentMode: () => null,
  drawNeedsBadge: () => null,
  drawLeakAlert: () => null,
  drawAgents: () => null,
  drawTitle: () => null,
  measure: () => null,
  HOOKS_RESTART: "",
  DEAF_RESTART: "",
  settings: {channels: {title: true}},
};
sandbox.stored = (key, fallback) => (Object.hasOwn(sandbox.storage, key) ? JSON.parse(sandbox.storage[key]) : fallback);
sandbox.keep = (key, value) => {
  sandbox.storage[key] = JSON.stringify(value);
  return true;
};
sandbox.copyButton = (text) => {
  sandbox.copies.push(text);
  return {tag: "button", copy: text};
};
sandbox.h = (tag, attrs, ...children) => ({tag, attrs: {...attrs}, children: children.flat().filter((child) => child !== null && child !== undefined)});
const badgeOf = (tagName) => ({tagName, attrs: {}, textContent: "", hidden: true, className: "", setAttribute(name, value) { this.attrs[name] = value; }});
sandbox.navButtons = new Map([["tasks", {badge: badgeOf("A"), running: badgeOf("A")}], ["agents", {badge: badgeOf("SPAN")}], ["artifacts", {badge: badgeOf("SPAN")}]]);
vm.runInNewContext(require("fs").readFileSync(0, "utf8"), sandbox);
vm.runInNewContext(`
  const card = (id, kind, extra) => ({id: kind + ":" + id, ref: id, kind, title: id, hash: "h-" + id, blocked: "", stale: false, agent: "Skills", ...extra});
  const cli = card("operator/swap", "command", {blocked: process_why, blocked_kind: "terminal", command: "sudo swapoff -a"});
  const queued = card("operator/q", "command", {blocked: "waits", blocked_kind: "queued", command: "true"});
  const free = card("c1", "commit");
  const deck = [free, cli, queued];
  const ids = (cards) => cards.map((one) => one.id);
  const setShow = (list) => ViewStore.start({funnel: {widgets: {"tasks/match": {show: list}}}});
  const stamp = greyStamp(cli);
  const node = cliStamp(cli);
  out.stamp = {key: stamp, word: MATCH_STAMPS[stamp], state: showState(cli), queued: showState(queued)};
  out.node = {tag: node.tag, kind: node.attrs["data-stamp"], title: node.attrs["data-tip"], label: node.attrs["aria-label"], words: node.children.filter((child) => typeof child === "string"), icon: node.children[0].name, copies};
  out.bare = cliStamp({...cli, blocked: "", command: ""}).attrs["data-tip"];
  out.needs = [needsAction(cli), needsAction(queued), needsAction(free)];
  out.release = [unreleasable(cli, {verdict: "accept"}), unreleasable(cli, {verdict: "reject"})];
  setShow([]);
  out.counts = showCounts(deck);
  out.byDefault = ids(showSplit(deck, matchHidden()).shown);
  setShow(["greyed"]);
  out.greyedOff = ids(showSplit(deck, matchHidden()).shown);
  setShow(["cli"]);
  out.cliOff = ids(showSplit(deck, matchHidden()).shown);
  out.warn = waitsHidden(deck, matchHidden());
  matchView.counts = showCounts(deck);
  out.state = Funnel.items("tasks/match", "show").filter((item) => item.group === "State").map((item) => [item.id, item.label, item.count, String(item.on)]);
  setShow([]);
  const tasks = navButtons.get("tasks").badge;
  const look = (badges, cli) => {
    state.badges = badges;
    Object.assign(state, {tasks_cli: cli, tasks_claude: 0});
    drawStatus();
    return [tasks.textContent, tasks.hidden, tasks.className, tasks.attrs["data-tip"], tasks.attrs["aria-label"]];
  };
  out.badge = {
    mixed: look({tasks: 5, agents: 0, artifacts: 0}, 2),
    only: look({tasks: 2, agents: 0, artifacts: 0}, 2),
    none: look({tasks: 3, agents: 0, artifacts: 0}, undefined),
    zero: look({tasks: 0, agents: 0, artifacts: 0}, 0),
  };
`.replace("process_why", JSON.stringify(process.argv[1])), sandbox);
console.log(JSON.stringify(sandbox.out));
"""


def extracted(source: str, names: tuple[str, ...]) -> str:
    parts = []
    for name in names:
        found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found")
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    return "\n".join(parts)


def probed(changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        changes: template name to (old, new), one replacement each, for the negative controls.

    Returns:
        What PROBE found over the CLI only parts of page-match.js and the Tasks badge of page-screens.js.
    """

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if name in changes:
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    match = read("page-match.js")
    registered = REGISTERED.search(match)
    if registered is None:
        raise AssertionError("page-match.js lost the Show section of the Match funnels")
    modules = "\n".join(read(name) for name in MODULES)
    script = f"var state = {{}};\n{modules}\n{extracted(match, MATCH_NAMES)}\n{registered.group(0)}\n{extracted(read('page-screens.js'), SCREEN_NAMES)}"
    done = subprocess.run(["node", "-e", PROBE, WHY], input=script, capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestCliOnlyCards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_a_terminal_card_is_stamped_cli_with_its_why_and_a_copy_of_its_command(self):
        self.assertEqual(self.data["stamp"], {"key": "terminal", "word": "NEEDS YOU IN CLI", "state": "cli", "queued": "greyed"})
        node = self.data["node"]
        self.assertEqual((node["tag"], node["kind"], node["words"], node["icon"], node["copies"]), ("span", "terminal", ["NEEDS YOU IN CLI"], "bi-terminal", ["sudo swapoff -a"]))
        self.assertEqual((node["title"], node["label"]), (WHY, f"Needs you in the CLI. {WHY}"))
        self.assertEqual(self.data["bare"], "Needs you in the CLI: the run waits for typed input; run it with operator.py run in your terminal")

    def test_a_cli_card_waits_on_the_operator_but_the_release_refuses_its_accept(self):
        self.assertEqual(self.data["needs"], [True, False, True])
        accept, reject = self.data["release"]
        self.assertTrue(accept.startswith("not possible now: Blocked in CLI"), accept)
        self.assertTrue(reject.startswith("not possible now: Blocked in CLI"), reject)

    def test_a_cli_card_shows_by_default_and_hides_only_when_cli_only_is_unticked(self):
        self.assertEqual(self.data["byDefault"], ["commit:c1", "command:operator/swap", "command:operator/q"])
        self.assertEqual(self.data["greyedOff"], ["commit:c1", "command:operator/swap"])
        self.assertEqual(self.data["cliOff"], ["commit:c1", "command:operator/q"])
        self.assertEqual(self.data["warn"], 1)

    def test_cli_only_is_its_own_state_item_with_its_count(self):
        self.assertEqual((self.data["counts"]["cli"], self.data["counts"]["greyed"]), (1, 1))
        self.assertEqual(self.data["state"][-1], ["cli", "CLI only", 1, "false"])
        self.assertEqual([row[0] for row in self.data["state"]], ["expired", "stale", "failed", "waiting", "greyed", "cli"])

    def test_the_tasks_badge_counts_cli_cards_and_its_tooltip_splits_them(self):
        badge = self.data["badge"]
        self.assertEqual(badge["mixed"], ["5", False, "badge urgent", "3 to decide · 2 CLI only: open Match", "5 open operator tasks: open Match"])
        self.assertEqual(badge["only"], ["2", False, "badge", "0 to decide · 2 CLI only: open Match", "2 open operator tasks: open Match"])
        self.assertEqual(badge["none"], ["3", False, "badge urgent", "3 to decide: open Match", "3 open operator tasks: open Match"])
        self.assertEqual(badge["zero"][:3], ["0", True, "badge"])

    def test_negative_control_cli_folded_into_greyed_hides_with_greyed_and_not_with_cli_only(self):
        found = probed({"page-match.js": ('terminal: "cli", blocked:', 'terminal: "greyed", blocked:')})
        self.assertEqual(found["greyedOff"], ["commit:c1"])
        self.assertIn("command:operator/swap", found["cliOff"])

    def test_negative_control_the_old_stamp_word_fails(self):
        found = probed({"page-match.js": ('terminal: "NEEDS YOU IN CLI", waiting:','terminal: "BLOCKED IN CLI", waiting:')})
        self.assertEqual(found["stamp"]["word"], "BLOCKED IN CLI")
        self.assertEqual(found["node"]["words"], ["BLOCKED IN CLI"])

    def test_negative_control_without_the_terminal_term_a_cli_card_needs_no_action(self):
        found = probed({"page-match.js": (' || card.blocked_kind === "terminal";', ";")})
        self.assertEqual(found["needs"], [False, False, True])

    def test_negative_control_without_tasks_cli_the_tooltip_has_no_split(self):
        found = probed({"page-screens.js": ("Math.min(count, Number(state.tasks_cli) || 0)", "0")})
        self.assertEqual(found["badge"]["mixed"][3], "5 to decide: open Match")
        self.assertEqual(found["badge"]["only"][2], "badge urgent")


class TestCliOnlyRows(HubCase):
    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.row = {"title": "sudo swapoff -a", "workdir": work.name, "description": "free swap", "check": "manual", "roles": {"Skills": "A", "Operator": "R"}}
        self.cli = {**self.row, "terminal": True, "cli_why": "its reason says CLI ONLY"}

    def cards(self) -> dict[str, dict]:
        status, _, body = self.get("/api/match")
        self.assertEqual(status, 200, body)
        return {card["ref"]: card for card in json.loads(body)["cards"] if card["kind"] == "command"}

    def counts(self) -> tuple[int, int]:
        state = self.snapshot()
        return state["badges"]["tasks"], state["tasks_cli"]

    def test_a_terminal_row_is_a_card_counted_in_the_tasks_badge_as_cli_only(self):
        self.write_council({"rasci.json": {"operator/swap": self.cli, "operator/free": self.row}})
        cards = self.cards()
        self.assertEqual(sorted(cards), ["operator/free", "operator/swap"])
        self.assertEqual(cards["operator/swap"]["blocked_kind"], "terminal")
        self.assertIn("its reason says CLI ONLY", cards["operator/swap"]["blocked"])
        self.assertEqual(self.counts(), (2, 1))

    def test_the_hub_refuses_to_approve_a_terminal_row(self):
        self.write_council({"rasci.json": {"operator/swap": self.cli}})
        card = self.cards()["operator/swap"]
        entry = {"kind": "operator", "id": "operator/swap", "verb": "approve", "label": "", "sha256": card["sha256"]}
        status, _, answer = self.post_json("/api/sign", {"items": [entry]}, self.guard(self.host))
        self.assertNotEqual(status, 200, answer)
        self.assertIn("operator/swap", self.cards())

    def test_negative_control_a_closed_terminal_row_is_neither_a_card_nor_counted(self):
        self.write_council({"rasci.json": {"operator/swap": {**self.cli, "status": "done"}, "operator/gone": {**self.cli, "status": "stopped"}}})
        self.assertEqual(self.cards(), {})
        self.assertEqual(self.counts(), (0, 0))

    def test_negative_control_a_runnable_row_counts_to_decide_and_not_as_cli_only(self):
        self.write_council({"rasci.json": {"operator/free": self.row}})
        self.assertEqual(self.counts(), (1, 0))


if __name__ == "__main__":
    unittest.main()
