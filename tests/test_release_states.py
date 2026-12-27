from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "orchestrator" / "templates" / "releasestates.js"
PROBE = """
const R = new Function("module", process.argv[1] + "\\nreturn ReleaseStates;")({});
const row = (phase, command, item) => R.rowState(phase, command, item).name + ":" + R.rowState(phase, command, item).label;
const walk = [
  ["key", true, null], ["signed", true, {job: null}], ["signed", true, {job: {status: "queued"}}], ["signed", true, {job: {status: "running"}}],
  ["signed", true, {job: {status: "running", needs_you: true}}], ["signed", true, {job: {status: "done", code: 0}}], ["signed", true, {job: {status: "failed", code: 2}}],
].map((args) => R.rowState(...args));
console.log(JSON.stringify({
  rows: [
    row("key", true, null), row("signed", false, {job: null}), row("signed", true, undefined), row("signed", true, {job: null}),
    row("signed", true, {job: {status: "queued"}}), row("signed", true, {job: {status: "running"}}),
    row("signed", true, {job: {status: "done", code: 0}}), row("signed", true, {job: {status: "failed", code: 2}}),
  ],
  buttons: [[], ["key", "done"], ["signed", "done"], ["runs"], ["done", "failed"]].map((names) => {
    const found = R.buttonState(names);
    return [found.name, found.label, found.disabled];
  }),
  waiting: [[["runs"], 2], [["signed", "done"], 1], [["key", "runs"], 3], [["done"], 0]].map(([names, waiting]) => {
    const found = R.buttonState(names, waiting);
    return [found.name, found.disabled];
  }),
  symbols: Object.values(R.ROWS).every((entry) => entry.symbol && entry.label),
  pills: Object.entries(R.ROWS).map(([name, entry]) => [name, typeof entry.pill === "string" && entry.pill.length > 0]),
  moving: Object.entries(R.ROWS).filter(([, entry]) => entry.moving === true).map(([name]) => name),
  walked: walk.map((found) => [found.name, found.pill, found.moving === true]),
  shows: [["failed"], ["signed", "runs", "done"], ["done", "failed"], ["key"], []].map((names) => R.cardShows(0, names, 0, 1)),
}));
"""


def probe(source: str) -> dict:
    done = subprocess.run(["node", "-e", PROBE, source], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


class TestReleaseStates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = MODULE.read_text(encoding="utf-8")
        cls.data = probe(cls.source)

    def test_a_row_walks_from_the_key_to_signed_runs_and_its_exit_code(self):
        self.assertEqual(self.data["rows"], [
            "key:Waiting for your passkey", "done:Done", "done:Done", "signed:Signed",
            "runs:Runs", "runs:Runs", "done:Done, exit 0", "failed:Exit 2",
        ])

    def test_the_button_stays_disabled_from_the_click_until_every_row_settled(self):
        self.assertEqual(self.data["buttons"], [
            ["release", "Release", False], ["key", "Waiting for your passkey", True], ["released", "Released", True],
            ["released", "Released", True], ["settled", "All released", True],
        ])

    def test_new_decisions_reopen_release_beside_running_rows_but_never_past_the_passkey(self):
        self.assertEqual(self.data["waiting"], [["release", False], ["release", False], ["key", True], ["settled", True]])

    def test_negative_control_ignoring_waiting_decisions_keeps_release_blocked(self):
        mutated = self.source.replace("if (!names.length || waiting > 0) {", "if (!names.length) {")
        self.assertNotEqual(mutated, self.source)
        self.assertEqual(probe(mutated)["waiting"][0], ["released", True])

    def test_every_state_carries_a_symbol_and_a_text(self):
        self.assertTrue(self.data["symbols"])

    def test_every_row_state_carries_a_pill_name(self):
        self.assertEqual([name for name, named in self.data["pills"] if not named], [])
        self.assertEqual(len(self.data["pills"]), 6)

    def test_only_runs_is_marked_as_moving(self):
        self.assertEqual(self.data["moving"], ["runs"])

    def test_the_pill_names_signing_runs_done_and_the_exit_code_and_only_an_open_job_moves(self):
        self.assertEqual(self.data["walked"], [
            ["key", "Passkey", False], ["signed", "Signing", False], ["runs", "Runs", True], ["runs", "Runs", True],
            ["needs", "Needs you", False], ["done", "Done", False], ["failed", "Exit 2", False],
        ])

    def test_negative_control_runs_without_the_moving_mark_fails(self):
        mutated = self.source.replace(', moving: true}', '}')
        self.assertNotEqual(mutated, self.source)
        found = probe(mutated)
        self.assertNotEqual(found["moving"], ["runs"])
        self.assertNotIn(["runs", "Runs", True], found["walked"])

    def test_a_failed_row_holds_the_release_card_until_dismissed_while_signed_running_and_done_rows_never_do(self):
        self.assertEqual(self.data["shows"], [True, False, True, True, False])


if __name__ == "__main__":
    unittest.main()
