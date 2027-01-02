from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from test_hub_agent_priority_cycle import (
    ORDER_PAGE,
    PRIORITY_PAGE,
    QUEUE_FILES,
    SETTLE,
    run,
    set_argv,
)

RESET_SYNC = """  function syncOrder() {
    const stored = state.agent_order;
    if (ui.order === null || ui.order.length !== stored.length || ui.order.some((name) => !stored.includes(name))) {
      ui.order = [...stored];
    }
  }
"""
DROPPING_SYNC = """  function syncOrder() {
    const stored = state.agent_order;
    const local = ui.order === null || JSON.stringify(ui.order) === JSON.stringify(orderDom.seen) ? stored : ui.order;
    ui.order = [...local.filter((name) => stored.includes(name)), ...stored.filter((name) => !local.includes(name))];
    orderDom.seen = [...stored];
  }
"""


def mutated(path: Path, old: str, new: str, folder: str) -> Path:
    """Args:
        path: a template.
        old: a text it holds.
        new: what replaces old.
        folder: where the copy goes.

    Returns:
        The copy of path with old replaced.
    """
    source = path.read_text(encoding="utf-8")
    assert old in source, old
    copy = Path(folder) / path.name
    copy.write_text(source.replace(old, new), encoding="utf-8")
    return copy


def priority_mutated(old: str, new: str, folder: str) -> tuple[Path, ...]:
    """Args:
        old: a text queue/priority.js holds.
        new: what replaces old.
        folder: where the copy goes.

    Returns:
        QUEUE_FILES with queue/priority.js swapped for its copy with old replaced.
    """
    copy = mutated(PRIORITY_PAGE, old, new, folder)
    return tuple(copy if path == PRIORITY_PAGE else path for path in QUEUE_FILES)


def synced(body: str, folder: str) -> Path:
    """Args:
        body: a whole syncOrder() to put in place of the template's.
        folder: where the copy goes.

    Returns:
        The copy of page-agent-order.js with that syncOrder().
    """
    source = ORDER_PAGE.read_text(encoding="utf-8")
    current = re.search(r"^  function syncOrder\(\) \{\n.*?^  \}\n", source, re.MULTILINE | re.DOTALL)
    assert current, "syncOrder"
    return mutated(ORDER_PAGE, current.group(0), body, folder)


class TestAgentPriorityNegativeControls(unittest.TestCase):
    def test_negative_control_without_the_debounce_every_click_signs(self):
        with tempfile.TemporaryDirectory() as folder:
            data = run(queue_pages=priority_mutated("window.clearTimeout(held ? held.timer : 0);", "", folder))
        self.assertEqual(data["beforeSettle"], 1)
        self.assertNotEqual(data["twoClicks"], [{"after": SETTLE, "argvs": [set_argv("Stage", "flexible")]}])

    def test_negative_control_a_cycle_counted_from_the_listed_rule_signs_the_wrong_mode_after_a_signature(self):
        with tempfile.TemporaryDirectory() as folder:
            data = run(queue_pages=priority_mutated("cycle.until = Date.now() + PRIORITY_RELOADS[PRIORITY_RELOADS.length - 1];", "delete priorityCycle[name];", folder))
        self.assertNotEqual(data["afterSignature"], [{"after": SETTLE, "argvs": [["priority", "rm", "--agent", "Stage"]]}])

    def test_negative_control_a_rank_number_in_the_row_is_caught(self):
        with tempfile.TemporaryDirectory() as folder:
            data = run(order_page=mutated(ORDER_PAGE, "    prioritySwitch(name),\n", '    h("span", {class: "rank"}, `${index + 1}.`), prioritySwitch(name),\n', folder))
        self.assertNotEqual([entry["text"] for entry in data["rows"]], ["Stage", "Skills", "Docs"])

    def test_negative_control_always_shown_save_and_reset_are_caught(self):
        with tempfile.TemporaryDirectory() as folder:
            data = run(order_page=mutated(ORDER_PAGE, "if (!orderUnsaved()) {", "if (false) {", folder))
        self.assertEqual(data["actionsBefore"], ["order:save", "order:reset"])

    def test_negative_control_a_move_that_signs_itself_after_a_settle_is_caught(self):
        with tempfile.TemporaryDirectory() as folder:
            data = run(order_page=mutated(ORDER_PAGE, "    orderDom.focus = focus;\n", f"    orderDom.focus = focus;\n    window.setTimeout(saveAgentOrder, {SETTLE});\n", folder))
        self.assertNotEqual(data["savesWaiting"], [])

    def test_negative_control_unmarked_moved_rows_are_caught(self):
        with tempfile.TemporaryDirectory() as folder:
            data = run(order_page=mutated(ORDER_PAGE, "signed.indexOf(name) !== index", "false", folder))
        self.assertEqual(data["movedRows"], [])

    def test_negative_control_an_order_kept_after_leaving_the_view_is_caught(self):
        with tempfile.TemporaryDirectory() as folder:
            data = run(order_page=mutated(ORDER_PAGE, 'window.addEventListener("hashchange", ', "[].push(", folder))
        self.assertEqual(data["leftView"]["rows"], ["C", "A", "B"])

    def test_negative_control_a_sync_that_resets_on_a_new_agent_drops_the_dragged_order(self):
        with tempfile.TemporaryDirectory() as folder:
            data = run(order_page=synced(RESET_SYNC, folder))
        self.assertEqual(data["joined"], ["A", "B", "C", "D"])

    def test_negative_control_a_sync_that_drops_absent_agents_moves_a_returning_one_to_the_end(self):
        with tempfile.TemporaryDirectory() as folder:
            data = run(order_page=synced(DROPPING_SYNC, folder))
        self.assertEqual(data["returned"], ["D", "A", "C", "B"])


if __name__ == "__main__":
    unittest.main()
