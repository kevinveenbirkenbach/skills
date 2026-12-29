from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
PROBE = r"""
const {readFileSync} = require("fs");
const [templates, given] = [process.argv[1], JSON.parse(process.argv[2])];
const [UrlLinks, CardText] = ["urllinks", "cardtext"].map((name) => require(`${templates}/${name}.js`));
class Node {
  constructor(tag) { this.tag = tag; this.attrs = {}; this.children = []; this.on = {}; }
  setAttribute(key, value) { this.attrs[key] = value; }
  addEventListener(name, run) { this.on[name] = run; }
  append(...children) { this.children.push(...children); }
}
const document = {createElement: (tag) => new Node(tag)};
const read = (name) => readFileSync(`${templates}/${name}`, "utf8");
const dom = read("page-dom.js");
const head = dom.slice(0, dom.indexOf("const icon ="));
const links = dom.slice(dom.indexOf("const PATH_ACTIONS"), dom.indexOf("const MENUS")).replace(/\/\*\*[^/]*$/, "");
const {questionParts} = new Function("document", "Node", "UrlLinks", "CardText", "NS", "revealed", "revealedLines", "ctxCopy", `${head}\n${links}\n${read("page-cardtext.js")}\nreturn {questionParts};`)(
  document, Node, UrlLinks, CardText, "svg", String, String, () => null);
const flat = (node) => (typeof node === "string" ? [] : [node, ...node.children.flatMap(flat)]);
const words = (node) => (typeof node === "string" ? node : node.children.map(words).join(""));
const drawn = questionParts(given.question, "h2", "match-title");
const nodes = drawn.flatMap(flat);
let stopped = 0;
nodes.filter((node) => node.attrs.class === "card-path").forEach((node) => node.on.click({stopPropagation: () => { stopped += 1; }}));
console.log(JSON.stringify({
  blocks: given.texts.map(CardText.blocks), words: given.lines.map(CardText.words), stopped,
  shape: drawn.map((node) => [node.tag, node.attrs.class]), text: drawn.map(words).join("\n"),
  tags: nodes.filter((node) => ["h3", "ol", "ul", "li", "p"].includes(node.tag)).map((node) => node.tag + (node.attrs.value || "")),
  hrefs: nodes.filter((node) => node.tag === "a").map((node) => node.attrs.href),
}));
"""
QUESTION = """The lab is up to date.

NEW IN THE LAB (28 December, about 13:30 UTC)
1. Shop: a new design.
   https://store.lab.example/
2. Slides, see /home/k/notes.md.

WHAT I CHECKED
Pages load without an error.
- no page is too wide
- the log is `/srv/lab/run.log:42`

What do you want to tell me?"""
FILES = {
    "see /home/k/notes.md.": ["/home/k/notes.md"],
    "(/srv/lab/run.log)": ["/srv/lab/run.log"],
    "`/etc/hosts:12` and /srv/a/b:3:4,": ["/etc/hosts", "/srv/a/b"],
    "a shortened /home/k/rep…": [],
    "the route /api/state": [],
    "https://a.example/home/k/x": [],
    "**/home/k/x**": [],
    "and/or /srv/": [],
}


@unittest.skipUnless(shutil.which("node"), "no node")
class TestCardText(unittest.TestCase):
    def probe(self, **given: object) -> dict:
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES), json.dumps({"question": "x", "texts": [], "lines": [], **given})], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_question_becomes_a_lead_with_headings_points_and_paragraphs_in_the_order_of_its_agent(self):
        found = self.probe(question=QUESTION)
        self.assertEqual(found["shape"], [["h2", "match-title"], ["div", "card-text"]])
        self.assertEqual(found["tags"], ["h3", "ol", "li1", "li2", "h3", "p", "ul", "li", "li", "p"])

    def test_every_word_of_the_question_is_still_there(self):
        found = self.probe(question=QUESTION)
        plain = QUESTION.replace("`", "")
        for mark in ("1. ", "2. ", "- "):
            plain = plain.replace(f"\n{mark}", "\n")
        self.assertEqual("".join(found["text"].split()), "".join(plain.split()))

    def test_addresses_and_files_open_and_a_click_on_a_file_reaches_nothing_around_it(self):
        found = self.probe(question=QUESTION)
        self.assertEqual(found["hrefs"], ["https://store.lab.example/", "vscode://file/home/k/notes.md", "vscode://file/srv/lab/run.log"])
        self.assertEqual(found["stopped"], 2)

    def test_only_a_whole_absolute_path_of_the_host_is_a_file(self):
        found = self.probe(lines=list(FILES))
        self.assertEqual([[part["path"] for part in parts if isinstance(part, dict) and "path" in part] for parts in found["words"]], list(FILES.values()))

    def test_words_between_two_stars_are_bold_and_a_pattern_of_folders_keeps_its_stars(self):
        globs = ["delete build/**/cache/** now", "delete **/cache/** now", "copy **.py and **.js", "a**b**c", "2 ** 3 ** 4"]
        found = self.probe(lines=["**Yes**, take (**this one**).", *globs])
        self.assertEqual([part["shown"] for part in found["words"][0] if isinstance(part, dict)], ["Yes", "this one"])
        self.assertEqual(found["words"][1:], [[line] for line in globs])

    def test_a_question_of_one_paragraph_stays_one_title(self):
        found = self.probe(question="May I merge pull request 7?")
        self.assertEqual((found["shape"], found["text"]), ([["h2", "match-title"]], "May I merge pull request 7?"))

    def test_the_numbers_of_the_agent_stay_and_a_sentence_with_short_capitals_is_no_heading(self):
        found = self.probe(texts=["3. third\n7. seventh", "OK?", "ABC 1", "## Next steps", "- one\n1. two"])
        numbered, short, letters, marked, mixed = found["blocks"]
        self.assertEqual([item["number"] for item in numbered[0]["items"]], [3, 7])
        self.assertEqual([short[0]["kind"], letters[0]["kind"], marked[0]["kind"], marked[0]["text"]], ["text", "text", "head", "Next steps"])
        self.assertEqual([block["ordered"] for block in mixed], [False, True])


if __name__ == "__main__":
    unittest.main()
