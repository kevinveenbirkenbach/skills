"""Exercise the Tasks empty state: it names the active search and filters and its Clear button shows every task again."""

from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
PLAN = TEMPLATES / "plan.js"
NOTE_PROBE = r"""
const Plan = new Function(`${process.argv[1]}\nreturn Plan;`)();
console.log(JSON.stringify([
  Plan.emptyNote("quality-high-2528", []),
  Plan.emptyNote("  quality-high-2528 ", ["Open", "Running"]),
  Plan.emptyNote("", ["Stale"]),
  Plan.emptyNote("   ", []),
]));
"""
CLEAR = "Boolean(search || filters.length)"


def notes(source: str) -> list[dict]:
    done = subprocess.run(["node", "-e", NOTE_PROBE, source], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


class TestEmptyNote(unittest.TestCase):
    def setUp(self):
        self.source = PLAN.read_text(encoding="utf-8")

    def test_the_note_names_the_search_and_the_filters_and_offers_clear_only_when_one_is_active(self):
        self.assertEqual(notes(self.source), [
            {"text": "Search: quality-high-2528 · Filter: none", "clear": True},
            {"text": "Search: quality-high-2528 · Filter: Open, Running", "clear": True},
            {"text": "Search: none · Filter: Stale", "clear": True},
            {"text": "Search: none · Filter: none", "clear": False},
        ])

    def test_a_note_that_always_offers_clear_fails_the_check(self):
        self.assertIn(CLEAR, self.source)
        broken = notes(self.source.replace(CLEAR, "true"))
        self.assertEqual([note["clear"] for note in broken], [True, True, True, True])

    def test_the_list_and_the_filtered_board_draw_the_empty_state_whose_clear_resets_search_and_filters(self):
        tasks = (TEMPLATES / "page-tasks.js").read_text(encoding="utf-8")
        board = (TEMPLATES / "page-kanban.js").read_text(encoding="utf-8")
        self.assertIn("views[dom.view](shown) : noTaskState(dom)", tasks)
        self.assertNotIn("No entry matches this filter.", tasks)
        self.assertIn("Plan.emptyNote(taskView.q, activeTaskFilters(dom))", tasks)
        self.assertIn('id: "task-empty-clear"', tasks)
        clear = tasks[tasks.index("function clearTaskSearch()"):tasks.index("function noTaskState(")]
        for step in ('taskView.q = "";', 'taskView.dom.search.value = "";', "resetTaskFilter();"):
            self.assertIn(step, clear)
        self.assertIn("if (!rows.length && (kanban.running || kanban.stale)) {", board)
        self.assertIn("noTaskState(taskView.dom)", board)


if __name__ == "__main__":
    unittest.main()
