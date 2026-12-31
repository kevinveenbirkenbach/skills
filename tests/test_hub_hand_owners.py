from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

DOM = HUB / "templates" / "page-dom.js"
MATCH = HUB / "templates" / "page-match.js"
LAYOUT = HUB / "templates" / "matchlayout.js"
REVEAL = HUB / "templates" / "page-reveal.js"
SIGNITEMS = HUB / "templates" / "signitems.js"
PROBE = r"""
const vm = require("vm");
const h = (tag, attrs, ...kids) => {
  const node = {tag, attrs: attrs || {}, kids: kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false), listeners: {}};
  node.addEventListener = (type, run) => { node.listeners[type] = run; };
  node.replaceChildren = (...fresh) => { node.kids = fresh; };
  return node;
};
const text = (node) => (typeof node === "string" ? node : node && node.kids ? node.kids.map(text).join("") : "");
const sandbox = {
  h, asWritten: h, handed: [], context: ["- card: review:9", "- row: operator/x"], document: {getElementById: () => ({textContent: "[]"})},
  named: (label) => ({"aria-label": label}), icon: () => null, caret: () => null, agentNames: () => ["Store", "Main 2.0", "Cosmos"], placeMenuBox: () => null,
  handTo: (who, words) => sandbox.handed.push([who, words]),
  MATCH_KINDS: {commit: ["Commit", "neutral", "bi-git"]}, matchTools: () => null, agentLink: (name) => name, matchAgent: (name) => name, ageWords: () => "", ScoreRing: {fromChips: () => null}, scoreRing: () => null,
  pill: () => null, prChips: () => null, placeRow: () => null, modeChip: () => null, fullSize: () => false, fronted: [], toFront: (id) => sandbox.fronted.push(id), drawMatch: () => null,
  SignItems: require(process.argv[2]),
};
vm.runInNewContext(process.argv[1], sandbox);
const run = (source) => vm.runInNewContext(source, sandbox);
const owners = run('handOwners("Release: left out", [["Store", "a: red gate"], ["", "row: gone"], ["Cosmos", "b: open"], ["Store", "c: open"]])');
const plain = run('handMenu("boom")');
const owned = run(`handMenu("boom", ${JSON.stringify(owners)})`);
const shape = [owned.tag, owned.kids.map((kid) => [kid.tag, kid.attrs["data-agent"] || "", text(kid)])];
let listed = [];
if (owned.tag === "span") {
  owned.kids[0].attrs.on.click();
  const menu = owned.kids[1];
  menu.open = true;
  menu.listeners.toggle();
  listed = menu.kids[1].kids.map((kid) => [kid.attrs["data-agent"], kid.attrs.class]);
  menu.kids[1].kids[0].attrs.on.click();
}
const lead = run('matchLead({kind: "commit", title: "fix: x", message: "fix: x\\n\\nbody\\rend", parent: "", metrics: []})');
const message = lead.find((kid) => kid && kid.attrs && kid.attrs.class === "commit-message");
const shownMessages = (card) => run(`matchLead(${JSON.stringify({kind: "ask", title: "Bash: env -C /w git commit -F m.txt", parent: "", metrics: [], ...card})})`).filter((kid) => kid && kid.attrs && kid.attrs.class === "commit-message").map(text);
const asks = {filed: shownMessages({message: "fix: filed\n\nbody\rend"}), plain: shownMessages({message: ""})};
const why = new Map([["review:a", ["fix(store): pass", "Reveal masked code before Grant (2 masked blocks to reveal): a.sh, b.py"]], ["operator:r", ["row", "red gate: accept its risk first (Shift+D)"]]]);
const [list, details] = run("leftOutList")(why, new Map([["review:a", "Store"]]));
const leftOut = list.kids.map((item) => item.kids[0].kids.map(text));
list.kids[0].kids[0].attrs.on.click();
const leftDetails = text(details.kids[1]);
const payloads = Object.fromEntries([["raw", true], ["plain", false]].map(([name, raw]) => [name, run(`matchPayload(${JSON.stringify({kind: "ask", raw, directory: "/w/a", warnings: []})})`).kids.map((kid) => [kid.attrs.class, text(kid)])]));
console.log(JSON.stringify({owners, plain: [plain.tag, text(plain)], owned: shape, listed, handed: sandbox.handed, message: text(message), asks, leftOut, fronted: sandbox.fronted, leftDetails, payloads, rawWords: sandbox.SignItems.RAW_WORDS}));
"""


def probed(dom: str) -> dict:
    """Args:
        dom: the text of page-dom.js, real or mutated.

    Returns:
        What PROBE found.
    """
    parts = [re.sub(r"^  const ", "var ", REVEAL.read_text(encoding="utf-8"), flags=re.MULTILINE)]
    parts += [re.search(rf"^  const {name} = .*;$", dom, re.MULTILINE).group(0) for name in ("strange", "handOwners")]
    parts.append("var handContexts = [() => context];")
    parts.append(re.search(r"^  function handText\(.*?^  }$", dom, re.MULTILINE | re.DOTALL).group(0))
    parts.append(re.search(r"^  function handMenu\(.*?^  }$", dom, re.MULTILINE | re.DOTALL).group(0))
    match = MATCH.read_text(encoding="utf-8") + "\n" + LAYOUT.read_text(encoding="utf-8")
    parts += [re.search(rf"^  function {name}\(.*?^  }}$", match, re.MULTILINE | re.DOTALL).group(0) for name in ("matchScore", "matchLead", "matchFacts", "matchHead", "leftOutList", "matchPayload")]
    source = "\n".join(part.replace("  const ", "var ", 1) if part.startswith("  const ") else part for part in parts)
    done = subprocess.run(["node", "-e", PROBE, source, str(SIGNITEMS)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestHandOwners(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = DOM.read_text(encoding="utf-8")
        cls.data = probed(cls.source)

    def test_each_named_agent_gets_only_its_own_lines_in_first_seen_order(self):
        self.assertEqual(self.data["owners"], [
            {"agent": "Store", "text": "Release: left out\na: red gate\nc: open"},
            {"agent": "Cosmos", "text": "Release: left out\nb: open"},
        ])

    def test_the_first_responsible_agent_is_one_preselected_button_beside_a_caret(self):
        self.assertEqual(self.data["owned"], ["span", [["button", "Store", "Store"], ["details", "", ""]]])

    def test_the_caret_lists_the_other_responsible_agents_first_then_the_rest(self):
        self.assertEqual(self.data["listed"], [["Cosmos", "btn small ghost hand-owner"], ["Main 2.0", "btn small ghost"]])

    def test_each_pick_hands_that_agent_only_its_own_lines(self):
        context = "\n\nContext:\n- card: review:9\n- row: operator/x"
        self.assertEqual(self.data["handed"], [["Store", f"Debug and fix: Release: left out\na: red gate\nc: open{context}"], ["Cosmos", f"Debug and fix: Release: left out\nb: open{context}"]])

    def test_without_owners_the_menu_stays_hand_to_an_agent(self):
        self.assertEqual(self.data["plain"], ["details", "Hand to an agent"])

    def test_a_commit_message_body_keeps_its_line_breaks_and_still_reveals_a_carriage_return(self):
        self.assertEqual(self.data["message"], "body⟨U+000D⟩end")

    def test_an_ask_card_shows_the_message_of_its_message_file_revealed_and_an_ask_without_one_shows_none(self):
        self.assertEqual(self.data["asks"], {"filed": ["fix: filed\n\nbody⟨U+000D⟩end"], "plain": []})

    def test_a_raw_ask_card_says_it_runs_exactly_as_typed_above_its_directory_and_a_plain_one_does_not(self):
        words = self.data["rawWords"]
        self.assertTrue(words)
        self.assertEqual(self.data["payloads"], {"raw": [["match-raw", words], ["match-directory", "/w/a"]], "plain": [["match-directory", "/w/a"]]})

    def test_the_left_out_notice_shows_one_short_line_per_card_and_keeps_the_full_reason_under_details(self):
        self.assertEqual(self.data["leftOut"], [["Store", "fix(store): pass", "2 masked blocks to reveal"], ["-", "row", "red gate"]])
        self.assertEqual(self.data["fronted"], ["review:a"])
        self.assertEqual(self.data["leftDetails"], "fix(store): pass: Reveal masked code before Grant (2 masked blocks to reveal): a.sh, b.py\nrow: red gate: accept its risk first (Shift+D)")

    def test_negative_control_without_owners_passed_the_menu_offers_no_preselection(self):
        mutated = self.source.replace("const [first, ...more] = owners;", "const [first, ...more] = [];", 1)
        self.assertNotEqual(mutated, self.source)
        self.assertEqual(probed(mutated)["owned"][0], "details")


if __name__ == "__main__":
    unittest.main()
