from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from hub_support import HUB
from kvb_orchestrator import rendering

EVIDENCE = (
    "# WALL-E L2 push waiver: evidence\n"
    "\n"
    "Per chunk verdicts:\n"
    "| Chunk | Files | Verdict | Notes |\n"
    "|:---|---:|:---:|---|\n"
    "| 00 | 47 po | clean | po `a\\|b` clones |\n"
    "| 01 | 47 po | **clean** | 73 po \\| c |\n"
    "| 02 | 47 |\n"
    "\n"
    "```mermaid title=\"flow\"\n"
    "flowchart TD\n"
    "    A[\"🔎 Chunk\"] --> B{\"✅ clean?\"}\n"
    "```\n"
)
ONE_LINE = "| Chunk | Files | Verdict | Notes | |:---|---:|:---:|---| | 00 | 47 po | clean | po `a\\|b` clones |"


def text_of(runs: list[dict]) -> str:
    return "".join(run["v"] for run in runs)


class TestMarkdownTables(unittest.TestCase):
    def setUp(self):
        self.blocks = rendering.markdown_blocks(EVIDENCE)

    def test_a_table_after_a_paragraph_line_keeps_its_rows_cells_and_alignment(self):
        self.assertTrue(Path(rendering.__file__).resolve().is_relative_to(HUB.resolve()))
        self.assertEqual([block["type"] for block in self.blocks], ["heading", "paragraph", "table", "mermaid"])
        table = self.blocks[2]
        self.assertEqual(text_of(self.blocks[1]["inline"]), "Per chunk verdicts:")
        self.assertEqual(table["align"], ["left", "right", "center", None])
        self.assertEqual([text_of(cell) for cell in table["head"]], ["Chunk", "Files", "Verdict", "Notes"])
        self.assertEqual([[text_of(cell) for cell in row] for row in table["rows"]],
                         [["00", "47 po", "clean", "po a|b clones"], ["01", "47 po", "clean", "73 po | c"], ["02", "47", "", ""]])

    def test_inline_code_and_strong_runs_survive_inside_cells(self):
        rows = self.blocks[2]["rows"]
        self.assertEqual(rows[0][3], [{"t": "text", "v": "po "}, {"t": "code", "v": "a|b"}, {"t": "text", "v": " clones"}])
        self.assertEqual(rows[1][2], [{"t": "strong", "v": "clean"}])

    def test_a_link_inside_bold_or_slanted_words_opens_and_an_unsafe_one_stays_words(self):
        link = {"t": "link", "v": "the pictures", "href": "https://claude.ai/a/b"}
        for mark, kind in (("**", "strong"), ("__", "strong"), ("*", "em"), ("_", "em")):
            with self.subTest(mark=mark):
                self.assertEqual(rendering.inline(f"{mark}See [the pictures](https://claude.ai/a/b) now{mark}"), [{"t": kind, "v": "See "}, link, {"t": kind, "v": " now"}])
                self.assertEqual(rendering.inline(f"{mark}[x](javascript:y){mark}"), [{"t": kind, "v": "x"}])

    def test_a_mermaid_fence_with_an_info_string_is_a_mermaid_block(self):
        self.assertEqual(self.blocks[3], {"type": "mermaid", "text": 'flowchart TD\n    A["🔎 Chunk"] --> B{"✅ clean?"}'})
        self.assertTrue(rendering.rendered("evidence.md", EVIDENCE)["mermaid"])

    def test_a_table_indented_under_a_list_item_and_the_item_continuation_lines(self):
        blocks = rendering.markdown_blocks("1. **Why**: first\n   continued\nlazy\n2. second\n   | k | v |\n   |---|---|\n   | 1 | 2 |\n3. third")
        self.assertEqual([block["type"] for block in blocks], ["list", "table", "list"])
        self.assertEqual([text_of(item) for item in blocks[0]["items"]], ["Why: first continued lazy", "second"])
        self.assertEqual([[text_of(cell) for cell in row] for row in blocks[1]["rows"]], [["1", "2"]])

    def test_negative_control_pipes_without_a_matching_delimiter_row_stay_a_paragraph(self):
        for text in ("a | b\nc | d", "| a | b |\n|---|", ONE_LINE):
            with self.subTest(text=text):
                self.assertEqual([block["type"] for block in rendering.markdown_blocks(text)], ["paragraph"])

    def test_negative_control_without_table_parsing_the_rows_collapse_into_one_line(self):
        with mock.patch.object(rendering, "table_at", return_value=None):
            blocks = rendering.markdown_blocks(EVIDENCE)
        self.assertEqual([block["type"] for block in blocks], ["heading", "paragraph", "mermaid"])
        self.assertIn("| Chunk | Files | Verdict | Notes | |:---|---:|:---:|---| | 00 |", text_of(blocks[1]["inline"]))


if __name__ == "__main__":
    unittest.main()
