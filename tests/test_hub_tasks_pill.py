from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB
from test_hub_match_cli_only import extracted

SCREENS = HUB / "templates" / "page-screens.js"
NAMES = ("tasksBadgeWords", "queueRunCount", "drawTasksPill")
PROBE = r"""
const vm = require("vm");
const half = () => ({attrs: {}, textContent: "", hidden: true, setAttribute(name, value) { this.attrs[name] = value; }});
const sandbox = {state: {}, out: {}};
vm.runInNewContext(process.argv[1], sandbox);
const jobs = (running, waiting) => [...Array(running).fill({status: "active"}), ...Array(waiting).fill({status: "waiting"}), {status: "done"}];
const look = (count, running, waiting, claude) => {
  sandbox.state.tasks_claude = claude;
  const [badge, run] = [half(), half()];
  badge.hidden = count === 0;
  sandbox.state.queue_jobs = jobs(running, waiting);
  sandbox.drawTasksPill(badge, run, count, 0);
  return {card: badge.hidden ? null : String(count), running: run.hidden ? null : run.textContent, tip: run.attrs["data-tip"], match: badge.attrs["data-tip"]};
};
console.log(JSON.stringify({both: look(5, 5, 19, 0), cards: look(5, 0, 19, 0), running: look(0, 5, 0, 0), none: look(0, 0, 0, 0), one: look(1, 1, 0, 0), claude: look(3, 0, 0, 2)}));
"""


def probed(source: str) -> dict:
    """Args:
        source: page-screens.js, or a changed copy for a negative control.

    Returns:
        What PROBE found over the Tasks pill halves for five card and queue counts.
    """
    done = subprocess.run(["node", "-e", PROBE, extracted(source, NAMES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestTasksPill(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SCREENS.read_text(encoding="utf-8")
        cls.data = probed(cls.source)

    def test_five_cards_and_five_running_jobs_show_both_halves(self):
        self.assertEqual((self.data["both"]["card"], self.data["both"]["running"]), ("5", "▶5"))

    def test_a_half_whose_count_is_0_hides_and_both_0_hide_the_pill(self):
        self.assertEqual([(self.data[key]["card"], self.data[key]["running"]) for key in ("cards", "running", "none")], [("5", None), (None, "▶5"), (None, None)])

    def test_the_tooltip_names_the_cards_the_running_and_the_waiting_jobs_and_each_half_its_target(self):
        self.assertEqual(self.data["both"]["tip"], "5 to decide · 5 queue jobs running, 19 waiting: open Tasks › Queue")
        self.assertEqual(self.data["both"]["match"], "5 to decide · 5 queue jobs running, 19 waiting: open Match")
        self.assertEqual(self.data["running"]["tip"], "5 queue jobs running, 0 waiting: open Tasks › Queue")
        self.assertEqual(self.data["one"]["tip"], "1 to decide · 1 queue job running, 0 waiting: open Tasks › Queue")

    def test_the_tooltip_names_the_questions_open_in_claude_apart_from_those_to_decide(self):
        self.assertEqual(self.data["claude"]["match"], "1 to decide · 2 open in Claude: open Match")

    def test_finished_jobs_count_neither_as_running_nor_as_waiting(self):
        self.assertEqual(self.data["cards"]["match"], "5 to decide: open Match")

    def test_negative_control_counting_waiting_jobs_as_running_fails(self):
        changed = self.source.replace('const running = of("active");', 'const running = of("waiting");', 1)
        self.assertNotEqual(changed, self.source)
        self.assertNotEqual(probed(changed)["both"]["running"], "▶5")


if __name__ == "__main__":
    unittest.main()
