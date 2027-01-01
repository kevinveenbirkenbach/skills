from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _probe_files as probe_files
import hub_e2e_kit as base
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots

OUT = shots("board-lane-dots-shots")
PHONE = 390
CARDS = {f"repo-{lane:02}": 1 for lane in range(2, 25)} | {"repo-01": 5}


@needs_chromium
class TestBoardLaneDots(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.tasks = {f"work/{repo}-{card}": {"title": f"Card {card} of {repo}", "status": "queued", "worker": "Docs", "repo": repo} for repo, count in CARDS.items() for card in range(count)}
        self.write_council({"rasci.json": self.tasks})
        payload = {**self.snapshot()["settings"], "board": {"lanes": "repo"}, "proof": None}
        self.assertEqual(self.post_json("/api/settings", payload, self.guard(self.host))[0], 200)

    def looked_at(self, size: tuple[int, int]) -> dict:
        """Returns: what the probe finds on the board in a window of that size."""
        width, height = size
        probe = f"(async () => {{{base.HELPERS}return ({probe_files.source('board_lane_dots')})({{}}, {{all, name, rest, text, until}});}})()"
        step = {"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}-dots#tasks/board", "probe": probe, "shot": str(OUT / f"chromium-{width}-lane-dots.png")}
        data = self.drive([step], None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def test_chromium_names_each_page_of_lanes_on_its_dot_and_keeps_every_count_without_a_scrollbar_at_three_widths(self):
        for size in base.WIDTHS:
            with self.subTest(size=size):
                found = self.looked_at(size)
                pages = found["pages"]
                self.assertGreater(len(pages), 1, found)
                self.assertEqual([page["dot"] for page in pages], [", ".join(dict(page["lanes"])) for page in pages])
                lanes = [lane for page in pages for lane in page["lanes"]]
                self.assertEqual((dict(lanes), len(lanes)), (CARDS, len(CARDS)))
                sums = [(sum(page["heads"].values()), page["cut"], page["scrolls"], page["wide"]) for page in pages]
                self.assertEqual(sums, [(len(self.tasks), 0, False, False)] * len(pages))
                self.assertEqual(found["tasks"], sorted(self.tasks))
                if size[0] > PHONE:
                    self.assertEqual({lane: count for page in pages for lane, count in page["drawn"].items()}, CARDS)


if __name__ == "__main__":
    unittest.main()
