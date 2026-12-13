from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
MODULES = ["page-constants.js", "page-reveal.js", "page-dom.js", "page-board.js", "page-composer.js"]
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const [dir, names] = [process.argv[1], JSON.parse(process.argv[2])];
class El {
  constructor(tag) { Object.assign(this, {tag, children: [], attrs: {}, dataset: {}, style: {}}); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  addEventListener() {}
}
const document = {
  currentScript: null, body: new El("body"),
  getElementById: () => Object.assign(new El("div"), {textContent: "[]"}),
  createElement: (tag) => new El(tag), createElementNS: (ns, tag) => new El(tag),
};
const context = {
  console, document, JSON, Math, Date, Intl, Promise, Set, Map, Number, String, Array, Object, RegExp, Boolean, Error,
  El, Node: El, Element: El, HTMLElement: El,
  window: {location: {hash: ""}, setTimeout: () => 0, matchMedia: () => ({matches: false})},
  state: {inbox: [], radio: [], silence: null}, ui: {}, settings: {},
};
const source = names.map((name) => fs.readFileSync(`${dir}/${name}`, "utf8")).join("\n");
const probe = `
const toggle = new El("button");
state.silence = null;
drawMayday(toggle);
const label = () => toggle.children[1].attrs.class === "cell-label" ? toggle.children[1].children[0] : null;
const idle = [toggle.attrs["aria-pressed"], label(), toggle.title];
state.silence = {since: 1, by: "Docs", text: "disk full"};
drawMayday(toggle);
const active = [toggle.attrs["aria-pressed"], label(), toggle.title];
JSON.stringify({idle, active, channels: CHANNELS.map(([id]) => id), titled: CHANNELS.every(([id]) => typeof CHANNEL_HINTS[id] === "string" && CHANNEL_HINTS[id].length > 0)});
`;
console.log(vm.runInNewContext(`${source}\n${probe}`, context));
"""


class TestSpeakCard(unittest.TestCase):
    def probe(self) -> dict:
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES), json.dumps(MODULES)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_toggle_reads_mayday_until_one_holds_the_radio_silent_then_cancel_mayday(self):
        out = self.probe()
        self.assertEqual(out["idle"][:2], ["false", "MAYDAY"])
        self.assertTrue(out["idle"][2].startswith("MAYDAY: "), out)
        self.assertEqual(out["active"], ["true", "Cancel mayday", "Cancel mayday: lift the radio silence so the agents write again; your passkey signs it"])

    def test_the_channel_select_holds_no_mayday_and_every_channel_keeps_its_hint_for_the_choice_buttons(self):
        out = self.probe()
        self.assertEqual(out["channels"], ["post", "call", "newsletter", "broadcast", "pan-pan", "security"])
        self.assertTrue(out["titled"], out)


if __name__ == "__main__":
    unittest.main()
