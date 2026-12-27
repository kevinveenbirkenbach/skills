from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
MODULES = ("kanban-marks.js", "kanban.js", "github.js", "taskquery.js", "githubmatch.js", "view-store.js", "funnel.js", "cardtint.js", "hiddeneye.js", "expiry.js", "page-expiry.js")
MATCH_NAMES = (
    "MATCH_KINDS", "MATCH_STAMPS", "MATCH_PAGE", "HIDDEN_CARDS", "HIDDEN_KEPT", "lapsedCard", "greyStamp", "MATCH_SHOWS", "SHOW_GROUPS", "SHOW_STATES",
    "showState", "SHARED_CARD_KEYS", "sharedShown", "shownCard", "matchWidget", "matchHidden", "veilsShown", "veiledKeys", "toggleVeil", "cardKey", "decisionOf",
    "showSplit", "showCounts", "matchFunnelItems", "toggleShow", "dealt", "revealHidden", "showHiddenOnly",
)
REGISTERED = re.compile(r"^  Funnel\.section\(MATCH_PAGE, .*\);$", re.MULTILINE)
FRAME_NAMES = ("hiddenEye",)
PROBE = r"""
const vm = require("vm");
class El {
  constructor(tag, attrs, kids) {
    this.tag = tag;
    this.attrs = {};
    this.dataset = {};
    this.listeners = {};
    this.kids = kids;
    for (const [key, value] of Object.entries(attrs || {})) {
      if (key === "on") {
        Object.assign(this.listeners, value);
      } else if (value !== null && value !== undefined && value !== false) {
        this.attrs[key] = value === true ? "" : String(value);
      }
    }
    this.hidden = Object.hasOwn(this.attrs, "hidden");
    this.title = this.attrs.title || "";
  }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  replaceChildren(...kids) { this.kids = kids; }
  set textContent(value) { this.kids = [String(value)]; }
  get textContent() { return this.kids.map((kid) => (kid instanceof El ? kid.textContent : typeof kid === "string" ? kid : "")).join(""); }
  click() { this.listeners.click({stopPropagation: () => null}); }
}
const sandbox = {
  STORE: {hiddenCards: "kvb-orchestrator.match-hidden-cards"},
  storage: {},
  draws: 0,
  queries: [],
  out: {},
  matchView: {decisions: new Map(), dom: null, counts: null, passing: null, hiddenOnly: false, revealed: false},
  taskView: {q: "status:open agent:Main"},
  taskQueryContext: () => ({me: "Operator", stale: () => false, running: () => false}),
  agentRowShown: () => true,
  document: {getElementById: () => ({textContent: JSON.stringify({funnel: {widgets: {}}})})},
  setTimeout: () => 0,
  clearTimeout: () => null,
  named: (label, hint) => ({title: hint, "aria-label": label}),
  icon: (name) => ({icon: name}),
};
sandbox.h = (tag, attrs, ...kids) => new El(tag, attrs, kids.flat().filter((kid) => kid !== null && kid !== undefined && kid !== false));
sandbox.stored = (key, fallback) => (Object.hasOwn(sandbox.storage, key) ? JSON.parse(sandbox.storage[key]) : fallback);
sandbox.keep = (key, value) => {
  sandbox.storage[key] = JSON.stringify(value);
  return true;
};
sandbox.setTaskQuery = (text) => {
  sandbox.queries.push(text);
  sandbox.taskView.q = text;
};
vm.runInNewContext(require("fs").readFileSync(0, "utf8"), sandbox);
vm.runInNewContext(`
  const card = (id, agent) => ({id, kind: id.split(":")[0], title: id, hash: "h-" + id, agent, blocked: "", stale: false});
  const deck = [card("ask:1", "Main"), card("ask:2", "Main"), card("commit:3", "Main"), card("ask:4", "Main")];
  const eye = hiddenEye("match", {reveal: revealHidden, only: showHiddenOnly});
  const [reset, count] = eye.root.kids;
  globalThis.drawMatch = () => {
    draws += 1;
    const split = showSplit(deck, matchHidden(), veilsShown() ? null : veiledKeys());
    matchView.hiddenOnly = matchView.hiddenOnly && split.hidden > 0;
    matchView.revealed = matchView.revealed && split.hidden > 0;
    out.deck = dealt(split, matchView.hiddenOnly, matchView.revealed).map((one) => one.id);
    out.split = {hand: split.hidden - split.filtered, filtered: split.filtered};
    eye.paint(split.hidden - split.filtered, matchView.hiddenOnly, split.filtered, matchView.revealed);
  };
  const look = () => ({state: eye.root.dataset.state, icon: reset.kids[0].icon, eyeTip: reset.title, eyeLabel: reset.attrs["aria-label"], eyeOff: reset.attrs["aria-disabled"],
    eyePressed: reset.attrs["aria-pressed"], countShown: !count.hidden, count: count.textContent, countTip: count.title, pressed: count.attrs["aria-pressed"], page: eye.root.attrs["data-page"], deck: out.deck});
  drawMatch();
  out.none = look();
  reset.click();
  count.click();
  out.noneClicked = {...look(), draws, stored: storage[STORE.hiddenCards] || null};
  toggleVeil(deck[0]);
  toggleVeil(deck[2]);
  out.hidden = look();
  count.click();
  out.only = {...look(), stored: JSON.parse(storage[STORE.hiddenCards])};
  count.click();
  out.back = {...look(), stored: JSON.parse(storage[STORE.hiddenCards])};
  count.click();
  toggleShow("ask");
  drawMatch();
  out.filtered = {...look(), split: out.split};
  reset.click();
  out.reset = {...look(), stored: JSON.parse(storage[STORE.hiddenCards]), shows: [...matchHidden()], only: matchView.hiddenOnly, queries: [...queries]};
  reset.click();
  out.again = {...look(), stored: JSON.parse(storage[STORE.hiddenCards]), shows: [...matchHidden()]};
  reset.click();
  count.click();
  out.countEnds = {...look(), revealed: matchView.revealed};
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""
UNIT_PROBE = r"""
const vm = require("vm");
const eye = vm.runInNewContext(`${process.argv[1]}\nHiddenEye;`, {});
const out = {
  looks: [eye.look(0, false, 0, false), eye.look(0, true, 0, false), eye.look(2, false, 0, false), eye.look(2, true, 0, false)].map((one) => [one.name, one.icon, one.tip, one.count, one.pressed]),
  filtered: [eye.look(0, false, 1455, false), eye.look(1, false, 1455, false), eye.look(0, false, 1455, true), eye.look(0, true, 1455, false)].map((one) => [one.name, one.icon, one.tip, one.count, one.pressed, one.revealed]),
  clicks: [[eye.EYE, 2, false], [eye.EYE, 2, true], [eye.COUNT, 2, false], [eye.COUNT, 2, true], [eye.EYE, 0, false], [eye.COUNT, 0, false]].map(([target, hidden, only]) => eye.click(target, hidden, only, 0, false)),
  filterClicks: [[eye.EYE, false], [eye.EYE, true], [eye.COUNT, true]].map(([target, revealed]) => eye.click(target, 0, false, 1455, revealed)),
};
try {
  eye.click("label", 2, false, 0, false);
  out.unknown = "accepted";
} catch (error) {
  out.unknown = error.message;
}
console.log(JSON.stringify(out));
"""


def extracted(source: str, names: tuple[str, ...]) -> str:
    parts = []
    for name in names:
        found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found")
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    return "\n".join(parts)


def read(name: str, changes: dict[str, tuple[str, str]]) -> str:
    text = (TEMPLATES / name).read_text(encoding="utf-8")
    if name in changes:
        old, new = changes[name]
        if old not in text:
            raise AssertionError(f"{name} lost {old!r}")
        text = text.replace(old, new, 1)
    return text


def probed(changes: dict[str, tuple[str, str]] | None = None) -> dict:
    """Args:
        changes: per template file an (old, new) replacement applied once, a negative control; None for the templates as
            they are.

    Returns:
        What PROBE found driving the Match deck through the hidden eye of page-frame.js.
    """
    changes = changes or {}
    modules = "\n".join(read(name, changes) for name in MODULES)
    match = read("page-match.js", changes)
    registered = REGISTERED.search(match)
    if registered is None:
        raise AssertionError("page-match.js lost its funnel registration")
    script = f"{modules}\n{extracted(match, MATCH_NAMES)}\n{registered.group(0)}\n{extracted(read('page-frame.js', changes), FRAME_NAMES)}"
    done = subprocess.run(["node", "-e", PROBE], input=script, capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def unit_probed(changes: dict[str, tuple[str, str]] | None = None) -> dict:
    """Args:
        changes: as for probed(), applied to hiddeneye.js only.

    Returns:
        What UNIT_PROBE found asking HiddenEye.look() and HiddenEye.click().
    """
    done = subprocess.run(["node", "-e", UNIT_PROBE, read("hiddeneye.js", changes or {})], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def route_problems(data: dict) -> list[str]:
    """Args:
        data: what PROBE found.

    Returns:
        Every broken promise of the two click routes: the count shows only the hidden cards and returns without
        unhiding any, the eye shows every card with every filter and card eye kept and the next click hides them again.
    """
    found = []
    if data["only"]["deck"] != ["ask:1", "commit:3"] or data["only"]["stored"] != ["ask:1@h-ask:1", "commit:3@h-commit:3"] or data["only"]["count"] != "2":
        found.append("the count click did not show only the two hidden cards while keeping them hidden")
    if data["back"]["deck"] != ["ask:2", "ask:4"] or data["back"]["pressed"] != "false" or data["back"]["count"] != "2":
        found.append("the second count click did not return to the normal deck")
    reset = data["reset"]
    if reset["state"] != "shown" or reset["deck"] != ["ask:1", "ask:2", "commit:3", "ask:4"] or reset["count"] != "4" or reset["shows"] != ["ask"] or len(reset["stored"]) != 2 or reset["queries"]:
        found.append("the eye click did not show every card with the filters kept")
    if data["again"]["state"] != "hidden" or data["again"]["deck"] != [] or data["again"]["shows"] != ["ask"] or data["again"]["count"] != "4":
        found.append("the second eye click did not hide the filtered cards again")
    return found


@unittest.skipUnless(shutil.which("node"), "no node")
class TestHiddenEyeModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = unit_probed()

    def test_the_three_states_of_221(self):
        self.assertEqual(self.data["looks"], [
            ["none", "bi-eye", "Nothing hidden", "", False],
            ["none", "bi-eye", "Nothing hidden", "", False],
            ["hidden", "bi-eye-slash", "Unhide", "2", False],
            ["only", "bi-eye-slash", "Unhide", "2", True],
        ])

    def test_the_filtered_cards_count_and_the_eye_shows_them_open(self):
        self.assertEqual(self.data["filtered"], [
            ["hidden", "bi-eye-slash", "Unhide", "1455", False, False],
            ["hidden", "bi-eye-slash", "Unhide", "1456", False, False],
            ["shown", "bi-eye", "Hide again", "1455", False, True],
            ["only", "bi-eye-slash", "Unhide", "1455", True, False],
        ])

    def test_negative_control_the_old_look_says_nothing_hidden_under_active_filters(self):
        old = unit_probed({"hiddeneye.js": ("const total = hidden + filtered;", "const total = hidden;")})
        self.assertEqual(old["filtered"][0][:2], ["none", "bi-eye"])

    def test_the_eye_reveals_the_count_switches_and_nothing_hidden_changes_nothing(self):
        self.assertEqual(self.data["clicks"], [
            {"reveal": True, "only": False}, {"reveal": True, "only": False},
            {"reveal": False, "only": True}, {"reveal": False, "only": False},
            {"reveal": False, "only": False}, {"reveal": False, "only": False},
        ])

    def test_filtered_cards_alone_make_the_eye_switch_in_and_out(self):
        self.assertEqual(self.data["filterClicks"], [{"reveal": True, "only": False}, {"reveal": False, "only": False}, {"reveal": False, "only": True}])

    def test_an_unknown_click_target_is_refused(self):
        self.assertIn("eye or count", self.data["unknown"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestHiddenEyeOnMatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_nothing_hidden_shows_the_grey_eye_without_a_count_and_its_clicks_change_nothing(self):
        none = {"state": "none", "icon": "bi-eye", "eyeTip": "Nothing hidden", "eyeLabel": "Nothing hidden", "eyeOff": "true", "eyePressed": "false", "countShown": False, "count": "",
                "countTip": "Nothing hidden", "pressed": "false", "page": "match", "deck": ["ask:1", "ask:2", "commit:3", "ask:4"]}
        self.assertEqual(self.data["none"], none)
        self.assertEqual(self.data["noneClicked"], {**none, "draws": 1, "stored": None})

    def test_hidden_cards_show_the_slashed_eye_and_the_count_both_tipped_unhide(self):
        self.assertEqual(self.data["hidden"], {"state": "hidden", "icon": "bi-eye-slash", "eyeTip": "Unhide", "eyeLabel": "Unhide", "eyeOff": "false", "eyePressed": "false", "countShown": True,
                                               "count": "2", "countTip": "Unhide", "pressed": "false", "page": "match", "deck": ["ask:2", "ask:4"]})

    def test_the_count_shows_only_the_hidden_cards_and_a_second_click_returns(self):
        self.assertEqual({key: self.data["only"][key] for key in ("state", "count", "pressed", "deck")}, {"state": "only", "count": "2", "pressed": "true", "deck": ["ask:1", "commit:3"]})
        self.assertEqual({key: self.data["back"][key] for key in ("state", "count", "pressed", "deck")}, {"state": "hidden", "count": "2", "pressed": "false", "deck": ["ask:2", "ask:4"]})

    def test_the_count_adds_the_cards_the_filter_hides_to_those_hidden_by_hand(self):
        self.assertEqual({key: self.data["filtered"][key] for key in ("state", "count", "deck", "split")},
                         {"state": "only", "count": "4", "deck": ["ask:1", "ask:2", "commit:3", "ask:4"], "split": {"hand": 1, "filtered": 3}})

    def test_the_eye_shows_every_card_and_keeps_every_filter(self):
        self.assertEqual({key: self.data["reset"][key] for key in ("state", "icon", "eyeTip", "eyePressed", "countShown", "count", "deck", "shows", "only", "queries")},
                         {"state": "shown", "icon": "bi-eye", "eyeTip": "Hide again", "eyePressed": "true", "countShown": True, "count": "4", "deck": ["ask:1", "ask:2", "commit:3", "ask:4"],
                          "shows": ["ask"], "only": False, "queries": []})
        self.assertEqual(self.data["reset"]["stored"], ["ask:1@h-ask:1", "commit:3@h-commit:3"])

    def test_the_next_eye_click_hides_the_filtered_cards_again(self):
        self.assertEqual({key: self.data["again"][key] for key in ("state", "icon", "eyePressed", "count", "deck", "shows")},
                         {"state": "hidden", "icon": "bi-eye-slash", "eyePressed": "false", "count": "4", "deck": [], "shows": ["ask"]})

    def test_the_count_ends_the_open_view(self):
        self.assertEqual({key: self.data["countEnds"][key] for key in ("state", "revealed", "pressed")}, {"state": "only", "revealed": False, "pressed": "true"})

    def test_the_routes_hold(self):
        self.assertEqual(route_problems(self.data), [])

    def test_negative_control_a_count_click_that_does_nothing_is_caught(self):
        broken = probed({"hiddeneye.js": ("{reveal: false, only: !only}", "{reveal: false, only: only}")})
        self.assertIn("the count click did not show only the two hidden cards while keeping them hidden", route_problems(broken))

    def test_negative_control_an_eye_that_keeps_the_filtered_deck_is_caught(self):
        broken = probed({"page-match.js": ("    if (revealed) {\n      return split.open;", "    if (revealed) {\n      return split.shown;")})
        self.assertIn("the eye click did not show every card with the filters kept", route_problems(broken))


if __name__ == "__main__":
    unittest.main()
