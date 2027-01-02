from __future__ import annotations

import sys
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_inbox_gone_rows_e2e as gone
from _probe_files import source, with_page_files
from hub_case import HubCase

WIDTHS = ((1366, 768), (390, 844))
WORDS = "echo marked words"
TITLES = ("echo gone", "echo cursor", "echo one", "echo two", "echo three", WORDS)
SHOWN = {f"operator/{at}-{title.split()[1]}": {**gone.FILL, "title": title, "description": f"row {at}", "seq": at} for at, title in enumerate(TITLES, 1)}
LEFT = {key: row for key, row in SHOWN.items() if row["title"] != "echo gone"}
LATE = """() => {
  const send = window.fetch.bind(window);
  const held = [];
  let holding = true;
  window.__asked = () => held.length > 0;
  window.__release = () => {
    holding = false;
    held.splice(0).forEach((go) => go());
  };
  window.fetch = async (path, init) => {
    const late = holding && String(path).startsWith("/api/state");
    if (late) {
      await new Promise((resolve) => held.push(resolve));
    }
    return send(path, late ? {...init, signal: undefined} : init);
  };
}"""
KIT = "all, until, rest, text, rowOf, cursorTo, inboxShown, inboxTurn"
SPOTS = {
    "mark": """(() => {
  const code = [...document.querySelectorAll("#main .inbox-list > li .command code")].find((node) => node.textContent === "echo marked words");
  const range = document.createRange();
  range.selectNodeContents(code);
  const box = range.getBoundingClientRect();
  const middle = box.top + box.height / 2;
  return [[code.closest(".command").getBoundingClientRect().left - 6, middle], [box.right - 1, middle]];
})()""",
    "float": """(() => {
  const box = document.querySelector(".feedback-float button").getBoundingClientRect();
  const point = [box.left + box.width / 2, box.top + box.height / 2];
  return [point, point];
})()""",
}


def probe(name: str) -> str:
    return f"(async () => {{{base.HELPERS}{base.LABELS}\n  const state = () => ({source('marked_state')})({{{KIT}}});\n  return ({source(name)})({{{KIT}, state}});\n}})()"


class TestMarkedText(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        base.OUT.mkdir(parents=True, exist_ok=True)
        self.write_tree()
        frozen = type(self.httpd.hub)
        real = frozen.render

        def render(hub: object, nonce: str) -> tuple[str, str]:
            self.write_council({"rasci.json": SHOWN})
            page = real(hub, nonce)
            self.write_council({"rasci.json": LEFT})
            return page

        patch = unittest.mock.patch.object(frozen, "render", render)
        patch.start()
        self.addCleanup(patch.stop)

    def each_width(self, name: str, last: dict):
        def step(size: tuple[int, int], part: str, **fields: object) -> dict:
            return {"width": size[0], "height": size[1], "url": None, "wait": 0, "shot": str(base.OUT / f"chromium-{size[0]}-marked-{name}-{part}.png"), "probe": probe(f"marked_{part}"), **fields}

        steps = [one for size in WIDTHS for one in (
            step(size, "open", url=f"http://localhost:{self.port}/?{name}-{size[0]}#tasks/operator"),
            step(size, "redraw", drag=SPOTS["mark"]),
            step(size, **last),
        )]
        data = self.drive(steps, None, init=LATE)
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        for at, size in enumerate(WIDTHS):
            opened, redraw, done = data["results"][at * 3:at * 3 + 3]
            with self.subTest(width=size[0]):
                self.assertEqual((opened.get("error"), opened.get("asked"), opened.get("hidden")), (None, True, False), opened)
                self.assertEqual((redraw["before"]["words"], redraw["before"]["rows"]), (WORDS, list(TITLES)), redraw)
                self.assertEqual((redraw["drawn"], redraw["after"]["rows"]), (True, [title for title in TITLES if title != "echo gone"]), redraw)
                self.assertEqual((redraw["after"]["words"], redraw["after"]["hidden"], redraw["after"]["float"]), (WORDS, False, True), redraw)
                yield done

    def test_a_click_on_the_comment_button_comments_on_the_marked_command_after_a_row_above_it_left(self):
        for done in self.each_width("mouse", {"part": "comment", "drag": SPOTS["float"]}):
            self.assertEqual((done["title"], done["lines"], done["focused"]), ("Comment", "/repo:1", True), done)

    def test_the_key_f_comments_on_the_marked_command_after_a_row_above_it_left(self):
        for done in self.each_width("keyboard", {"part": "comment", "keys": ["f"]}):
            self.assertEqual((done["title"], done["lines"], done["focused"]), ("Comment", "/repo:1", True), done)

    def test_the_operator_still_turns_the_page_while_a_command_is_marked(self):
        for done in self.each_width("turn", {"part": "page"}):
            self.assertEqual((done["before"]["hidden"], done["after"]["hidden"]), (False, True), done)

    def test_words_marked_in_a_text_field_are_typed_over_after_a_redraw(self):
        probe = with_page_files("marked_field", ("page-dom.js", "page-keep.js", "page-dialog.js"), "fadeSwap", "keepTyping")
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#tasks/operator", "wait": 0, "shot": None, "probe": probe}
        data = self.drive([step], None)
        self.assertEqual(data["results"][0], {"textarea": "hello X", "input": "hello X"}, data)


if __name__ == "__main__":
    unittest.main()
