from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB, signing

TEMPLATES = HUB / "templates"
PAGE_FILES = ["page-constants.js", "page-reveal.js", "page-dom.js", "page-codebox.js", "page-allow-scope.js", "page-allow.js"]
MATCH_NAMES = ("commandBox", "signedCommand", "matchCard")
MULTI = "make test\n  --fast"
RAW = f"env GH_CONFIG_DIR=/tmp/gh gh api graphql {chr(0x1B)}[31m{chr(0x202E)}{chr(0x200B)}"
ENV_LINE = "env GH_CONFIG_DIR=/home/op/.config/gh NO_COLOR=1 gh run rerun 1 --failed --repo a/b"
PAGE = r"""const fs = require("fs");
const given = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
class FakeNode {
  constructor(tag) { Object.assign(this, {tag, attrs: {}, nodes: [], parent: null, listeners: {}, hidden: false, style: {setProperty() {}}, dataset: {}}); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return key in this.attrs ? this.attrs[key] : null; }
  hasAttribute(key) { return key in this.attrs; }
  removeAttribute(key) { delete this.attrs[key]; }
  append(...kids) { for (const kid of kids) { if (kid instanceof FakeNode) { kid.parent = this; } this.nodes.push(kid); } }
  replaceChildren(...kids) { this.nodes = []; this.append(...kids); }
  addEventListener(name, run) { (this.listeners[name] ||= []).push(run); }
  focus() {}
  get children() { return this.nodes.filter((kid) => kid instanceof FakeNode); }
  get textContent() { return this.nodes.map((kid) => (kid instanceof FakeNode ? kid.textContent : String(kid))).join(""); }
  get className() { return this.attrs.class || ""; }
  get classList() { return {add: () => null, remove: () => null, toggle: () => null, contains: (name) => this.className.split(" ").includes(name)}; }
}
const record = {suggest: []};
const stub = new Proxy(function () {}, {get: (target, key) => (key === Symbol.toPrimitive ? () => "" : key === Symbol.iterator ? [][Symbol.iterator].bind([]) : stub), apply: () => stub});
const provided = {
  document: {createElement: (tag) => new FakeNode(tag), createElementNS: (ns, tag) => new FakeNode(tag), getElementById: (id) => (id === "emoji-bases" ? {textContent: JSON.stringify(given.bases)} : new FakeNode("div")), querySelectorAll: () => [], addEventListener() {}},
  Node: FakeNode, Faces: {hash: () => 0},
  focusedOn: () => false, prDiffSections: () => [], waitClock: () => null, reviewSlot: () => null, matchPayload: () => null, greyStamp: () => null, markable() {}, paint() {},
  matchHead: () => new FakeNode("header"), matchDiffState: () => { const node = new FakeNode("div"); node.setAttribute("class", "match-diff-state"); return node; },
  fileBlock: (card, file) => { const node = new FakeNode("li"); node.setAttribute("class", "match-file"); node.append(file.path); return node; },
  sendJson: (path, body) => { record.suggest.push([path, body.ask]); return new Promise(() => null); },
};
const scope = new Proxy({}, {has: (target, key) => typeof key === "string" && (key in provided || !(key in globalThis)), get: (target, key) => (key === Symbol.unscopables ? undefined : key in provided ? provided[key] : stub)});
const page = new Function("scope", `with (scope) {\n${given.source}\nreturn {matchCard, allowSentence, allowEnv};\n}`)(scope);
const walk = (node) => (node instanceof FakeNode ? [node, ...node.nodes.flatMap(walk)] : []);
const classed = (name) => (node) => node.className.split(" ").includes(name);
const find = (root, test) => walk(root).find(test);
const label = (node) => node.className || node.tag;
const shape = (card) => {
  const article = page.matchCard(card);
  const code = find(article, classed("code-body"));
  const box = find(article, classed("match-command-box"));
  const head = box ? find(box, classed("match-command-head")) : null;
  const wand = find(article, (node) => node.hasAttribute("data-allow-similar"));
  return {
    order: code ? code.children.map(label) : null,
    box: box ? {aria: box.getAttribute("aria-label"), parts: box.children.map(label), head: head.children.map(label), label: head.children[0].textContent} : null,
    wand: wand ? {last: head.children[head.children.length - 1] === wand, inBox: walk(box).includes(wand), title: wand.getAttribute("title"), text: wand.textContent, icon: find(wand, (node) => node.tag === "use").getAttribute("href")} : null,
    texts: walk(article).flatMap((node) => node.nodes.filter((kid) => !(kid instanceof FakeNode)).map(String)).filter((text) => text.includes("Allow like this")),
    chip: box ? find(box, classed("match-command")).textContent : null,
    env: box && find(box, classed("match-env")) ? find(box, classed("match-env")).children.map((row) => row.children.map((cell) => [cell.tag, cell.textContent])) : null,
    wandClick: wand,
  };
};
(async () => {
  const out = {};
  const ask = {id: "c1", ref: "ask-9", kind: "ask", agent: "Stage", command: given.multi, directory: "/repo", warnings: [], files: [{path: "a.py"}, {path: "b.py"}]};
  const asked = shape(ask);
  asked.wandClick.listeners.click.forEach((run) => run({}));
  await new Promise((done) => setImmediate(done));
  delete asked.wandClick;
  out.ask = {...asked, suggest: record.suggest.splice(0)};
  const bare = shape({...ask, files: []});
  delete bare.wandClick;
  out.bare = bare;
  const command = shape({...ask, kind: "command", ref: "task-1"});
  delete command.wandClick;
  out.command = command;
  const raw = shape({...ask, raw: true, command: given.raw});
  delete raw.wandClick;
  out.raw = raw;
  const set = shape({...ask, command: given.env, env: [{name: "GH_CONFIG_DIR", value: "/home/op/.config/gh"}, {name: "NO_COLOR", value: "1"}]});
  delete set.wandClick;
  out.set = set;
  const sentence = page.allowSentence({agents: "every agent", date: "", env: {LANG: "x GH_CONFIG_DIR=/safe", TZ: "UTC"}, words: [{text: "make", classes: ["literal"]}], picks: ["literal"],
    data: {matched: 0, of: 0, command: "make", new: [], refused: []}});
  out.chips = walk(sentence[0]).filter((node) => node.hasAttribute("data-env-chip")).map((node) => node.textContent);
  const variables = page.allowEnv({LANG: "C"}, [{name: "HOME", reason: "no rule may cover it"}], () => null);
  out.envFields = walk(variables.node).filter((node) => node.hasAttribute("data-env")).map((node) => node.getAttribute("data-env"));
  out.envRefused = walk(variables.node).filter((node) => node.hasAttribute("data-refused-env")).map((node) => node.textContent);
  const nodes = page.allowSentence({agents: "every agent", date: "2026-12-12", env: {}, words: [{text: "make", classes: ["literal"]}], picks: ["literal"],
    data: {matched: 2, of: 5, command: "make lint", new: [{command: given.multi}, {command: "make x"}], refused: ["make y", "make z", "make w"]}});
  out.lines = nodes.filter(Boolean).filter((node) => node.tag === "ul").map((list) => [list.getAttribute("aria-label"), list.nodes.map((item) => ({
    kids: item.nodes.map((kid) => (kid instanceof FakeNode ? label(kid) : `text:${kid}`)), mark: item.children[0].textContent, chip: item.children[1].textContent, full: item.children[1].getAttribute("data-full"),
  }))]);
  console.log(JSON.stringify(out));
})().catch((error) => { console.error(error.stack); process.exit(1); });
"""


def extracted(source: str, names: tuple[str, ...]) -> str:
    """Args:
        source: a page-*.js template.
        names: its top-level functions to lift out.

    Returns:
        Their source, joined.
    """
    parts = []
    for name in names:
        found = re.search(rf"^  function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found")
        parts.append(found.group(0))
    return "\n".join(parts)


def probe(changes: dict[str, tuple[str, str]] | None = None) -> dict:
    """Args:
        changes: per template an (old, new) replaced once, for a negative control.

    Returns:
        What PAGE found drawing an ask card, an ask card without files, a command card, a raw ask card and the wizard's
        example lines.
    """

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if name in (changes or {}):
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    source = "\n".join([*(read(name) for name in PAGE_FILES), extracted(read("page-match.js"), MATCH_NAMES)])
    with tempfile.TemporaryDirectory() as scratch:
        harness, given = Path(scratch) / "harness.js", Path(scratch) / "given.json"
        harness.write_text(PAGE, encoding="utf-8")
        given.write_text(json.dumps({"source": source, "bases": sorted(signing.EMOJI_BASES), "multi": MULTI, "raw": RAW, "env": ENV_LINE}), encoding="utf-8")
        done = subprocess.run(["node", str(harness), str(given)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr.strip()[-3000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestCommandBox(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probe()

    def test_the_card_body_holds_the_command_box_then_the_divider_then_the_files(self):
        self.assertEqual(self.data["ask"]["order"], ["match-command-box", "match-command-divider", "match-files"])
        self.assertEqual(self.data["bare"]["order"], ["match-command-box", "match-command-divider", "match-diff-state"])
        self.assertEqual(self.data["command"]["order"], ["match-command-box", "match-command-divider", "match-files"])

    def test_the_box_is_labelled_command_and_holds_the_whole_wrapped_command(self):
        for kind in ("ask", "command"):
            with self.subTest(kind=kind):
                box = self.data[kind]["box"]
                self.assertEqual((box["aria"], box["label"], box["parts"]), ("Command", "Command", ["match-command-head", "cmd-chip match-command approve"]))

    def test_the_wand_sits_last_in_the_box_head_as_an_icon_and_opens_the_wizard_for_the_ask(self):
        ask = self.data["ask"]
        self.assertEqual(ask["box"]["head"], ["match-command-label", "btn small ghost icon-only match-allow"])
        self.assertEqual(ask["wand"], {"last": True, "inBox": True, "title": "Allow like this", "text": "", "icon": "#bi-magic"})
        self.assertEqual(ask["suggest"], [["/api/rules/suggest", "ask-9"]])

    def test_the_variables_a_command_sets_sit_above_the_command_each_name_with_its_value_and_a_card_without_has_none(self):
        found = self.data["set"]
        self.assertEqual(found["box"]["parts"], ["match-command-head", "match-env", "cmd-chip match-command approve"])
        self.assertEqual(found["env"], [[["dt", "GH_CONFIG_DIR"], ["dd", "/home/op/.config/gh"]], [["dt", "NO_COLOR"], ["dd", "1"]]])
        self.assertEqual((found["chip"], found["wand"]["title"]), (ENV_LINE, "Allow like this"))
        self.assertEqual((self.data["ask"]["env"], self.data["command"]["env"]), (None, None))

    def test_no_allow_similar_text_button_remains_and_a_command_card_has_no_wand(self):
        self.assertEqual((self.data["ask"]["texts"], self.data["command"]["texts"]), ([], []))
        self.assertIsNone(self.data["command"]["wand"])
        self.assertEqual(self.data["command"]["box"]["head"], ["match-command-label"])

    def test_a_raw_ask_card_has_no_wand_and_shows_its_whole_command_with_every_hidden_character_escaped(self):
        raw = self.data["raw"]
        self.assertEqual((raw["wand"], raw["box"]["head"]), (None, ["match-command-label"]))
        self.assertEqual(raw["chip"], "env GH_CONFIG_DIR=/tmp/gh gh api graphql ⟨U+001B⟩[31m⟨U+202E⟩⟨U+200B⟩")
        self.assertEqual(self.data["ask"]["chip"], MULTI)

    def test_each_wizard_example_is_its_mark_and_a_one_line_chip_on_the_same_line(self):
        lines = dict(self.data["lines"])
        self.assertEqual(list(lines), ["Allowed", "Refused"])
        self.assertEqual([line["mark"] for line in lines["Allowed"]], ["✅", "✅"])
        self.assertEqual([line["mark"] for line in lines["Refused"]], ["❌", "❌"])
        for line in lines["Allowed"] + lines["Refused"]:
            with self.subTest(line=line["full"]):
                self.assertEqual(line["kids"], ["allow-mark", "cmd-chip allow-example"])
                self.assertNotIn("\n", line["chip"])
        self.assertEqual((lines["Allowed"][0]["chip"], lines["Allowed"][0]["full"]), ("make test ⏎   --fast", MULTI))

    def test_negative_control_the_divider_after_the_files_breaks_the_order(self):
        data = probe({"page-match.js": ("[command, list, ...diffs]", "[list, command, ...diffs]")})
        self.assertEqual(data["ask"]["order"], ["match-files", "match-command-box", "match-command-divider"])

    def test_negative_control_the_old_text_button_beside_the_box_is_found(self):
        data = probe({"page-allow.js": ('...named(ALLOW_WAND), on: {click: () => openAllowWizard(card.ref)}}, icon("bi-magic"));', '...named(ALLOW_WAND), on: {click: () => openAllowWizard(card.ref)}}, icon("bi-magic"), "Allow like this");')})
        self.assertEqual(data["ask"]["texts"], ["Allow like this"])

    def test_the_rule_sentence_shows_one_chip_per_variable_with_its_value_quoted(self):
        self.assertEqual(self.data["chips"], ['LANG="x GH_CONFIG_DIR=/safe"', 'TZ="UTC"'])

    def test_negative_control_an_unquoted_value_reads_as_a_second_variable(self):
        data = probe({"page-allow.js": ("revealed(`${name}=${JSON.stringify(value)}`)", "revealed(`${name}=${value}`)")})
        self.assertEqual(data["chips"][0], "LANG=x GH_CONFIG_DIR=/safe")

    def test_the_wizard_offers_a_field_per_drafted_variable_and_lists_an_uncovered_one_with_its_reason_only(self):
        self.assertEqual((self.data["envFields"], self.data["envRefused"]), (["LANG"], ["HOME: no rule may cover it"]))

    def test_negative_control_without_the_variable_list_the_box_holds_only_head_and_command(self):
        data = probe({"page-match.js": ("const env = card.env || [];", "const env = [];")})
        self.assertEqual((data["set"]["box"]["parts"], data["set"]["env"]), (["match-command-head", "cmd-chip match-command approve"], None))

    def test_negative_control_an_example_in_the_approval_form_breaks_its_line(self):
        data = probe({"page-allow.js": ('commandChip(command, "allow-example")', 'commandChip(command, "allow-example approve")')})
        self.assertIn("\n", dict(data["lines"])["Allowed"][0]["chip"])


if __name__ == "__main__":
    unittest.main()
