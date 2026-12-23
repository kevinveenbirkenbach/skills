from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
PROBE = r"""
const {readFileSync} = require("fs");
const [templates, given] = [process.argv[1], JSON.parse(process.argv[2])];
const UrlLinks = require(`${templates}/urllinks.js`);
class Node {
  constructor(tag) { this.tag = tag; this.attrs = {}; this.children = []; this.on = {}; }
  setAttribute(key, value) { this.attrs[key] = value; }
  addEventListener(name, run) { this.on[name] = run; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
}
const document = {createElement: (tag) => new Node(tag), createElementNS: (space, tag) => new Node(tag)};
const source = readFileSync(`${templates}/page-dom.js`, "utf8");
const head = source.slice(0, source.indexOf("const icon ="));
const {h, s, showText} = new Function("document", "Node", "UrlLinks", "NS", `${head}\nreturn {h, s, showText};`)(document, Node, UrlLinks, "svg");
const drawn = (node) => (typeof node === "string" ? node : {tag: node.tag, attrs: node.attrs, children: node.children.map(drawn)});
let stopped = 0;
const box = new Node("pre");
showText(box, given.text);
box.children[0].children[1].on.click({stopPropagation: () => { stopped += 1; }});
console.log(JSON.stringify({
  parts: given.texts.map(UrlLinks.parts),
  drawn: given.tags.map((tag) => drawn(h(tag, {}, "see ", given.text))),
  svg: drawn(s("text", {}, given.text)),
  shown: drawn(box), stopped,
}));
"""
LINKED = {
    "Open https://claude.ai/code first": "https://claude.ai/code",
    "connect: https://claude.ai/connect-github⟨U+000A⟩2. Then": "https://claude.ai/connect-github",
    "one\nhttps://a.example/x\ntwo": "https://a.example/x",
    "(see https://a.example/x).": "https://a.example/x",
    "https://en.example.org/wiki/Hub_(network), then": "https://en.example.org/wiki/Hub_(network)",
    "[docs](https://a.example/b?c=1&d=2#e)": "https://a.example/b?c=1&d=2#e",
    "**https://a.example/x**": "https://a.example/x",
    'href="http://localhost:8737/#tasks/match"': "http://localhost:8737/#tasks/match",
    "| https://a.example/x| next |": "https://a.example/x",
    "HTTPS://A.Example:8443?x=1.": "HTTPS://A.Example:8443?x=1",
    "http://[::1]:8737/a[1])]": "http://[::1]:8737/a[1]",
    "https://a.example/x" + ")." * 10000: "https://a.example/x",
}
PLAIN = {
    "no scheme": "claude.ai/code",
    "no web address": "javascript://a.example/%0Aalert(1) and file:///etc/passwd",
    "shortened": "https://github.com/kevinveenbirkenbach/ski…",
    "user name before the host": "https://github.com@evil.example/login",
    "look-alike host": "https://gіthub.com/login",
    "placeholder": "https://<host>/x",
    "malformed": "https://[x/y",
    "nothing after the slashes": "https://...",
    "a number for an address": "https://2130706433/x",
    "a hexadecimal address": "https://0x7f.1/x",
    "an escaped host": "https://git%68ub.com/login",
    "reading direction turned around": "https://a.example/\u202egpj.exe",
    "unseen character": "https://a.example/lo\u200bgin",
}


@unittest.skipUnless(shutil.which("node"), "no node")
class TestUrlLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        given = {"texts": [*LINKED, *PLAIN.values(), "https://a.example/é and https://b.example"], "tags": ["p", "button", "a", "title", "textarea"], "text": "x https://a.example/x y"}
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES), json.dumps(given)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout)

    def test_a_web_address_ends_where_the_sentence_or_the_quote_around_it_goes_on(self):
        for (text, address), parts in zip(LINKED.items(), self.data["parts"], strict=False):
            with self.subTest(text=text):
                self.assertEqual([part["shown"] for part in parts if isinstance(part, dict)], [address])
                self.assertEqual("".join(part if isinstance(part, str) else part["shown"] for part in parts), text)

    def test_a_text_that_opens_something_else_than_it_shows_stays_text(self):
        for (name, text), parts in zip(PLAIN.items(), self.data["parts"][len(LINKED):], strict=False):
            with self.subTest(name=name):
                self.assertEqual(parts, [text])

    def test_a_character_that_turns_the_reading_direction_before_an_address_does_not_turn_the_address(self):
        rule = re.search(r"^\s*\.url-link \{([^}]*)\}", (TEMPLATES / "style-base.css").read_text(encoding="utf-8"), re.MULTILINE)
        self.assertIn("unicode-bidi: isolate", rule.group(1))

    def test_every_address_of_a_text_is_a_link_and_an_accent_in_its_path_is_encoded(self):
        self.assertEqual(self.data["parts"][-1], [{"shown": "https://a.example/é", "href": "https://a.example/%C3%A9"}, " and ", {"shown": "https://b.example", "href": "https://b.example/"}])

    def test_the_element_helper_links_every_text_but_that_of_a_link_a_field_and_a_drawing(self):
        link = {"tag": "a", "attrs": {"class": "url-link", "href": "https://a.example/x", "target": "_blank", "rel": "noopener noreferrer", "data-tip": "Opens in a new tab"}, "children": ["https://a.example/x"]}
        box = {"tag": "bdi", "attrs": {}, "children": ["x ", link, " y"]}
        paragraph, button, *others = self.data["drawn"]
        self.assertEqual([paragraph["children"], button["children"]], [["see ", box]] * 2)
        self.assertEqual([other["children"] for other in others], [["see ", "x https://a.example/x y"]] * 3)
        self.assertEqual(self.data["svg"]["children"], ["x https://a.example/x y"])
        self.assertEqual(self.data["shown"]["children"], [box])

    def test_a_click_on_a_link_reaches_nothing_around_it(self):
        self.assertEqual(self.data["stopped"], 1)

    def test_no_view_writes_an_agents_text_past_the_helper(self):
        past = [f"{path.name}: {line.strip()}" for path in sorted(TEMPLATES.rglob("*.js")) for line in path.read_text(encoding="utf-8").splitlines()
                if re.search(r"\.textContent = .*(?:\.output|\.lines\b|\.preview|data\.text\b)", line)]
        self.assertEqual(past, [])


if __name__ == "__main__":
    unittest.main()
