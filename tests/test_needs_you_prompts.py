from __future__ import annotations

import json
import shutil
import subprocess
import unittest

import prompts
from hub_support import HUB
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.jobs import (
    HANDED_TO_CLI,
    TERMINAL_ONLY,
    blocked_kinds,
    blocked_reasons,
    console_of,
    row_blocked,
)
from kvb_orchestrator.needsyou import answerable, cli_of, needs_of, needs_rows

DEVICE = ["! First copy your one-time code: ABCD-1234\n", "Open this URL to continue in your web browser: https://github.com/login/device\n"]
TEMPLATES = HUB / "templates"
PROBE = r"""
const N = require(process.argv[1]);
const R = require(process.argv[2]);
const row = (kind, extra) => ({job: "a".repeat(16), task: "operator/x", command: "gh auth refresh", kind, prompt: "p", code: null, url: null, enter: false, until: 1000 + 600, ...extra});
const state = {needs_you: [row("device", {code: "ABCD-1234", url: "https://github.com/login/device", enter: true}), {...row("confirm"), task: "operator/y"}]};
console.log(JSON.stringify({
  tasks: [...N.byTask(state).keys()], count: N.count(state), none: N.count({}),
  device: N.sheet(state.needs_you[0]), confirm: N.sheet(state.needs_you[1]), secret: N.sheet(row("secret")),
  script: N.sheet(row("device", {url: "javascript:alert(1)"})).url,
  words: N.words(state.needs_you[0], 1000),
  front: N.front(["release", "operator:a", "operator:b", "operator:c"], new Set(["operator:c", "operator:b"]), new Set(["operator:b"])),
  states: [R.rowState("signed", true, {job: {status: "running", needs_you: {kind: "confirm"}}}), R.rowState("signed", true, {job: {status: "running", needs_you: null}})].map((found) => [found.name, found.symbol, found.label]),
  stamp: R.stamp(R.rowState("signed", true, {job: {status: "running", needs_you: {kind: "device"}}})),
  shows: R.cardShows(0, ["needs"], 0, 1), button: R.buttonState(["needs"]).name,
}));
"""


class TestClassify(unittest.TestCase):
    def test_a_device_code_with_its_url_is_a_device_prompt(self):
        self.assertEqual(prompts.classify(["building\n", *DEVICE]), {"kind": "device", "prompt": "! First copy your one-time code: ABCD-1234", "code": "ABCD-1234", "url": "https://github.com/login/device", "enter": False})
        entered = prompts.classify([DEVICE[0], "Press Enter to open github.com in your browser..."])
        self.assertEqual((entered["kind"], entered["code"], entered["url"], entered["enter"]), ("device", "ABCD-1234", None, True))

    def test_confirm_secret_enter_and_plain_output(self):
        self.assertEqual(prompts.classify(["Removing 3 images\n", "Continue? [y/N] "]), {"kind": "confirm", "prompt": "Continue? [y/N]"})
        self.assertEqual(prompts.classify(["Password:"]), {"kind": "secret", "prompt": "Password:"})
        self.assertEqual(prompts.classify(["[sudo] password for kevin: "])["kind"], "secret")
        self.assertEqual(prompts.classify(["Enter passphrase for key '/home/k/.ssh/id_ed25519': "])["kind"], "secret")
        self.assertEqual(prompts.classify(["Press Enter to continue"]), {"kind": "enter", "prompt": "Press Enter to continue"})
        for plain in (["Compiling 12 files\n", "done\n"], ["Password: changed for user kevin\n"], ["https://github.com/o/r/pull/7\n"], []):
            with self.subTest(plain=plain):
                self.assertIsNone(prompts.classify(plain))

    def test_ssh_without_a_terminal_is_a_terminal_prompt_and_a_disk_unlock_a_secret(self):
        warning = "Pseudo-terminal will not be allocated because stdin is not a terminal.\r\n"
        self.assertEqual(prompts.classify([warning])["kind"], prompts.TERMINAL)
        self.assertEqual(prompts.classify([warning, "Please unlock disk sda3_crypt: "])["kind"], prompts.SECRET)
        self.assertIn(prompts.TERMINAL, prompts.KINDS)

    def test_a_line_after_the_prompt_ends_it(self):
        self.assertIsNone(prompts.classify([*DEVICE, "✓ Authentication complete.\n"]))


class TestTail(unittest.TestCase):
    def test_nothing_after_a_password_prompt_is_kept_even_in_the_same_chunk(self):
        tail = prompts.Tail(200)
        tail.feed(b"step 1\nPassword:\nhunter2-echoed\nmore\n")
        tail.feed(b"later\n")
        tail.note("killed\n")
        tail.feed(b"", True)
        self.assertEqual(tail.text(), "step 1\nPassword:\n")
        self.assertEqual(tail.prompt()["kind"], "secret")

    def test_a_prompt_without_a_line_end_seals_and_lines_keep_their_ends(self):
        tail = prompts.Tail(200)
        tail.feed(b"a\r\nb\rPassw")
        self.assertEqual((tail.text(), tail.sealed), ("a\nb\nPassw", False))
        tail.feed(b"ord: ")
        tail.feed(b"after")
        self.assertEqual((tail.text(), tail.sealed), ("a\nb\nPassword: ", True))

    def test_a_confirm_prompt_still_being_written_is_found(self):
        tail = prompts.Tail(200)
        tail.feed(b"Delete 3 files?\nContinue? [y/N] ")
        self.assertEqual(tail.prompt(), {"kind": "confirm", "prompt": "Continue? [y/N]"})

    def test_a_waiting_line_waits_until_the_next_one_and_never_hides_a_question(self):
        for text, waits, kind in (
            ("KVB-WAITS green main, open https://github.com/o/r\n\n", True, None),
            ("KVB-WAITS gre", True, None),
            ("KVB-WAITS green main\nuploading", False, None),
            ("I print KVB-WAITS later\n", False, None),
            ("KVB-WAITS Password: ", False, prompts.SECRET),
            ("KVB-WAITS the new password:\nmore\n", False, prompts.SECRET),
            ("KVB-WAITS Continue? [y/N] ", False, prompts.CONFIRM),
        ):
            with self.subTest(text=text):
                tail = prompts.Tail(200)
                tail.feed(text.encode())
                self.assertEqual((tail.waits(), (tail.prompt() or {}).get("kind")), (waits, kind))


class TestHubSide(unittest.TestCase):
    def test_needs_of_keeps_one_prompt_line_an_http_url_and_refuses_other_kinds(self):
        found = needs_of({"kind": "device", "prompt": "code\nsecond", "code": "ABCD-1234", "url": "javascript:alert(1)", "enter": True, "until": 5.0, "extra": 1})
        self.assertEqual(found, {"kind": "device", "prompt": "code second", "code": "ABCD-1234", "url": None, "enter": True, "until": 5.0})
        self.assertIsNone(needs_of(None))
        for raw in ({"kind": "shell"}, "device", {"prompt": "x"}):
            with self.subTest(raw=raw), self.assertRaises(ToolError):
                needs_of(raw)
        self.assertEqual(cli_of("why\nnot"), "why not")

    def test_only_confirm_enter_and_a_device_asking_enter_take_an_answer(self):
        self.assertEqual([answerable({"kind": kind, "enter": enter}) for kind, enter in (("confirm", False), ("enter", False), ("device", True), ("device", False), ("secret", True))], [True, True, True, False, False])

    def test_a_parked_job_stamps_its_row_and_names_what_it_waits_for(self):
        needs = {"kind": "device", "prompt": "code ABCD-1234", "code": "ABCD-1234", "url": None, "enter": False, "until": 1600.0}
        jobs = [{"id": "a" * 16, "task": "operator/x", "command": "gh auth refresh", "status": "running", "created_ts": 1.0, "started": 1.0, "needs_you": needs},
                {"id": "b" * 16, "task": "operator/y", "status": "running", "created_ts": 2.0, "started": 2.0}]
        self.assertEqual(blocked_kinds(jobs, {}), {"operator/x": "needs_you", "operator/y": "running"})
        self.assertEqual(blocked_kinds(jobs, {"operator/x": {"state": "running", "started": 0}})["operator/x"], "needs_you")
        self.assertTrue(blocked_reasons(jobs, 1000.0)["operator/x"].startswith("Needs you: the command waits for a browser or device login (code ABCD-1234)"))
        self.assertIn("It goes to the CLI in 10 min", blocked_reasons(jobs, 1000.0)["operator/x"])
        self.assertEqual([row["task"] for row in needs_rows(jobs)], ["operator/x"])
        console = {"id": "a" * 16, "status": "running", "code": None, "output": "", "created_ts": 1.0, "started": 1.0, "finished": None}
        self.assertEqual(console_of({**console, "needs_you": needs})["needs_you"], needs)
        self.assertIsNone(console_of({**console, "status": "failed", "needs_you": needs})["needs_you"])

    def test_a_row_handed_to_the_cli_says_why(self):
        row = {"task": "operator/x", "command": "gh pr view 1", "directory": "/r", "check": "manual", "terminal": True}
        self.assertEqual(row_blocked(row, {}), TERMINAL_ONLY)
        self.assertEqual(row_blocked({**row, "cli_why": "it waited 15 min in the hub for your input"}, {}), HANDED_TO_CLI.format(why="it waited 15 min in the hub for your input"))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPageModules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES / "needsyou.js"), str(TEMPLATES / "releasestates.js")], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.found = json.loads(done.stdout)

    def test_the_rows_count_and_sheets_open_exactly_what_each_prompt_needs(self):
        found = self.found
        self.assertEqual((found["tasks"], found["count"], found["none"]), (["operator/x", "operator/y"], 2, 0))
        self.assertEqual((found["device"]["code"], found["device"]["url"], found["device"]["enter"], found["device"]["answers"]), ("ABCD-1234", "https://github.com/login/device", True, []))
        self.assertEqual((found["confirm"]["answers"], found["confirm"]["code"], found["confirm"]["cli"]), ([["yes", "Yes"], ["no", "No"]], None, False))
        self.assertEqual((found["secret"]["answers"], found["secret"]["cli"]), ([], True))
        self.assertIsNone(found["script"])
        self.assertEqual(found["words"], "Needs you: the command waits for a browser or device login (p); to the CLI in 10 min without your input")

    def test_the_deck_puts_waiting_cards_in_front_unless_skipped(self):
        self.assertEqual(self.found["front"], ["operator:c", "release", "operator:a", "operator:b"])

    def test_the_release_pill_names_a_waiting_job_and_keeps_the_release_card(self):
        self.assertEqual(self.found["states"], [["needs", "✋", "Needs you"], ["runs", "⏳", "Runs"]])
        self.assertEqual((self.found["stamp"]["symbol"], self.found["stamp"]["label"]), ("✋", "Needs you"))
        self.assertEqual((self.found["shows"], self.found["button"]), (True, "released"))


if __name__ == "__main__":
    unittest.main()
