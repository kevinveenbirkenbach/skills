from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB
from test_hub_match_pr_links import extracted

TEMPLATES = HUB / "templates"
ADDRESS = "https://github.com/acme/tool/pull/7"
PROBE = r"""
const vm = require("vm");
const h = (tag, attrs, ...kids) => ({tag, attrs: {...attrs}, kids: kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== "")});
const context = vm.createContext({h, URL, CardText: require(process.argv[2]), UrlLinks: require(process.argv[3]), SignItems: {needText: () => ""}, revealed: String, revealedLines: String, strange: () => false, signedCommand: (card) => card.picked || card.command});
vm.runInContext(process.argv[1], context);
const text = (node) => (typeof node === "string" ? node : node.kids.map(text).join(""));
const links = (node) => (typeof node === "string" ? [] : [...(node.tag === "a" ? [[text(node), node.attrs.href]] : []), ...node.kids.flatMap(links)]);
const cards = JSON.parse(process.argv[4]);
console.log(JSON.stringify(cards.map((card) => {
  const parts = (context.reasonParts(context.restOfReason(card)) || {kids: []}).kids;
  return {text: parts.map(text), links: parts.flatMap(links), classes: parts.map((part) => part.attrs.class), title: vm.runInContext("rowTitle", context)(card), what: context.releasedWhat(card, {verdict: "accept"})};
})));
"""


def drawn(*cards: dict) -> list[dict]:
    """Args:
        cards: command cards.

    Returns:
        Per card what the page draws of its reason, and the title of its row.
    """
    match = (TEMPLATES / "page-match.js").read_text(encoding="utf-8")
    source = "\n".join([
        (TEMPLATES / "page-cardtext.js").read_text(encoding="utf-8"),
        extracted((TEMPLATES / "matchlayout.js").read_text(encoding="utf-8"), ("restOfReason", "reasonParts")),
        extracted(match, ("rowTitle", "startsCommand", "releasedWhat")),
    ])
    run = subprocess.run(
        ["node", "-e", PROBE, source, str(TEMPLATES / "cardtext.js"), str(TEMPLATES / "urllinks.js"), json.dumps([{"kind": "command", "command": "make ship", **card} for card in cards])],
        capture_output=True, text=True, check=False, timeout=60,
    )
    if run.returncode:
        raise AssertionError(re.sub(r"\s+", " ", run.stderr)[-600:])
    return json.loads(run.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMatchReason(unittest.TestCase):
    def test_a_named_link_in_a_reason_opens_with_a_click(self):
        [card] = drawn({"title": "Merge 7.", "reason": f"Merge [7]({ADDRESS}). Then nothing."})
        self.assertEqual(card["links"], [["7", ADDRESS]])
        self.assertEqual(card["text"], ["Merge 7 (github.com). Then nothing."])

    def test_the_reason_does_not_repeat_the_sentence_of_the_title(self):
        whole, cut, only = drawn(
            {"title": "Ship it.", "reason": "Ship it. It takes a minute."},
            {"title": "Ship it and…", "reason": "Ship it and wait."},
            {"title": "Ship it.", "reason": "Ship it."},
        )
        self.assertEqual((whole["text"], cut["text"], only["text"]), (["It takes a minute."], ["Ship it and wait."], []))

    def test_the_lines_of_a_reason_become_paragraphs_and_points_behind_the_title(self):
        [card] = drawn({"title": "Ship it.", "reason": "Ship it.\n\nOne minute.\n\nTAKES AWAY\n- nothing\n- no row"})
        self.assertEqual((card["text"], card["classes"]), (["One minute.", "TAKES AWAYnothingno row"], ["match-reason", "card-text"]))

    def test_a_card_without_a_reason_draws_none(self):
        self.assertEqual([card["text"] for card in drawn({"title": "make ship", "reason": "-"}, {"title": "make ship"})], [[], []])

    def test_a_row_keeps_its_title_until_another_command_is_picked(self):
        same, other = drawn({"title": "Ship it.", "reason": "Ship it."}, {"title": "Ship it.", "reason": "Ship it.", "picked": "make ship FAST=1"})
        self.assertEqual((same["title"], other["title"]), ("Ship it.", "make ship FAST=1"))

    def test_the_hover_text_of_a_decision_names_a_title_only_when_it_says_more_than_the_command(self):
        command = "make ship " + " ".join(f"part{index}" for index in range(40))
        cut, whole, said = (card["what"] for card in drawn({"title": f"{command[:90]}…", "command": command}, {"title": "make ship"}, {"title": "Ship it.", "reason": "Ship it.", "command": command}))
        self.assertEqual((cut, whole, said), (f"Accept\nCommand: {command}", "Accept\nCommand: make ship", f"Accept\nShip it.\nCommand: {command}"))

    def test_a_reason_of_a_list_and_more_paragraphs_stands_in_the_one_box_that_is_limited(self):
        drawing, = drawn({"title": "Ship it.", "reason": "- first\n- second\n\nA last word."})
        self.assertEqual((drawing["classes"], drawing["text"]), (["card-text"], ["firstsecondA last word."]))


if __name__ == "__main__":
    unittest.main()
