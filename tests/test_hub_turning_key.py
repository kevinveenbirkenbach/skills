from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
MATCH = (TEMPLATES / "page-match.js", TEMPLATES / "page-released.js")
NAMES = ("MATCH_KINDS", "RELEASE", "RELEASE_TICK", "RELEASE_KEPT", "RELEASE_FADE", "matchAct", "releasedRows", "releasedRow", "releasePill", "releaseChip", "releaseCard")
PROBE = r"""
const vm = require("vm");
const ReleaseStates = require(process.argv[2]);
class El {
  constructor(tag, attrs, kids) { this.tag = tag; this.attrs = attrs; this.kids = kids; this.dataset = {}; }
  setAttribute(key, value) { this.attrs[key] = value; }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  shown() { return this.attrs["aria-hidden"] === "true" ? "" : this.kids.map((kid) => (kid instanceof El ? kid.shown() : String(kid))).join(""); }
}
const h = (tag, attrs, ...kids) => new El(tag, attrs || {}, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false && kid !== ""));
const sandbox = {
  ReleaseStates, h, out: {},
  matchView: {released: new Map(), releasing: false, release: null, lingers: 0, releaseTick: null, backlog: []},
  state: {inbox: []},
  keyOf: (item) => `${item.kind}:${item.id}`,
  window: {setTimeout: () => 0, clearTimeout: () => null},
  drawMatch: () => null,
  picked: [],
  decided: () => sandbox.picked,
  releasePlan: (pairs) => ({lone: [], rest: pairs, dismissals: [], gone: [], held: [], bad: []}),
  unreleasable: () => "",
  undoWords: () => "S undoes it",
  named: (label, hint) => ({title: hint || label, "aria-label": label}),
  Shortcuts: {hint: (key, hint) => hint},
  revealed: (words) => words,
  widenToggle: () => null,
  icon: (name, cls) => h("svg", {class: cls ? `bi ${cls}` : "bi", "data-icon": name, "aria-hidden": "true"}),
  glassFace: () => h("svg", {class: "match-glass-face", "aria-hidden": "true"}),
  agentFace: () => h("span", {class: "face"}),
  rowTitle: (card) => card.title,
  paint: () => null,
  draggable: () => null,
  overviewRow: (card) => h("li", {class: "match-decision", "data-card": card.id}),
};
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext(`
  const card = (id, kind) => ({id, ref: id, kind, title: id, agent: "Stage"});
  const accept = {verdict: "accept"};
  const commit = card("review:c", "commit");
  const command = card("operator:o", "command");
  const turning = (node) => node.all().some((kid) => String(kid.attrs.class || "").split(" ").includes("turning-key"));
  const looks = (node) => ({shown: node.shown().trim(), aria: node.attrs["aria-label"], title: node.attrs["data-tip"] || node.attrs.title, turning: turning(node)});
  const draw = () => {
    const {card: article, actions} = releaseCard([], 0, releasedRows());
    const button = actions.all().find((node) => String(node.attrs.class).includes("match-release"));
    const chips = article.all().filter((node) => String(node.attrs.class).includes("match-release-state"));
    return {button: looks(button), chips: chips.map(looks)};
  };

  picked = [[commit, accept], [command, accept]];
  out.idle = draw();
  [[commit, accept], [command, accept]].forEach(([c, d]) => matchView.released.set(c.id, {card: c, decision: d, phase: "key"}));
  out.key = draw();
  [commit, command].forEach((c) => { matchView.released.get(c.id).phase = "signed"; });
  state.inbox = [{kind: "operator", id: "o", job: {status: "running"}}];
  out.signed = draw();
`, sandbox);
const R = ReleaseStates;
const marks = (found) => [found.name, Boolean(found.iconOnly), found.label];
sandbox.out.states = {
  key: marks(R.rowState("key", true, null)),
  button: marks(R.buttonState(["key", "done"])),
  others: [R.rowState("signed", true, {job: null}), R.rowState("signed", true, {job: {status: "running"}}), R.rowState("signed", true, {job: {status: "done", code: 0}}),
    R.rowState("signed", true, {job: {status: "failed", code: 2}}), R.buttonState([]), R.buttonState(["runs"]), R.buttonState(["done"])].map(marks),
  label: R.ROWS.key.label,
};
console.log(JSON.stringify(sandbox.out));
"""


def extracted() -> str:
    source = "\n".join(path.read_text(encoding="utf-8") for path in MATCH)
    parts = []
    for name in NAMES:
        found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found in {MATCH}")
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    return "\n".join(parts)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestTurningKey(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, extracted(), str(TEMPLATES / "releasestates.js")], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.found = json.loads(done.stdout)

    def test_the_key_state_is_icon_only_and_keeps_its_label_for_aria(self):
        label = self.found["states"]["label"]
        self.assertTrue(label)
        self.assertEqual(self.found["states"]["key"], ["key", True, label])
        self.assertEqual(self.found["states"]["button"], ["key", True, label])

    def test_negative_control_no_other_state_is_icon_only(self):
        self.assertEqual([found[1] for found in self.found["states"]["others"]], [False] * 7)

    def test_the_release_button_shows_only_the_turning_key_while_the_passkey_is_pending(self):
        label = self.found["states"]["label"]
        self.assertEqual(self.found["key"]["button"], {"shown": "", "aria": label, "title": label, "turning": True})

    def test_every_row_chip_shows_only_the_turning_key_with_the_words_in_tooltip_and_aria(self):
        label = self.found["states"]["label"]
        self.assertEqual(self.found["key"]["chips"], [{"shown": "", "aria": label, "title": label, "turning": True}] * 2)

    def test_negative_control_the_other_states_keep_their_words_and_no_turning_key(self):
        self.assertEqual((self.found["idle"]["button"]["shown"], self.found["idle"]["button"]["aria"]), ("", "Release"))
        self.assertFalse(self.found["idle"]["button"]["turning"])
        self.assertTrue(self.found["signed"]["button"]["aria"])
        self.assertFalse(self.found["signed"]["button"]["turning"])
        self.assertTrue(all(chip["shown"] and not chip["turning"] for chip in self.found["signed"]["chips"]), self.found["signed"])


if __name__ == "__main__":
    unittest.main()
