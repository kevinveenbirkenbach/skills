from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
SCRIPTS = ("page-constants.js", "page-dom.js", "page-stream.js")
OUTCOME_WORDS = 'allowed: ["granted", "ok"], denied: ["declined", "bad"]'
OLD_WORDS = 'allowed: ["allowed", "ok"], denied: ["denied", "bad"]'
REASON = "run the gate first"
PROBE = r"""
const vm = require("vm");
class El {
  constructor(tag) {
    Object.assign(this, {tag, attrs: {}, kids: []});
  }
  setAttribute(key, value) {
    this.attrs[key] = String(value);
  }
  getAttribute(key) {
    return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null;
  }
  addEventListener() {}
  append(...nodes) {
    this.kids.push(...nodes);
  }
  get textContent() {
    return this.kids.map((kid) => (kid instanceof El ? kid.textContent : String(kid))).join("");
  }
}
const document = {currentScript: null, createElement: (tag) => new El(tag), createElementNS: (ns, tag) => new El(tag)};
const context = vm.createContext({document, window: {matchMedia: () => ({matches: false})}, Node: El, Intl, revealed: String});
vm.runInContext(`${process.argv[1]}\nthis.extras = extras;\nthis.body = body;`, context);
const words = (nodes) => nodes.filter(Boolean).map((node) => node.textContent);
const reason = process.argv[2];
const ask = (status, extra) => ({kind: "ask", ref: {status, warnings: [], ...extra}});
console.log(JSON.stringify({
  granted: words(context.extras(ask("allowed", {}))),
  declined: {pills: words(context.extras(ask("denied", {reason}))), body: words(context.body(ask("denied", {reason})))},
  open: words(context.extras(ask("pending", {}))),
  answered: words(context.extras({kind: "decision", ref: {status: "decided", choice: "Wait"}})),
  review: words(context.extras({kind: "review", ref: {status: "rejected"}})),
}));
"""


def shown(old: str = "", new: str = "") -> dict:
    """Args:
        old: a text of page-constants.js to replace once, for the negative control; "" for none.
        new: its replacement.

    Returns:
        The words the Stream's meta pills and body show for a granted, a declined, an open ask, an answered choice and a
        denied review.
    """
    texts = [(TEMPLATES / name).read_text(encoding="utf-8") for name in SCRIPTS]
    if old:
        if old not in texts[0]:
            raise AssertionError(f"page-constants.js lost {old!r}")
        texts[0] = texts[0].replace(old, new, 1)
    done = subprocess.run(["node", "-e", PROBE, "\n".join(texts), REASON], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestAskOutcomeWords(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = shown()

    def test_a_granted_ask_reads_granted_and_a_declined_one_declined_with_its_comment(self):
        self.assertEqual(self.data["granted"], ["granted"])
        self.assertEqual(self.data["declined"], {"pills": ["declined"], "body": [REASON]})

    def test_an_open_ask_reads_open_and_an_answered_choice_shows_its_pick(self):
        self.assertEqual((self.data["open"], self.data["answered"]), (["open"], ["decided", "Wait"]))

    def test_a_denied_review_keeps_its_own_word(self):
        self.assertEqual(self.data["review"], ["denied"])

    def test_negative_control_the_old_outcome_list_reads_allowed_and_denied(self):
        found = shown(OUTCOME_WORDS, OLD_WORDS)
        self.assertEqual((found["granted"], found["declined"]["pills"]), (["allowed"], ["denied"]))


if __name__ == "__main__":
    unittest.main()
