from __future__ import annotations

import shutil
import unittest

from hub_support import HUB
from test_hub_queue_priority import node

FLOW_TIME = HUB / "templates" / "flowtime.js"
FLOW_CHART = HUB / "templates" / "page-flowchart.js"
PROBE = r"""
const fs = require("fs");
const [model, source] = process.argv.slice(1);
const FlowTime = require(model);
const fetched = [];
const summary = {all: {flow: {n: 3, p50: 5400, p85: 7200, p95: 9000}, efficiency: null, n: 3}};
const getJson = async (url) => {
  fetched.push(url);
  return {ok: true, status: 200, text: "", data: {summary}};
};
const none = () => null;
const build = new Function("FlowTime", "s", "h", "fixed", "burnAxis", "BURN", "stored", "keep", "getJson", "drawTasks", "state", "taskView", "lineHolders",
  `${fs.readFileSync(source, "utf8")}\nreturn {matchAnswers};`);
const api = build(FlowTime, none, none, String, none, {}, (key, fallback) => fallback, () => true, getJson, none, {}, {}, () => ({}));
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
(async () => {
  const node = {textContent: "stale"};
  const cards = [{kind: "commit"}, {kind: "ask"}, {kind: "command"}, {kind: "commit"}];
  api.matchAnswers(node, cards);
  const before = node.textContent;
  await settle();
  const after = node.textContent;
  api.matchAnswers(node, cards);
  const again = fetched.length;
  api.matchAnswers(node, [{kind: "decision"}]);
  const switched = node.textContent;
  await settle();
  const empty = {textContent: "x"};
  api.matchAnswers(empty, [{kind: "ask"}, {kind: "rule"}]);
  console.log(JSON.stringify({before, after, again, switched, fetched, empty: empty.textContent,
    kinds: [FlowTime.matchKinds(cards), FlowTime.matchKinds([]), FlowTime.matchKinds([null, {kind: "decision"}])],
    answers: [FlowTime.deckAnswer(summary), FlowTime.deckAnswer(null), FlowTime.deckAnswer({all: {flow: {p50: null}}})]}));
})();
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMatchDeckAnswer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(PROBE, str(FLOW_TIME), str(FLOW_CHART))

    def test_the_deck_head_shows_the_p50_answer_time_of_the_shown_kinds(self):
        self.assertEqual((self.data["before"], self.data["after"]), ("", "you answer in p50 1.5 h"))
        self.assertEqual(self.data["fetched"], ["/api/flow?kinds=row%2Ccommit", "/api/flow?kinds=decision"])
        self.assertEqual(self.data["again"], 1)

    def test_other_kinds_drop_the_old_answer_and_cards_without_a_flow_kind_show_none(self):
        self.assertEqual(self.data["switched"], "")
        self.assertEqual(self.data["empty"], "")
        self.assertEqual(self.data["kinds"], [["row", "commit"], [], ["decision"]])
        self.assertEqual(self.data["answers"], ["you answer in p50 1.5 h", "", ""])


if __name__ == "__main__":
    unittest.main()
