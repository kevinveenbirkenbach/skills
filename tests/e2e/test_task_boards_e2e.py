from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _probe_files
import hub_e2e_kit as base
from _task_boards_case import TASKS, URL, TaskBoardsCase
from hub_e2e_browser import needs_chromium, shots

OUT = shots("hub-453-shots")
SIZES = [size for size in base.WIDTHS if size[0] in (1920, 390)]


@needs_chromium
class TestTaskBoardsPage(TaskBoardsCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    counted = 0

    def looked(self, name: str, address: str, size: tuple[int, int], **args: object) -> dict:
        """Args:
            address: the part of the page after the #.
        """
        OUT.mkdir(parents=True, exist_ok=True)
        width, height = size
        step = {"width": width, "height": height, "url": f"http://localhost:{self.port}/?{name}-{width}#{address}", "probe": _probe_files.filed("task_boards", **args), "shot": str(OUT / f"chromium-{width}-{name}.png")}
        self.counted += 100
        data = self.drive([step], {**self.authenticator(), "signCount": self.counted})
        self.assertEqual(data["errors"], [])
        (found,) = data["results"]
        self.assertNotIn("error", found, found)
        self.assertFalse(found["wide"])
        return found

    def test_a_task_shows_the_link_to_its_package_and_the_list_who_has_tasks_with_a_gap(self):
        for size in SIZES:
            with self.subTest(size=size):
                big = self.looked("task-package", "tasks/list", size, page="list", task=TASKS["work/big"]["title"])
                self.assertEqual(big["gaps"], ["Vera: 1"])
                self.assertEqual(big["link"], [f"{URL}/work_packages/501", "_blank", "noopener noreferrer"])
                self.assertIn("Changed there by a person: due 2027-01-10, priority High", big["shown"])
                held = self.looked("task-without-package", "tasks/list", size, page="list", task=TASKS["work/held"]["title"])
                self.assertEqual((held["link"], held["shown"]), (None, "OpenProject: Vera belongs to no circle"))

    def test_the_operator_turns_it_on_gives_a_circle_its_project_and_a_project_its_rule(self):
        for size, fill in ((SIZES[0], True), *((size, False) for size in SIZES)):
            with self.subTest(size=size, fill=fill):
                found = self.looked(f"task-boards{'-filled' if fill else ''}", "rules/circles", size, page="circles", fill=fill)
                self.assertEqual(found["before"], {"on": not fill, "parts": ["Project of each circle"] if fill else ["Project of each circle", "Rules"]})
                self.assertEqual((found["circles"], found["size"], found["rules"]), ([["core-tests", "5"], ["store-interface", ""]], "13", [["*:6", "ask", "allow"]]))
                self.assertIn("the agents have no user of their own yet", found["problem"])
                self.assertTrue(found["inside"])
        self.assertEqual(self.httpd.hub.settings.get()["task_boards"], {"on": True, "size": 13, "boards": {"core-tests": 5}, "rights": [{"agent": "*", "project": 6, "create": "ask", "change": "allow"}]})


if __name__ == "__main__":
    unittest.main()
