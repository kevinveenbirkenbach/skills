"""A script that offers --check is asked once at add, in a sandbox that refuses every write."""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import socket
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

import test_operator as base
from stubs import stub
from test_operator_trial import Tried

SCRIPTS = base.OPERATOR.parent / "trial"
trial = base.operator_script.TRIAL
offered, readonly, childrun = (trial.sibling(name) for name in ("offered", "readonly", "childrun"))
OFFERS = ("#!/bin/sh\n# --check: only looks\n", '"""Tune."""\n\n#  --check: the disks are there\n')
NO_OFFERS = ("    --check: exit 1 when a file differs\n", "# --check\n", "  --check)\n    dry=1 ;;\n", 'parser.add_argument("--check", action="store_true")', "sha256sum --check sums\n", '  --check) kind="$2"; shift 2 ;;\n', 'parser.add_argument("--check", required=True)', 'run(["ruff", "--check"])', "")


class Asked(Tried):
    def setUp(self):
        super().setUp()
        self.script = stub("skills/operator/offers-check.py", self.base / "step.py")
        self.place = self.base / "place"

    def pin(self) -> tuple[str, str]:
        return "--pin", f"{self.script}={hashlib.sha256(self.script.read_bytes()).hexdigest()}"

    def row(self, mode: str, place: object = None) -> str:
        return f"python3 {self.script} {mode} {place or self.place}"

    @contextlib.contextmanager
    def listening(self):
        """Yields the path of a socket and the list of what every caller of it said."""
        path, said = self.base / "socket", []
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(path))
            server.listen()

            def hear() -> None:
                with contextlib.suppress(OSError):
                    while True:
                        line, _ = server.accept()
                        with line:
                            said.append(line.recv(4096).decode())

            thread = threading.Thread(target=hear, daemon=True)
            thread.start()
            yield path, said
            server.shutdown(socket.SHUT_RDWR)
            thread.join(10)


class TestOffers(unittest.TestCase):
    def test_only_the_comment_line_that_says_what_it_looks_at_is_an_offer(self):
        for text, found in ((text, found) for texts, found in ((OFFERS, True), (NO_OFFERS, False)) for text in texts):
            with self.subTest(text=text):
                self.assertIs(offered.offers(text), found)


@unittest.skipUnless(readonly.available(), "this kernel has no Landlock that refuses TCP")
class TestAsked(Asked):
    def test_add_asks_the_script_once_with_the_arguments_of_the_row_and_never_makes_the_step(self):
        with self.listening() as (path, said):
            self.taken(self.row("tells", path), *self.pin())
        self.assertEqual(said, [f"--check tells {path}"])
        self.assertFalse(Path(f"{path}.done").exists())

    def test_a_check_that_says_no_refuses_the_row_and_shows_what_it_printed(self):
        self.refused(self.row("no"), "step.py --check says no: exit 3", *self.pin())
        self.assertIn("the lock is still held\n", self.add("x", self.row("no"), *self.pin()).stderr)
        self.taken(self.row("fine"), *self.pin())

    def test_a_check_that_writes_is_refused_by_the_sandbox_and_the_row_with_it(self):
        self.refused(self.row("writes"), "step.py --check says no: exit 1", *self.pin())
        self.assertFalse(self.place.exists())
        self.taken(self.row("hidden"), *self.pin())
        self.assertFalse(self.place.exists())
        subprocess.run([sys.executable, str(self.script), "--check", "writes", str(self.place)], check=True)
        self.assertTrue(self.place.exists())

    def test_a_check_opens_no_connection_to_a_server(self):
        with socket.create_server(("127.0.0.1", 0)) as server:
            port = server.getsockname()[1]
            self.refused(self.row("calls", port), "step.py --check says no: exit 1", *self.pin())
            subprocess.run([sys.executable, str(self.script), "--check", "calls", str(port)], check=True)

    def test_a_script_without_an_offer_is_never_started(self):
        self.script.write_text(self.script.read_text(encoding="utf-8").replace("# --check:", "# --look:"), encoding="utf-8")
        self.taken(self.row("no"), *self.pin())

    def test_a_check_that_does_not_know_the_call_is_not_tried_and_refuses_nothing(self):
        done = self.add("tried", f"{self.row('fine')} --more", *self.pin())
        self.assertEqual((done.returncode, done.stdout), (0, "added operator/tried\n"), done.stderr)
        self.assertIn("[not tried: step.py offers --check, which did not run: it does not know this call (exit 2)]", self._register()["operator/tried"]["description"])

    def test_a_check_whose_words_only_the_shell_knows_does_not_run_and_the_row_says_so(self):
        said = "step.py offers --check, which did not run: the shell writes a word of its call first"
        for at, word in enumerate(("$HOME", "`pwd`", '"$(pwd)/x"')):
            with self.subTest(word=word):
                done = self.add(f"tried{at}", f"{self.row('no')} {word}", *self.pin())
                self.assertEqual((done.returncode, done.stderr), (0, f"operator: not tried: {said}; check it by hand\n"))
                self.assertEqual(self._register()[f"operator/tried{at}"]["description"], f"r [not tried: {said}]")

    def test_what_the_row_gives_the_script_acts_only_inside_the_sandbox(self):
        trace = self.base / "trace"
        command = f"LD_DEBUG=libs LD_DEBUG_OUTPUT={trace} {self.row('fine')}"
        self.taken(command, *self.pin())
        self.assertEqual(list(self.base.glob("trace*")), [])
        subprocess.run(["bash", "-c", command], check=True)
        self.assertNotEqual(list(self.base.glob("trace*")), [])

    def test_the_check_gets_what_the_row_gives_the_script_as_the_shell_would_write_it(self):
        home = Path(self.env["HOME"])
        self.taken(f"KVB_STEP=~/one:~/two {self.row('given', f'{home}/one:{home}/two')}", *self.pin())
        self.refused(f"KVB_STEP=other {self.row('given')}", "step.py --check says no: exit 4", *self.pin())

    def test_a_value_the_shell_leaves_alone_is_asked_and_one_it_writes_is_a_note(self):
        for value in ("https://h/p?x=1", "*.txt", "[::1]:80", "{a,b}"):
            with self.subTest(value=value):
                self.refused(f"KVB_STEP={value} {self.row('given')}", "step.py --check says no: exit 4", *self.pin())
        place = f"{self.env['HOME']}/one"
        for at, word in enumerate(("KVB_STEP=$HOME/one", "KVB_STEP='~/one'", "KVB_STEP=~/'one'", "env KVB_STEP=~/{one,two}", "KVB_STEP=`pwd`/one", 'env KVB_STEP="$(pwd)/one"', 'env "KVB_STEP=~/one"')):
            with self.subTest(word=word):
                done = self.add(f"tried{at}", f"{word} {self.row('given', place)}", *self.pin())
                self.assertEqual((done.returncode, done.stderr), (0, "operator: not tried: step.py offers --check, which did not run: the shell writes a word of its call first; check it by hand\n"))

    def test_a_second_call_that_gives_the_script_something_else_is_asked_too(self):
        calls = [offered.Call(str(self.script), [sys.executable, str(self.script), "--check", "given", "one"], 1, str(self.base), {"KVB_STEP": step}, True) for step in ("one", "two")]
        pins = base.operator_script.module("kvb_operator_pins", base.operator_script.PINS)
        self.assertEqual(list(offered.asked(calls, {}, pins, readonly, childrun)), [(True, "step.py --check says no: exit 4")])

    def lone(self, text: str) -> offered.Call:
        """Returns the call of a script that starts by its own name."""
        path = self.base / "lone"
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
        return offered.Call(str(path), [str(path), "--check"], 0, str(self.base), {}, True)

    def test_a_script_only_a_shell_can_start_is_not_tried_and_refuses_nothing(self):
        call = self.lone("# --check: nothing\ntrue\n")
        with contextlib.redirect_stderr(io.StringIO()) as said:
            self.assertEqual(offered.answer(call, None, SCRIPTS / "readonly.py", childrun.ended), (False, "lone offers --check, which did not run: the sandbox could not start it"))
            self.assertEqual(offered.answer(call, Path(call.script).read_bytes(), SCRIPTS / "readonly.py", childrun.ended), (True, "lone --check says no: exit 126"))
        self.assertIn("Exec format error", said.getvalue())
        subprocess.run(["bash", "-c", call.script], check=True)

    def test_a_script_that_cannot_start_or_says_no_with_125_itself_refuses_the_row(self):
        for text, code, shells in (("#!/opt/none/python3\n# --check: nothing\n", 127, (126, 127)), ("#!/bin/sh\n# --check: nothing\nexit 125\n", 125, (125,))):
            with self.subTest(code=code), contextlib.redirect_stderr(io.StringIO()):
                call = self.lone(text)
                self.assertEqual(offered.answer(call, None, SCRIPTS / "readonly.py", childrun.ended), (True, f"lone --check says no: exit {code}"))
                self.assertIn(subprocess.run(["bash", "-c", call.script], check=False, capture_output=True).returncode, shells)

    def test_a_sandbox_that_cannot_be_closed_is_not_tried_and_refuses_nothing(self):
        box = self.base / "readonly.py"
        box.write_text((SCRIPTS / "readonly.py").read_text(encoding="utf-8").replace("444, 445, 446", "444, 445, -1"), encoding="utf-8")
        call = self.lone("#!/bin/sh\n# --check: nothing\ntouch ran\n")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(offered.answer(call, None, box, childrun.ended), (False, "lone offers --check, which did not run: the sandbox could not start it"))
        self.assertFalse((self.base / "ran").exists())


class TestNoSandbox(Asked):
    def test_without_a_sandbox_the_check_does_not_run_and_the_row_says_so(self):
        call = offered.Call(str(self.script), [sys.executable, str(self.script), "--check", "writes", str(self.place)], 1, str(self.base), {}, True)
        bare = SimpleNamespace(available=lambda: False, __file__=str(SCRIPTS / "readonly.py"))
        self.assertEqual(list(offered.asked([call], {}, base.operator_script.module("kvb_operator_pins", base.operator_script.PINS), bare, childrun)), [(False, "step.py offers --check, which did not run: this machine has no sandbox to keep it from writing")])
        self.assertFalse(self.place.exists())

    def test_a_no_that_an_earlier_step_may_still_change_is_a_note(self):
        pins, box = base.operator_script.module("kvb_operator_pins", base.operator_script.PINS), SimpleNamespace(available=lambda: True, __file__=str(SCRIPTS / "readonly.py"))
        for sure in (True, False):
            with self.subTest(sure=sure):
                call = offered.Call(str(self.script), [sys.executable, str(self.script), "--check", "no", "x"], 1, str(self.base), {}, sure)
                self.assertEqual(list(offered.asked([call], {}, pins, box, SimpleNamespace(ended=lambda *_: (3, "")))), [(sure, "step.py --check says no: exit 3")])

    def test_a_check_that_never_ends_is_stopped_and_refuses_the_row(self):
        call = offered.Call("/x/slow.sh", ["/x/slow.sh"], 0, str(self.base), {}, True)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(offered.answer(call, None, SCRIPTS / "readonly.py", lambda *_: (None, "")), (True, f"slow.sh --check gave no answer in {offered.SECONDS} s"))
        self.assertEqual(childrun.ended(["sleep", "60"], "/", dict(os.environ), 0.2), (None, ""))


if __name__ == "__main__":
    unittest.main()
