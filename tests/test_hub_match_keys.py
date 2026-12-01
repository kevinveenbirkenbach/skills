"""Exercise requirement 106: WASD decides on the Match deck, the arrows only scroll and switch files, Shift+D only on the release card."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
KEYBOARD = HUB / "templates" / "page-keyboard.js"
SHORTCUTS = HUB / "templates" / "shortcuts.js"
BLOCKS = ("frontFiles", "showFile", "matchMicro", "matchKey", "acceptRisks", "unreleasable", "releasePlan")
LINES = ("MATCH_KEYS", "MATCH_SCROLL_SHARE", "lapsedCard", "risky")
PROBE = r"""
const vm = require("vm");
const calls = [];
const body = {clientHeight: 400, scrollBy: (options) => calls.push(["scroll", options.top])};
const file = (path, open) => ({open, dataset: {path}, scrollIntoView: () => calls.push(["into", path])});
const article = (id, files) => ({dataset: {card: id}, querySelector: () => body, querySelectorAll: () => files});
const sandbox = {
  Shortcuts: require(process.argv[2]), calls, ui: {screen: "match"}, calm: {matches: true}, refusedIds: new Map(), expiredWords: () => "expired",
  matchView: {dom: {stack: {isConnected: true, querySelector: () => sandbox.front}}, front: null, release: null, files: {card: "", current: "", closed: []}},
  front: null,
  undoStep: () => calls.push(["undo"]), acceptCard: (card) => calls.push(["accept", card.id]), rejectCard: (card) => calls.push(["reject", card.id]),
  laterCard: (card) => calls.push(["later", card.id]), drawMatch: () => calls.push(["draw"]), toast: (title) => calls.push(["toast", title]),
};
vm.runInNewContext(process.argv[1], sandbox);
const run = (source) => vm.runInNewContext(source, sandbox);
const out = {};
const press = (key, shift = false) => {
  calls.length = 0;
  const taken = run(`matchKey(${JSON.stringify(key)}, ${shift})`);
  return {taken, calls: calls.map((call) => call.join(" "))};
};
const opened = (files) => files.filter((entry) => entry.open).map((entry) => entry.dataset.path);

out.map = run("({macro: MATCH_KEYS.macro, micro: MATCH_KEYS.micro})");

const card = {id: "review:1", kind: "review", blocked_kind: ""};
sandbox.matchView.front = card;
sandbox.front = article(card.id, []);
out.card = {};
for (const key of ["ArrowRight", "ArrowLeft", "ArrowUp", "ArrowDown", "d", "a", "w", "s", "D"]) {
  out.card[key] = press(key);
}
out.card["Shift+d"] = press("D", true);
out.card["Tab"] = press("Tab");
out.card["Shift+Tab"] = press("Tab", true);

const three = () => [file("one.py", false), file("two.py", true), file("three.py", false)];
let files = three();
sandbox.front = article("review:2", files);
out.next = {key: press("ArrowRight"), open: opened(files)};
files = three();
sandbox.front = article("review:3", files);
out.previous = {key: press("ArrowLeft"), open: opened(files)};
out.firstEdge = {key: press("ArrowLeft"), open: opened(files)};
out.close = {key: press("Tab"), open: opened(files), closed: [...sandbox.matchView.files.closed]};
out.closedNone = press("Tab");
out.reopen = {key: press("Tab", true), open: opened(files), current: sandbox.matchView.files.current};
out.reopenNone = press("Tab", true);
press("Tab");
files = three();
sandbox.front = article("review:4", files);
out.otherCard = {key: press("Tab", true), open: opened(files)};

const red = (id) => ({id, ref: id, kind: "commit", gate: "fail", blocked: "", blocked_kind: ""});
const picked = [[red("review:r1"), {verdict: "accept", risk: false}], [red("review:r2"), {verdict: "accept", risk: false}],
  [{id: "ask:1", ref: "ask:1", kind: "ask", blocked: "", blocked_kind: ""}, {verdict: "reject", risk: false}]];
sandbox.picked = picked;
sandbox.front = article("release", []);
sandbox.matchView.release = {
  accept: () => calls.push(["release"]), reject: () => calls.push(["stack"]), later: () => calls.push(["stack"]),
  acceptAll: () => sandbox.acceptRisks(sandbox.releasePlan(picked).held),
};
out.release = {};
for (const key of ["ArrowRight", "ArrowLeft", "ArrowUp", "ArrowDown", "d", "a", "w"]) {
  out.release[key] = press(key);
}
out.heldBefore = run("releasePlan(picked).held.length");
out.release["Shift+d"] = press("D", true);
out.after = run("({held: releasePlan(picked).held.length, lone: releasePlan(picked).lone.length, rest: releasePlan(picked).rest.length, verdicts: picked.map(([, decision]) => decision.verdict)})");
out.release.again = press("D", true);
console.log(JSON.stringify(out));
"""


def extracted() -> str:
    source = MATCH.read_text(encoding="utf-8")
    parts = []
    for name in BLOCKS:
        found = re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found in {MATCH}")
        parts.append(found.group(0))
    for name in LINES:
        found = re.search(rf"^  const {name} = .*;$", source, re.MULTILINE)
        if found is None:
            raise AssertionError(f"{name} not found in {MATCH}")
        parts.append(found.group(0))
    return "\n".join(part.replace("  const ", "  var ", 1) if part.startswith("  const ") else part for part in parts)


class TestMatchKeys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, extracted(), str(SHORTCUTS)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout)

    def test_the_map_keeps_the_arrows_micro_only_and_wasd_macro_only(self):
        macro, micro = self.data["map"]["macro"], self.data["map"]["micro"]
        self.assertEqual(macro, {"d": "accept", "a": "reject", "w": "later", "s": "undo", "o": "github", "m": "merge", "r": "read", "l": "labels", "Shift+d": "acceptAll"})
        self.assertEqual(set(micro), {"ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Tab", "Shift+Tab"})
        self.assertFalse(set(macro) & set(micro))
        self.assertFalse({"accept", "reject", "later", "undo", "acceptAll"} & set(micro.values()))

    def test_arrows_on_a_front_card_decide_nothing_and_up_down_scroll_its_body(self):
        card = self.data["card"]
        self.assertEqual(card["ArrowDown"], {"taken": True, "calls": ["scroll 100"]})
        self.assertEqual(card["ArrowUp"], {"taken": True, "calls": ["scroll -100"]})
        self.assertEqual(card["ArrowRight"], {"taken": False, "calls": []})
        self.assertEqual(card["ArrowLeft"], {"taken": False, "calls": []})

    def test_wasd_decide_skip_and_undo_as_before(self):
        card = self.data["card"]
        self.assertEqual([card[key]["calls"] for key in ("d", "a", "w", "s", "D")], [["accept review:1"], ["reject review:1"], ["later review:1"], ["undo"], ["accept review:1"]])

    def test_shift_d_and_tab_without_an_open_file_do_nothing_on_a_front_card(self):
        card = self.data["card"]
        self.assertEqual((card["Shift+d"], card["Tab"], card["Shift+Tab"]), ({"taken": False, "calls": []},) * 3)

    def test_with_file_two_of_three_open_right_opens_three_and_left_opens_one(self):
        self.assertEqual(self.data["next"], {"key": {"taken": True, "calls": ["into three.py"]}, "open": ["three.py"]})
        self.assertEqual(self.data["previous"], {"key": {"taken": True, "calls": ["into one.py"]}, "open": ["one.py"]})
        self.assertEqual(self.data["firstEdge"], {"key": {"taken": True, "calls": []}, "open": ["one.py"]})

    def test_tab_closes_the_open_file_and_shift_tab_reopens_it(self):
        self.assertEqual(self.data["close"], {"key": {"taken": True, "calls": []}, "open": [], "closed": ["one.py"]})
        self.assertEqual(self.data["closedNone"], {"taken": False, "calls": []})
        self.assertEqual(self.data["reopen"], {"key": {"taken": True, "calls": ["into one.py"]}, "open": ["one.py"], "current": "one.py"})
        self.assertEqual(self.data["reopenNone"], {"taken": False, "calls": []})

    def test_shift_tab_never_reopens_a_file_of_the_card_before(self):
        self.assertEqual(self.data["otherCard"], {"key": {"taken": False, "calls": []}, "open": ["two.py"]})

    def test_on_the_release_card_d_releases_a_and_w_return_to_the_stack_and_arrows_do_neither(self):
        release = self.data["release"]
        self.assertEqual([release[key]["calls"] for key in ("d", "a", "w")], [["release"], ["stack"], ["stack"]])
        self.assertEqual(release["ArrowDown"]["calls"], ["scroll 100"])
        for key in ("ArrowRight", "ArrowLeft"):
            self.assertEqual(release[key], {"taken": False, "calls": []}, key)

    def test_shift_d_on_the_release_card_accepts_every_waiting_risk_and_sends_no_release(self):
        self.assertEqual(self.data["heldBefore"], 2)
        self.assertEqual(self.data["release"]["Shift+d"], {"taken": True, "calls": ["draw"]})
        self.assertEqual(self.data["after"], {"held": 0, "lone": 2, "rest": 1, "verdicts": ["accept", "accept", "reject"]})
        self.assertEqual(self.data["release"]["again"], {"taken": True, "calls": ["toast Nothing waits for approval"]})

    def test_the_release_card_wires_shift_d_to_accept_risks_and_the_handler_passes_shift(self):
        source = MATCH.read_text(encoding="utf-8")
        self.assertIn("acceptAll: () => acceptRisks(plan.held)};", source)
        self.assertNotIn("releaseMatch", re.search(r"^  function acceptRisks\(.*?^  }$", source, re.MULTILINE | re.DOTALL).group(0))
        handler = KEYBOARD.read_text(encoding="utf-8")
        self.assertIn("matchKey(event.key, event.shiftKey)", handler)
        self.assertNotIn('startsWith("Arrow")', handler)


if __name__ == "__main__":
    unittest.main()
