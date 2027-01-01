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
const drawn = questionParts(given.question, "h2", "match-title", given.agent);
const nodes = drawn.flatMap(flat);
let stopped = 0;
nodes.filter((node) => node.attrs.class === "card-path").forEach((node) => node.on.click({stopPropagation: () => { stopped += 1; }}));
console.log(JSON.stringify({
  blocks: given.texts.map(CardText.blocks), words: given.lines.map(CardText.words), stopped,
  shape: drawn.map((node) => [node.tag, node.attrs.class]), text: drawn.map(words).join("\n"),
  tags: nodes.filter((node) => ["h3", "ol", "ul", "li", "p"].includes(node.tag)).map((node) => node.tag + (node.attrs.value || "")),
  named: nodes.some((node) => node.attrs.class === "card-link"),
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
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES), json.dumps({"question": "x", "agent": "Ada", "texts": [], "lines": [], **given})], capture_output=True, text=True, timeout=60, check=False)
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

    def test_the_words_of_a_cloud_agent_stand_as_they_are_and_nothing_in_them_opens(self):
        question = "Port **80** of https://evil.example/a?\n\n# Yes\nSee [the plan](https://evil.example/) and /home/k/notes.md.\n- one"
        found = self.probe(question=question, agent="cloud/walle-tv")
        self.assertEqual((found["hrefs"], found["tags"], found["shape"]), ([], ["p"], [["h2", "match-title"], ["div", "card-text"]]))
        self.assertEqual(found["text"], question.replace("\n\n", "\n", 1))
        self.assertEqual(len(self.probe(question=question)["hrefs"]), 3)

    def test_words_with_an_address_behind_them_are_a_link_that_names_its_host(self):
        found = self.probe(question="See [the pictures](https://claude.ai/a/b) and [the lab](http://localhost:8790/x/).")
        self.assertEqual(found["hrefs"], ["https://claude.ai/a/b", "http://localhost:8790/x/"])
        self.assertEqual(found["text"], "See the pictures (claude.ai) and the lab (localhost:8790).")
        self.assertTrue(found["named"])

    def test_an_address_that_opens_something_else_than_it_shows_keeps_its_raw_text(self):
        for raw in ("[x](javascript:alert(1))", "[x](https://github.com@evil.example/)", "[x](http://localhost.evil.example/)", "[github.com/org](https://evil.example/)", "[https://github.com/org](https://evil.example/)", "[github\u2024com/org](https://evil.example/)", "[localhost:8790](https://evil.example/)", "[127.0.0.1](https://evil.example/)"):
            with self.subTest(raw=raw):
                found = self.probe(question=raw)
                self.assertEqual(found["text"], raw)
                self.assertTrue(all(href in raw for href in found["hrefs"]), found["hrefs"])
                self.assertFalse(found["named"])

    def test_only_a_whole_absolute_path_of_the_host_is_a_file(self):
        found = self.probe(lines=list(FILES))
        self.assertEqual([[part["path"] for part in parts if isinstance(part, dict) and "path" in part] for parts in found["words"]], list(FILES.values()))

    def test_words_between_two_stars_are_bold_and_a_pattern_of_folders_keeps_its_stars(self):
        globs = ["delete build/**/cache/** now", "delete **/cache/** now", "copy **.py and **.js", "a**b**c", "2 ** 3 ** 4", "copy **_test.py and test_** now", "move **-old.py and new_** away", "copy **main.py and test-** now"]
        found = self.probe(lines=["**Yes**, take (**this one**).", *globs])
        self.assertEqual([part["shown"] for part in found["words"][0] if isinstance(part, dict)], ["Yes", "this one"])
        self.assertEqual(found["words"][1:], [[line] for line in globs])

    def test_one_word_that_begins_or_ends_with_a_hyphen_or_an_underscore_is_bold(self):
        names = ["--offline", "-f", "__init__", "kvb-"]
        found = self.probe(lines=[f"take **{name}** here" for name in names])
        self.assertEqual(found["words"], [["take ", {"tag": "strong", "shown": name}, " here"] for name in names])

    def test_several_words_with_a_hyphen_or_an_underscore_at_an_edge_are_bold(self):
        names = ["--offline and the rest", "_test or later", "the prefix kvb-", "-f and new_", "Option A -"]
        found = self.probe(lines=[f"take **{name}** here" for name in names])
        self.assertEqual(found["words"], [["take ", {"tag": "strong", "shown": name}, " here"] for name in names])

    def test_bold_words_end_before_a_hyphen_or_an_ellipsis_too(self):
        found = self.probe(lines=["**Pull**-Request", "**Note**… wait"])
        self.assertEqual(found["words"], [[{"tag": "strong", "shown": "Pull"}, "-Request"], [{"tag": "strong", "shown": "Note"}, "… wait"]])

    def test_a_point_that_stands_further_in_belongs_to_the_point_above_it(self):
        found = self.probe(question="Go?\n1. one\n  - a\n    more of a\n  - b\n2. two\n\t- c\n3. three")
        self.assertEqual(found["tags"], ["ol", "li1", "ul", "li", "li", "li2", "ul", "li", "li3"])
        self.assertEqual(found["text"].split("\n", 1), ["Go?", "onea\nmore of abtwocthree"])
        [_, listed] = self.probe(texts=["Go?\n- a\n   1. b\n      - c\n- d"])["blocks"][0]
        self.assertEqual([(item["text"], [(inner["text"], [last["text"] for last in inner["inner"][0]["items"]]) for block in item["inner"] for inner in block["items"]]) for item in listed["items"]], [("a", [("b", ["c"])]), ("d", [])])

    def test_empty_lines_between_the_points_of_a_list_do_not_end_it(self):
        found = self.probe(texts=["1. one\n\n2. two\n\n   more of two\n\n3. three", "- a\n\n- b\n\nAfter\n- c", "1. one\n2. two\n\n1. anew", "1. one\n\n- two", "one\ntwo\n\nthree"])
        self.assertEqual([[[item["text"] for item in block["items"]] or block["text"] for block in blocks] for blocks in found["blocks"]],
                         [[["one", "two\nmore of two", "three"]], [["a", "b"], "After", ["c"]], [["one", "two"], ["anew"]], [["one"], ["two"]], ["one\ntwo", "three"]])

    def test_a_heading_takes_up_to_six_marks_and_the_line_ends_of_every_system_are_line_ends(self):
        found = self.probe(texts=["###### Six ######\nx", "#7 is red", "Go?\r\n\r\n- a\r\n- b"], question="Go?\r\n\r\n## New\r\n- a\r\n- b")
        six, number, foreign = found["blocks"]
        self.assertEqual(([(block["kind"], block["text"]) for block in six], number[0]["kind"], [item["text"] for item in foreign[1]["items"]]), ([("head", "Six"), ("text", "x")], "text", ["a", "b"]))
        self.assertEqual((found["text"], found["tags"]), ("Go?\nNewab", ["h3", "ul", "li", "li"]))

    def test_a_link_opens_also_in_bold_words_with_a_marked_label_and_with_brackets_in_its_address(self):
        for raw, address, shown in (
            ("**See [the run](https://a.example/1) first**", "https://a.example/1", "See the run (a.example) first"), ("[**the run**](https://a.example/1)", "https://a.example/1", "the run (a.example)"),
            ("[`make`](https://a.example/1)", "https://a.example/1", "make (a.example)"), ("([docs](https://a.example/A_(b)_c)).", "https://a.example/A_(b)_c", "(docs (a.example))."),
        ):
            with self.subTest(raw=raw):
                found = self.probe(question=raw)
                self.assertEqual((found["hrefs"], found["text"], found["named"]), ([address], shown, True))
        for raw in ("[**github.com**](https://evil.example/)", "[`github.com`](https://evil.example/)", "**[github.com](https://evil.example/)**"):
            with self.subTest(raw=raw):
                self.assertFalse(self.probe(question=raw)["named"])
        self.assertEqual(self.probe(lines=["**run `make` in /home/k/x**"])["words"], [[{"tag": "strong", "shown": "run `make` in /home/k/x", "parts": ["run ", {"tag": "code", "shown": "make"}, " in ", "/home/k/x"]}]])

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
