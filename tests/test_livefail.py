from __future__ import annotations

import collections
import concurrent.futures
import contextlib
import datetime
import importlib.util
import io
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
import unittest.mock
from pathlib import Path

LIVEFAIL = Path(__file__).resolve().parents[1] / "skills" / "kvb-org-queue" / "scripts" / "livefail.py"
SECONDS = re.compile(r"\d+\.\d+s")
DEADLINE = 60
MADE = """
    import pathlib, time, unittest
    import pytest

    HERE = pathlib.Path(__file__).parent

    def test_passes():
        pass

    def test_fails():
        assert 1 == 2

    @pytest.fixture
    def database():
        raise RuntimeError("no database")

    def test_setup_fails(database):
        pass

    class TestParts(unittest.TestCase):
        def test_parts(self):
            for part in ("bolt", "nut"):
                with self.subTest(part=part):
                    self.assertEqual(part, "bolt")
"""
WAITS = """
    def test_slow():
        while not (HERE / "go").exists():
            time.sleep(0.01)
"""
FAILURES = collections.Counter([
    ("test_made.py::test_fails", "call", "assert 1 == 2"),
    ("test_made.py::test_setup_fails", "setup", "RuntimeError: no database"),
    ("test_made.py::TestParts::test_parts (part=nut)", "call", "AssertionError: 'nut' != 'bolt'"),
])
XDIST = unittest.skipUnless(importlib.util.find_spec("xdist"), "needs pytest-xdist")


def random_text(length: int) -> str:
    return "".join("aB3dE5gH7jK9mN1pQ2rS4tU6"[index * 7 % 24] for index in range(length))


def pieces_of(value: str, text: str) -> list[str]:
    return [value[at:at + 8] for at in range(len(value) - 7) if value[at:at + 8] in text]


def load():
    spec = importlib.util.spec_from_file_location("livefail_under_test", LIVEFAIL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def named(rows: list[dict]) -> collections.Counter:
    # Trip-wire: pytest 9.1 quotes a subtest's parameter twice on its way through pytest-xdist.
    return collections.Counter((re.sub("[\"']", "", row["test"]), row["phase"], row["error"].splitlines()[0]) for row in rows)


@unittest.skipUnless(importlib.util.find_spec("pytest"), "needs pytest")
class LivefailCase(unittest.TestCase):
    def setUp(self) -> None:
        kept = tempfile.TemporaryDirectory()
        self.addCleanup(kept.cleanup)
        self.folder = Path(kept.name).resolve() / "made"
        self.folder.mkdir()
        self.live = self.folder.parent / "live.jsonl"
        self.plain = {key: value for key, value in os.environ.items() if not key.startswith(("PYTEST_", "KVB_LIVEFAIL"))}

    def made(self, *parts: str) -> None:
        (self.folder / "test_made.py").write_text("".join(map(textwrap.dedent, parts)), encoding="utf-8")

    def command(self, *args: str) -> list[str]:
        return [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *args]

    def loaded(self, live: Path | None) -> dict[str, str]:
        given = {} if live is None else {"KVB_LIVEFAIL": str(live)}
        return {**self.plain, "PYTHONPATH": str(LIVEFAIL.parent), **given}

    def run_made(self, *args: str, env: dict[str, str]) -> subprocess.CompletedProcess:
        return subprocess.run(self.command(*args), cwd=self.folder, env=env, capture_output=True, text=True, errors="backslashreplace", check=False, timeout=DEADLINE)

    def rows(self) -> list[dict]:
        return [json.loads(line) for line in self.live.read_text(encoding="utf-8").splitlines()] if self.live.exists() else []


class TestLiveFile(LivefailCase):
    def read_while_running(self, *args: str) -> list[dict]:
        """Returns:
            What the live file held after the run, checked to be the three
            failures it held while test_slow was still waiting.
        """
        self.made(MADE, WAITS)
        with subprocess.Popen(self.command("-p", "livefail", *args), cwd=self.folder, env=self.loaded(self.live),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as run:
            try:
                deadline = time.monotonic() + DEADLINE
                while len(self.rows()) < len(FAILURES) and time.monotonic() < deadline:
                    time.sleep(0.01)
                early = self.rows()
                self.assertIsNone(run.poll())
            finally:
                (self.folder / "go").touch()
            self.assertEqual(run.wait(DEADLINE), 1)
        self.assertEqual(named(early), FAILURES)
        self.assertEqual(self.rows(), early)
        return early

    def test_every_failure_stands_in_the_file_while_a_later_test_still_runs(self):
        begun = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
        rows = self.read_while_running()
        self.assertEqual([(row["done"], row["all"]) for row in rows], [(2, 5), (3, 5), (4, 5)])
        for row in rows:
            self.assertTrue(begun <= datetime.datetime.fromisoformat(row["at"]) <= datetime.datetime.now(datetime.UTC), row["at"])
        self.assertEqual(self.live.stat().st_mode & 0o777, 0o600)

    @XDIST
    def test_two_workers_write_each_failure_once_and_count_the_tests_of_both(self):
        rows = self.read_while_running("-n", "2")
        done = [row["done"] for row in rows]
        self.assertEqual(done, sorted(done))
        self.assertLessEqual(done[-1], 5)
        self.assertGreaterEqual(done[-1], len(FAILURES))
        self.assertEqual({row["all"] for row in rows}, {5})

    @XDIST
    def test_a_test_another_worker_still_runs_is_not_done(self):
        self.made("""
            import pathlib, time

            HERE = pathlib.Path(__file__).parent

            def test_waits():
                (HERE / "started").touch()
                while not (HERE.parent / "live.jsonl").stat().st_size:
                    time.sleep(0.01)

            def test_fails():
                while not (HERE / "started").exists():
                    time.sleep(0.01)
                assert False
        """)
        self.run_made("-p", "livefail", "-n", "2", env=self.loaded(self.live))
        self.assertEqual([(row["done"], row["all"]) for row in self.rows()], [(1, 2)])

    @XDIST
    def test_a_worker_that_dies_is_one_failure_of_the_test_it_ran(self):
        self.made("import os\ndef test_dies():\n    os._exit(3)\ndef test_passes():\n    pass\n")
        self.run_made("-p", "livefail", "-n", "2", env=self.loaded(self.live))
        [row] = self.rows()
        self.assertEqual((row["test"], row["error"].count("crashed")), ("test_made.py::test_dies", 1))

    def test_a_test_that_fails_in_call_and_teardown_and_a_strict_xpass_are_written(self):
        self.made("""
            import pytest

            @pytest.fixture
            def closing():
                yield
                raise ValueError("still open")

            def test_twice(closing):
                assert not "left"

            @pytest.mark.xfail(strict=True, reason="known")
            def test_mended():
                pass

            @pytest.mark.xfail
            def test_known():
                assert False

            def test_parts_and_more(subtests):
                with subtests.test("first", size=1):
                    assert False
                raise KeyError("more")

            @pytest.mark.xfail(strict=True, raises=KeyError, reason="both")
            def test_parts_and_mended(subtests):
                with subtests.test("part", size=3):
                    assert False

            def test_parts_only(subtests):
                with subtests.test("only", size=2):
                    assert False
        """)
        self.run_made("-p", "livefail", env=self.loaded(self.live))
        self.assertEqual([(row["test"].partition("::")[2], row["phase"]) for row in self.rows()], [
            ("test_twice", "call"), ("test_twice", "teardown"), ("test_mended", "call"),
            ("test_parts_and_more [first] (size=1)", "call"), ("test_parts_and_more", "call"),
            ("test_parts_and_mended [part] (size=3)", "call"), ("test_parts_and_mended", "call"),
            ("test_parts_only [only] (size=2)", "call"),
        ])


    def test_a_test_that_patches_what_writes_the_line_keeps_its_line(self):
        self.made("""
            import builtins, json, os, time
            import pytest

            def broken(*args, **kwargs):
                raise OSError("patched")

            @pytest.mark.parametrize("module, name", [(os, "write"), (os, "open"), (os, "close"), (json, "dumps"), (time, "gmtime"), (time, "strftime"), (builtins, "open")])
            def test_patched(module, name, monkeypatch):
                monkeypatch.setattr(module, name, broken)
                assert False

            def test_closed():
                os.closerange(3, 256)
                assert False
        """)
        self.run_made("-s", "-p", "livefail", env=self.loaded(self.live))
        self.assertEqual(len(self.rows()), 8)

    def test_each_run_of_one_process_writes(self):
        self.made("def test_fails():\n    assert False\n")
        twice = "import pytest, subprocess, sys; pytest.main(); pytest.main(); subprocess.run([sys.executable, '-m', 'pytest'])"
        subprocess.run([sys.executable, "-c", twice], cwd=self.folder, env={**self.loaded(self.live), "PYTEST_ADDOPTS": "-p livefail"},
                       stdout=subprocess.DEVNULL, check=True, timeout=DEADLINE)
        self.assertEqual(len(self.rows()), 3)


class TestTheRunStaysAsItIs(LivefailCase):
    def seen(self, *args: str, env: dict[str, str]) -> tuple[int, str, str]:
        run = self.run_made(*args, env=env)
        return run.returncode, SECONDS.sub("s", run.stdout), SECONDS.sub("s", run.stderr)

    def test_the_output_is_the_same_without_the_variable_and_with_it(self):
        self.made(MADE)
        without = self.seen(env=self.plain)
        self.assertEqual(without[0], 1)
        self.assertEqual(self.seen("-p", "livefail", env=self.loaded(None)), without)
        self.assertEqual(list(self.folder.parent.iterdir()), [self.folder])
        self.assertEqual(self.seen("-p", "livefail", env=self.loaded(self.live)), without)
        self.assertEqual(named(self.rows()), FAILURES)

    def test_a_file_that_cannot_be_written_gives_one_warning_and_the_same_end(self):
        self.made(MADE)
        end = self.seen("-W", "error", env=self.plain)
        os.mkfifo(self.folder.parent / "pipe")
        for path in ("/dev/full", self.folder.parent / "pipe", self.folder.parent / "missing" / "live.jsonl", self.folder):
            with self.subTest(path=str(path)):
                code, out, err = self.seen("-W", "error", "-p", "livefail", env=self.loaded(path))
                warnings = [line for line in out.splitlines() if line.startswith("livefail: ")]
                self.assertEqual(len(warnings), 1, out)
                self.assertIn(str(path), warnings[0])
                self.assertEqual((code, out.splitlines()[-1], err), (end[0], end[1].splitlines()[-1], end[2]))

    def test_a_file_that_breaks_while_the_run_goes_on_gives_one_warning(self):
        self.made(MADE, """
            def test_breaks():
                live = HERE.parent / "live.jsonl"
                live.unlink()
                live.mkdir()

            def test_fails_later():
                assert False

            def test_fails_last():
                assert False
        """)
        run = self.run_made("-p", "livefail", env=self.loaded(self.live))
        self.assertEqual(run.stdout.count("livefail: cannot write to "), 1)
        self.assertIn(" 4 failed, ", run.stdout.splitlines()[-1])

    def test_a_file_that_is_there_becomes_private_and_a_link_is_left_alone(self):
        self.made(MADE)
        self.live.touch(0o644)
        link = self.folder.parent / "link.jsonl"
        link.symlink_to(self.folder / "test_made.py")
        self.run_made("-p", "livefail", env=self.loaded(self.live))
        self.assertEqual((self.live.stat().st_mode & 0o777, named(self.rows())), (0o600, FAILURES))
        before = (self.folder / "test_made.py").read_bytes()
        self.assertIn("livefail: cannot write to ", self.run_made("-p", "livefail", env=self.loaded(link)).stdout)
        self.assertEqual((self.folder / "test_made.py").read_bytes(), before)

    def test_a_line_the_file_does_not_take_whole_or_another_user_could_read_is_refused(self):
        for name, wrong in (("write", lambda file, line: len(line) - 1), ("geteuid", lambda: os.geteuid() + 1)):
            module = load()
            self.live.unlink(missing_ok=True)
            with self.subTest(name=name), unittest.mock.patch.object(module, name, wrong):
                self.assertRaises(OSError, module.Recorder({"KVB_LIVEFAIL": str(self.live)}).append, b"line\n")
                self.assertEqual(self.live.read_bytes(), b"")

    def test_a_pytest_a_test_starts_writes_nothing_and_finds_the_standard_library(self):
        inner = "def test_inner():\n    import queue\n    assert queue.__file__ == {!r}\n    assert False, 'inner'\n"
        self.made(f"""
            import subprocess, sys

            def test_outer(tmp_path):
                (tmp_path / "test_inner.py").write_text({inner.format(queue.__file__)!r})
                run = subprocess.run([sys.executable, "-m", "pytest", "-q", str(tmp_path)], capture_output=True, text=True)
                assert "AssertionError: inner" in run.stdout, run.stdout + run.stderr

            def test_fails():
                assert False
        """)
        self.run_made(env={**self.loaded(self.live), "PYTEST_ADDOPTS": "-q -p livefail"})
        self.assertEqual([row["test"] for row in self.rows()], ["test_made.py::test_fails"])


class TestError(LivefailCase):
    def errors(self, *parts: str) -> list[dict]:
        self.made(*parts)
        self.run_made("-p", "livefail", env=self.loaded(self.live))
        return self.rows()

    def test_a_long_error_keeps_its_message_and_its_last_lines(self):
        for width in (10, 150, 5000):
            with self.subTest(width=width):
                self.live.unlink(missing_ok=True)
                [row] = self.errors(f"def test_long():\n    raise ValueError('broken\\n' + '\\n'.join(str(n) + ' ' + 'x' * {width} for n in range(40)))\n")
                lines = row["error"].splitlines()
                self.assertEqual((lines[0], lines[-1]), ("ValueError: broken", "test_made.py:2: ValueError"))
                self.assertLessEqual(len(lines), 20)
                self.assertLessEqual(len(row["error"]), 2000)

    def test_an_error_without_a_frame_starts_with_its_reason(self):
        [missing, plain] = self.errors("""
            import pytest

            def test_missing(nowhere):
                pass

            def test_plain():
                pytest.fail("said plainly", pytrace=False)
        """)
        self.assertEqual(missing["error"].splitlines()[0], "fixture 'nowhere' not found")
        self.assertEqual(plain["error"].splitlines()[0], "Failed: said plainly")

    def test_text_no_encoding_takes_and_printed_escapes_are_written(self):
        [row] = self.errors("def test_bytes():\n    raise ValueError('caf\\xe9 \\udcff ' + repr('a\\nb\\tc') + ' \\x00 \\x1b[31mred\\x1b[0m')\n")
        self.assertEqual(row["error"].splitlines()[0], "ValueError: caf\xe9 \udcff 'a\\nb\\tc' \\x00 red")

    def test_a_short_password_masks_nothing_else(self):
        [row] = self.errors("def test_login():\n    raise ValueError('http://me:' + 'go@db refused, go on')\n")
        self.assertEqual(row["error"].splitlines()[0], "ValueError: [masked]db refused, go on")

    def test_no_piece_of_a_secret_reaches_the_file(self):
        secrets = {
            "token": "ghp_" + random_text(36),
            "random": random_text(48),
            "login": "https://bot:" + "plain-words-here" + "@example.org/x",
            "pem": "-----BEGIN RSA " + "PRIVATE KEY-----\n" + "\n".join(["ab/" + random_text(30)] * 40) + "\n-----END RSA " + "PRIVATE KEY-----\n",
        }
        self.made(f"""
            import unittest

            SECRETS = {secrets!r}

            class TestSecrets(unittest.TestCase):
                def test_compared(self):
                    for value in SECRETS.values():
                        assert value == "x"

                def test_each(self):
                    for name, value in SECRETS.items():
                        with self.subTest(value=value):
                            assert value == "x"
                        with self.subTest(name, how="unittest"):
                            self.assertEqual(["a", value], ["a", "x"])
                        with self.subTest(name, how="message"):
                            raise ValueError("refused " + value)
                        with self.subTest(name, how="long"):
                            raise ValueError("word " * 790 + value + " word" * 790)
        """)
        self.run_made("-p", "livefail", env=self.loaded(self.live))
        rows = self.rows()
        self.assertEqual(len(rows), 1 + 4 * len(secrets))
        hidden = {**secrets, "login": secrets["login"][len("https://bot:"):].partition("@")[0],
                  "pem": "".join(secrets["pem"].splitlines(keepends=True)[1:-1])}
        for row in rows:
            for name, value in hidden.items():
                with self.subTest(test=row["test"], secret=name):
                    self.assertEqual(pieces_of(value, row["test"] + row["error"]), [])

    def test_a_test_keeps_its_name_and_only_its_parameters_are_masked(self):
        key = "ghp_" + random_text(36)
        [row] = self.errors(f"""
            import pytest

            class TestHubAQrOfSha256X509V3:
                @pytest.mark.parametrize("key", ["{key}"])
                def test_p256_es256_v3_x509_a1(self, key):
                    assert False
        """)
        self.assertEqual(row["test"], "test_made.py::TestHubAQrOfSha256X509V3::test_p256_es256_v3_x509_a1[[masked]]")

    def test_a_value_given_to_a_secret_name_is_replaced(self):
        for value in ("plain-words-one-after-another", "plain-words-before-" + "sk-" + "a" * 24):
            with self.subTest(value=value):
                self.live.unlink(missing_ok=True)
                [row] = self.errors(f"def test_config():\n    raise ValueError(\"password = '{value}'\")\n")
                self.assertEqual(row["error"].splitlines()[0], "ValueError: password = '[masked]'")
                self.assertEqual(pieces_of(value, row["error"]), [])

    def test_a_secret_at_the_edge_of_what_is_kept_leaves_no_piece(self):
        module = load()
        secret = module.Secrets(module.leaks(), [])
        password = "plain-words-one-after-another"
        pad = "a b\n" * module.CHARS
        for value, text in ((random_text(36), "ghp_" + random_text(36)), (password, f"password = '{password}'")):
            for at in range(len(pad), len(pad + text) + 1):
                for start, end in ((at, at + 200), (at - 200, at)):
                    with self.subTest(text=text[:8], start=start, end=end):
                        self.assertEqual(pieces_of(value, secret.masked(pad + text + pad, start, end)), [])

    def test_no_piece_of_a_secret_stays_where_its_text_is_cut_skipped_wrapped_or_escaped(self):
        self.made("""
            import unittest
            import pytest

            PASSWORD, OTHER = "correct-horse-" + "battery-staple", "some-words-in-a-row-of-words"
            RANDOM = "eRqhqWJYAXeRpz" + "ds3mOjAqnJ"
            KEY_ID = "AK" + "IA" + "Q7RZ" * 4
            HEAD = "-----BEGIN RSA " + "PRIVATE KEY-----\\n"
            WORDS = "the job of the night cannot reach the store " * 30
            FORMS = ["postgresql://service_account_production_eu:" + "%s@db.example.org/app", 'password = "%s"']
            form = pytest.mark.parametrize("form", FORMS, ids=["login", "name"])
            equal = unittest.TestCase().assertEqual

            @form
            def test_skipped(form):
                text = WORDS[:50] + form + WORDS[:70]
                assert text % PASSWORD == text % OTHER

            def test_skipped_behind(): assert FORMS[1] % PASSWORD + WORDS[:70] == FORMS[1] % ("x" + PASSWORD[1:]) + WORDS[:70]

            def test_skipped_header():
                assert HEAD + PASSWORD == HEAD + OTHER

            @form
            @pytest.mark.parametrize("before", range(0, 60, 5))
            def test_cut_by_unittest(form, before):
                equal(WORDS[:before] + " " + form % PASSWORD + " and gave up", "ok")

            @form
            @pytest.mark.parametrize("before", range(520, 640, 9))
            def test_cut_by_pytest(form, before):
                assert WORDS[:before] + " " + form % PASSWORD + " and gave up " + WORDS[:300] == "ok"

            @form
            @pytest.mark.parametrize("before", range(1, 76, 7))
            def test_wrapped(form, before):
                equal([(WORDS[:before] + " " + form % PASSWORD).encode()], [])

            @form
            @pytest.mark.parametrize("before", range(4, 76, 7))
            @pytest.mark.parametrize("turn", [1, -1])
            def test_wrapped_beside_another(form, before, turn):
                equal(*[[(WORDS[:before] + " " + form % word).encode() for word in words] for words in ((PASSWORD, "a"), (OTHER, "b"))][::turn])

            @pytest.mark.parametrize("before", range(1, 76, 7))
            def test_wrapped_behind_its_name(before):
                equal([WORDS[:before] + " " + FORMS[1] % PASSWORD + " " + WORDS[:80]], [])

            @pytest.mark.parametrize("text", [
                "%r" % ("start\\n" + KEY_ID + "\\n"), "%r" % ("start\\t" + KEY_ID), "\\x1b[31m" + KEY_ID + "\\x1b[0m", "%r" % ("\\x1b[31m" + KEY_ID),
                "bad config: %r" % str({"password": PASSWORD, "note": "it's"}),
            ], ids=["newline", "tab", "colour", "printed colour", "quote"])
            def test_escaped(text):
                raise RuntimeError(text)

            @pytest.mark.parametrize("host, key", [("production-database-main", RANDOM)])
            def test_joined(host, key):
                assert False
        """)
        secrets = ("correct-horse-" + "battery-staple", "eRqhqWJYAXeRpz" + "ds3mOjAqnJ", "Q7RZ" * 4)
        for options in ([], ["-vvv", "-l", "--color=yes"], ["--tb=line"]):
            self.live.unlink(missing_ok=True)
            self.run_made("-p", "livefail", *options, env=self.loaded(self.live))
            rows = self.rows()
            self.assertEqual(len(rows), 2 + 1 + 1 + 2 * 12 + 2 * 14 + 2 * 11 + 2 * 2 * 11 + 11 + 5 + 1)
            for row in rows:
                with self.subTest(test=row["test"], options=options):
                    self.assertEqual([piece for value in secrets for piece in pieces_of(value, row["test"] + row["error"])], [], row["error"])

    def test_a_secret_is_hidden_wherever_its_report_shows_it(self):
        self.made(r"""
            import dataclasses, json, pprint, re, unittest
            import pytest

            PASSWORD, SLASHED = "correct-horse-" + "battery-staple", "Zt5NyMwQ/oLp3iUe/" + "YrT1qAsDfGh/jKlZxCv"
            KEY_ID, DASHED = "AK" + "IA" + "Q7RZ" * 4, "eRq-hqWJYAX" + "eRpzds3mOjAq"
            LOGIN = "postgresql://service_account:" + "%s@db.example.org/app"
            SIGNS, KEY = "aB3(dE5[gH7*jK9+mN1", "-----BEGIN RSA " + "PRIVATE KEY-----\n"
            WORDS = "the job of the night cannot reach the store and " * 3
            equal = unittest.TestCase().assertEqual

            @dataclasses.dataclass
            class Settings:
                user: str
                password: str

            @pytest.fixture
            def password():
                return PASSWORD

            def refused(password):
                return False

            def test_one_field(): assert Settings("me", PASSWORD) == Settings("me", "x")
            def test_fixture(password): assert refused(password)
            def test_not_in_the_log(password): assert password not in "connecting to " + LOGIN % PASSWORD
            def test_no_login_in_the_log(): assert PASSWORD not in "connecting to " + LOGIN % PASSWORD
            def test_no_sign_in_the_log(): assert "@" not in WORDS[:60] + LOGIN % PASSWORD + " and gave up"
            def test_login_with_signs(): raise OSError("no " + LOGIN % SIGNS + ", " + SIGNS)
            def test_long_message(): raise ValueError(PASSWORD + " refused\n" + "a b\n" * 2000 + 'password = "%s"\n' % PASSWORD + "a b\n" * 20_000)
            def test_two_lines(): equal(WORDS + '\npassword =\r\n"%s"\n' % PASSWORD + WORDS, "")
            def test_long_key(): raise ValueError(KEY + (SLASHED + "\n") * 200)
            def test_domain(): raise OSError("proxy http://CORP\\nancy:" + "%s@proxy.example.org refused" % PASSWORD)
            def test_next_line(): raise ValueError(repr('{"password":\n\t"%s"}' % PASSWORD))
            def test_expression(): raise ValueError(repr(re.escape('password = "%s"' % PASSWORD)))
            def test_colour(): raise ValueError(json.dumps("\x1b[31m" + KEY_ID) + repr("\x1b[0K" + KEY_ID) + ascii("\U0001f511" + KEY_ID))
            def test_dashes(): raise ValueError("no " + "-".join(["aB3", "dE5", "gH7", "jK9", "mN1", "pQ2", "rS4"]))
            def test_colour_inside(): raise ValueError('password = "%s"' % PASSWORD.replace("horse", "\x1b[01;31m\x1b[Khorse\x1b[m\x1b[K"))
            def test_colour_between(): raise ValueError("\x1b[1mkey\x1b[0m" + KEY_ID)

            @pytest.mark.parametrize("host, key", [("production-database-main", DASHED)])
            def test_between_parameters(host, key): assert False

            @pytest.mark.parametrize("more", range(40))
            def test_key_without_its_header(more): equal(WORDS[:100 + more] + "\n" + KEY + (SLASHED + "\n") * 3 + "=" * more, "ok")

            @pytest.mark.parametrize("before", range(40, 80, 5))
            def test_key_with_a_wrapped_header(before): raise ValueError(pprint.pformat([WORDS[:before] + KEY + (SLASHED + "\n") * 2]))

            @pytest.mark.parametrize("before", range(0, 80, 5))
            def test_first_line(before): assert False, pprint.pformat([(WORDS[:before] + LOGIN % PASSWORD + " " + WORDS[:50]).encode()])

            @pytest.mark.parametrize("before", range(0, 80, 5))
            def test_group(before):
                try:
                    equal([(WORDS[:before] + LOGIN % PASSWORD).encode()], [])
                except AssertionError as error:
                    raise ExceptionGroup("tasks", [error])

            class TestNames(unittest.TestCase):
                def test_parts(self):
                    with self.subTest(token=PASSWORD):
                        self.fail("no " + PASSWORD)

            setattr(TestNames, "test_login_0_" + KEY_ID, lambda self: self.fail("no"))
        """)
        secrets = ("correct-horse-" + "battery-staple", "Zt5NyMwQ/oLp3iUe/" + "YrT1qAsDfGh/jKlZxCv", "Q7RZ" * 4, "eRq-hqWJYAX" + "eRpzds3mOjAq",
                   "aB3(dE5[gH7*" + "jK9+mN1", "aB3-dE5-gH7-" + "jK9-mN1-pQ2-rS4")
        for options in ([], ["-n", "1"]) if importlib.util.find_spec("xdist") else ([],):
            self.live.unlink(missing_ok=True)
            self.run_made("-p", "livefail", *options, env=self.loaded(self.live))
            rows = self.rows()
            self.assertEqual(len(rows), 16 + 1 + 40 + 8 + 16 + 16 + 2)
            for row in rows:
                with self.subTest(test=row["test"], options=options):
                    self.assertEqual([piece for value in secrets for piece in pieces_of(value, row["test"] + row["error"])], [], row["error"])

    def test_no_piece_of_a_secret_stays_in_a_line_pytest_or_unittest_prints_rarely(self):
        module = load()
        secret = module.Secrets(module.leaks(), [])
        for printed in (
            "E     +     b'the job of the night postgres://admin:correct-horse'...",
            "AssertionError: 'the [31 chars]dmin:correct-horse[4 chars]ry-staple@db' != 'ok'",
            "E   AssertionError: 'a\\npassword = \"correct-horse-battery-staple\"\\nb' != 'ok'",
            "E   AssertionError: assert 'the job ...rse\\ncorrect-horse-battery-staple\\n-----END RSA KEY-----\\n' == 'ok'",
            "test_made.py::test_parts (token=\"'correct-horse-battery-staple'\")",
            "E   - [b\"the job can't reach postgres://admin:correct-horse\"\nE   -  b'-battery-staple@db.example.org/app']\nE   + []",
        ):
            with self.subTest(printed=printed):
                self.assertEqual(pieces_of("correct-horse-" + "battery-staple", secret.masked(printed, 0, len(printed))), [])

    def test_a_value_far_from_its_name_is_found(self):
        module = load()
        password = "plain-words-one-after-another"
        for at in (0, 3 * module.CHARS, *range(5 * module.CHARS - 50, 5 * module.CHARS)):
            with self.subTest(at=at):
                text = "a " * (at // 2) + f"password = '{password}'" + " a" * ((9 * module.CHARS - at) // 2)
                self.assertEqual(module.Secrets(module.leaks(), [text]).values, [password])

    def test_an_error_without_a_secret_stays_as_pytest_prints_it(self):
        self.made(r"""
            import json, unittest
            import pytest

            NAME = "bolt"
            LINES = "parts:\n" + "".join(f'- "item{number}"\n' for number in range(200))
            WORDS = "some words of a text that pprint wraps after eighty characters, and not one word earlier " * 2
            equal = unittest.TestCase().assertEqual

            def test_line_end(): assert "" == "\n"
            def test_line_end_as_key(): {}["\n"]
            def test_line_end_in_list(): assert ["a", "\n", "b"] == ["a", "b"]
            def test_dots(): raise ValueError(repr("Waiting...\nerror: no space\nWait...\n"))
            def test_tab(): raise ValueError(repr("a\nb\tc"))
            def test_backslash(): assert json.dumps('a"b') == '"a"b"'
            def test_folder(): assert "C:\\bolt\\" == "C:\\bolt"
            def test_skipped(): assert "a b " * 20 + "bolt" + " a b" * 20 == "a b " * 20 + "nuts" + " a b" * 20
            @pytest.mark.parametrize("version", ["a1B2c3D4e5F6g7"])
            def test_version(version): assert version == "a1B2c3"
            def test_table(): assert '"id","name"\n"1","bolt"\n' == '"id","name"\n"1","nut"\n'
            def test_bytes(): assert b"abc" == b"abd"
            def test_sets(): assert {b"bolt", b"nut"} == set()
            def test_names(): equal({"bolt", "nut "}, {"screw"})
            def test_wrapped(): equal([WORDS, 1], [WORDS, 2])
            def test_many_lines(): unittest.TestCase().assertIn("nut", LINES)
            def test_backslashes(): raise ValueError("bad pattern: " + "\\" * 200_000)
            def test_statement():
                raise ValueError(
                    "cannot read "
                    + NAME
                    + " in the folder")
        """)
        for options in ([], ["-vv", "-l"]):
            self.live.unlink(missing_ok=True)
            started = time.monotonic()
            shown = self.run_made("-p", "livefail", *options, env=self.loaded(self.live)).stdout
            self.assertLess(time.monotonic() - started, DEADLINE / 4)
            rows = self.rows()
            self.assertEqual(len(rows), 17)
            for row in rows:
                with self.subTest(test=row["test"], options=options):
                    first, _, rest = row["error"].partition("\n")
                    self.assertIn(row["test"], shown)
                    self.assertIn(first, shown)
                    self.assertIn(rest, shown)
                    self.assertGreater(len(rest.splitlines()), 1)

class TestJobEnvironment(LivefailCase):
    def test_every_pytest_of_a_job_writes_and_no_program_of_it_meets_the_queue_script(self):
        self.made(MADE)
        job = f"{sys.executable} -c 'import queue; print(queue.__file__)' && {sys.executable} -m pytest -q; {sys.executable} -m pytest -q -k test_fails"
        run = subprocess.run(["sh", "-c", job], cwd=self.folder, env=load().environment(self.plain, self.live), capture_output=True, text=True, check=False, timeout=DEADLINE)
        self.assertEqual(run.stdout.splitlines()[0], queue.__file__, run.stderr)
        self.assertEqual(named(self.rows()), FAILURES + collections.Counter(failure for failure in FAILURES if "test_fails" in failure[0]))

    def test_a_job_with_a_path_of_its_own_runs_as_before(self):
        self.made("def test_fails():\n    assert False\n")
        env = load().environment(self.plain, self.live)
        for command in (["env", "PYTHONPATH=.", sys.executable, "-m", "pytest"], [sys.executable, "-I", "-m", "pytest"]):
            with self.subTest(command=" ".join(command)):
                seen = [subprocess.run(command, cwd=self.folder, env=given, capture_output=True, text=True, check=False, timeout=DEADLINE) for given in (self.plain, env)]
                self.assertEqual(*[(run.returncode, SECONDS.sub("s", run.stdout), run.stderr) for run in seen])

    def test_what_the_job_already_sets_stays(self):
        given = {"PYTHONPATH": "/a:/b", "PYTEST_ADDOPTS": "-q", "OTHER": "kept"}
        self.assertEqual(load().environment(given, self.live), {
            **given, "PYTHONPATH": f"/a:/b:{self.live.parent / 'livefail'}", "KVB_LIVEFAIL": str(self.live),
        })

    def test_a_link_to_another_or_no_file_is_made_anew(self):
        link = self.live.parent / "livefail" / "livefail.py"
        link.parent.mkdir()
        other = self.folder / "other.py"
        other.touch()
        for target in (other, self.folder / "gone.py"):
            with self.subTest(target=target.name):
                link.unlink(missing_ok=True)
                link.symlink_to(target)
                load().environment(self.plain, self.live)
                self.assertEqual(link.resolve(), LIVEFAIL)

    def test_jobs_that_start_at_once_all_get_the_plugin(self):
        module = load()
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            for _ in range(20):
                shutil.rmtree(self.live.parent / "livefail", ignore_errors=True)
                given = list(pool.map(lambda _: module.environment(self.plain, self.live), range(8)))
                self.assertEqual({env["KVB_LIVEFAIL"] for env in given}, {str(self.live)})
        self.assertEqual(sorted(path.name for path in (self.live.parent / "livefail").iterdir()), ["livefail-1.dist-info", "livefail.py"])

    def test_a_relative_file_is_the_same_for_a_job_in_another_folder(self):
        with contextlib.chdir(self.live.parent):
            env = load().environment(self.plain, Path(self.live.name))
        self.assertEqual((env["KVB_LIVEFAIL"], env["PYTHONPATH"].split(os.pathsep)[-1]), (str(self.live), str(self.live.parent / "livefail")))

    def test_a_folder_that_refuses_the_link_or_is_open_to_others_leaves_the_job_as_it_was(self):
        self.made("")
        for name in ("open", "linked", "inner", "shared", "a:b"):
            (self.folder / name).mkdir()
        (self.folder / "shared").chmod(0o777)
        (self.folder / "open" / "livefail").mkdir()
        (self.folder / "open" / "livefail").chmod(0o777)
        (self.folder / "linked" / "livefail").symlink_to(self.folder / "inner")
        (self.folder / "inner" / "livefail").mkdir(0o700)
        (self.folder / "inner" / "livefail" / "livefail-1.dist-info").mkdir()
        (self.folder / "inner" / "livefail" / "livefail-1.dist-info").chmod(0o770)
        for place in ("test_made.py", "open", "linked", "inner", "shared", "a:b"):
            told = io.StringIO()
            with self.subTest(place=place), contextlib.redirect_stderr(told):
                self.assertEqual(load().environment(self.plain, self.folder / place / "live.jsonl"), self.plain)
                self.assertEqual(len(told.getvalue().splitlines()), 1)


class TestShow(LivefailCase):
    def show(self, path: Path, **env: str) -> tuple[int, str, str]:
        run = subprocess.run([sys.executable, str(LIVEFAIL), "show", str(path)], env={**self.plain, **env}, capture_output=True, text=True, check=False, timeout=DEADLINE)
        return run.returncode, run.stdout, run.stderr

    def test_it_prints_percent_test_and_first_line_and_names_a_cut_line(self):
        rows = [
            {"at": "", "done": 3, "all": 20, "test": "test_a.py::test_b", "phase": "call", "error": "assert 1 == 2\nmore"},
            {"at": "", "done": 20, "all": 20, "test": "test_a.py::test_c", "phase": "setup", "error": "\x1b[31mred\udcff"},
        ]
        self.live.write_text("\n".join([*map(json.dumps, rows), '{"at": "20']), encoding="utf-8")
        code, out, err = self.show(self.live)
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [" 15 %  test_a.py::test_b  assert 1 == 2", "100 %  test_a.py::test_c  ?[31mred?"])
        self.assertIn("line 3 ", err)

    def test_a_character_the_output_lacks_hides_no_failure(self):
        self.live.write_text(json.dumps({"done": 1, "all": 2, "test": "test_a.py::test_caf\xe9", "error": "x"}), encoding="utf-8")
        self.assertEqual(self.show(self.live, PYTHONIOENCODING="ascii"), (0, " 50 %  test_a.py::test_caf?  x\n", ""))

    def test_a_file_it_cannot_read_exits_2(self):
        code, out, err = self.show(self.live)
        self.assertEqual((code, out), (2, ""))
        self.assertIn(str(self.live), err)


if __name__ == "__main__":
    unittest.main()
