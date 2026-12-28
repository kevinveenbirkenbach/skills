from __future__ import annotations

import importlib.util
import json
import time
import types
import unittest

from _livefail_support import (
    DEADLINE,
    LIVEFAIL,
    LivefailCase,
    load,
    pieces_of,
    random_text,
)


class TestError(LivefailCase):
    def errors(self) -> dict[str, str]:
        """Returns:
            The error of each test of errors/messages.py by its name.
        """
        self.made("errors/messages.py")
        self.run_made("-p", "livefail", env=self.loaded(self.live))
        return {row["test"].partition("::")[2]: row["error"] for row in self.rows()}

    def rows_given(self, secrets: dict[str, str | list[str]], *options: str) -> list[dict]:
        self.made("errors/given.py")
        self.run_made("-p", "livefail", *options, env={**self.loaded(self.live), "SECRETS": json.dumps(secrets)})
        return self.rows()

    def assert_hidden(self, secrets: tuple[str, ...], failures: int, *options: str) -> None:
        self.live.unlink(missing_ok=True)
        self.run_made("-p", "livefail", *options, env=self.loaded(self.live))
        rows = self.rows()
        self.assertEqual(len(rows), failures)
        for row in rows:
            with self.subTest(test=row["test"], options=options):
                self.assertEqual([piece for value in secrets for piece in pieces_of(value, row["test"] + row["error"])], [], row["error"])

    def test_a_long_error_keeps_its_message_and_its_last_lines(self):
        errors = self.errors()
        for width in (10, 150, 5000):
            with self.subTest(width=width):
                error = errors[f"test_long[{width}]"]
                lines = error.splitlines()
                self.assertEqual((lines[0], lines[-1]), ("ValueError: broken", "test_made.py:6: ValueError"))
                self.assertLessEqual(len(lines), 20)
                self.assertLessEqual(len(error), 2000)

    def test_the_first_line_of_an_error_is_its_reason(self):
        self.assertEqual({test: error.splitlines()[0] for test, error in self.errors().items() if "[" not in test}, {
            "test_missing": "fixture 'nowhere' not found",
            "test_plain": "Failed: said plainly",
            "test_bytes": "ValueError: caf\xe9 \udcff 'a\\nb\\tc' \\x00 red",
            "test_login": "ValueError: [masked]db refused, go on",
        })

    def test_no_piece_of_a_secret_reaches_the_file(self):
        secrets = {
            "token": "ghp_" + random_text(36),
            "random": random_text(48),
            "login": "https://bot:" + "plain-words-here" + "@example.org/x",
            "pem": "-----BEGIN RSA " + "PRIVATE KEY-----\n" + "\n".join(["ab/" + random_text(30)] * 40) + "\n-----END RSA " + "PRIVATE KEY-----\n",
        }
        rows = self.rows_given(secrets, "-k", "TestSecrets")
        self.assertEqual(len(rows), 1 + 4 * len(secrets))
        hidden = {**secrets, "login": secrets["login"][len("https://bot:"):].partition("@")[0],
                  "pem": "".join(secrets["pem"].splitlines(keepends=True)[1:-1])}
        for row in rows:
            for name, value in hidden.items():
                with self.subTest(test=row["test"], secret=name):
                    self.assertEqual(pieces_of(value, row["test"] + row["error"]), [])

    def test_a_test_keeps_its_name_and_only_its_parameters_are_masked(self):
        [row] = self.rows_given({"token": "ghp_" + random_text(36), "named": []}, "-k", "TestHub")
        self.assertEqual(row["test"], "test_made.py::TestHubAQrOfSha256X509V3::test_p256_es256_v3_x509_a1[[masked]]")

    def test_a_value_given_to_a_secret_name_is_replaced(self):
        values = ["plain-words-one-after-another", "plain-words-before-" + "sk-" + "a" * 24]
        rows = self.rows_given({"token": "", "named": values}, "-k", "test_config")
        self.assertEqual(len(rows), len(values))
        for value, row in zip(values, rows, strict=True):
            with self.subTest(value=value):
                self.assertEqual(row["error"].splitlines()[0], "ValueError: password = '[masked]'")
                self.assertEqual(pieces_of(value, row["error"]), [])

    def test_a_secret_at_the_edge_of_what_is_kept_leaves_no_piece(self):
        module = load(LIVEFAIL)
        secret = module.Secrets(module.neighbour(module.LEAKS, "main"), [])
        password = "plain-words-one-after-another"
        pad = "a b\n" * module.CHARS
        for value, text in ((random_text(36), "ghp_" + random_text(36)), (password, f"password = '{password}'")):
            for at in range(len(pad), len(pad + text) + 1):
                for start, end in ((at, at + 200), (at - 200, at)):
                    with self.subTest(text=text[:8], start=start, end=end):
                        self.assertEqual(pieces_of(value, secret.masked(pad + text + pad, start, end)), [])

    def test_no_piece_of_a_secret_stays_where_its_text_is_cut_skipped_wrapped_or_escaped(self):
        self.made("errors/cut.py")
        secrets = ("correct-horse-" + "battery-staple", "eRqhqWJYAXeRpz" + "ds3mOjAqnJ", "Q7RZ" * 4)
        for options in ([], ["-vvv", "-l", "--color=yes"], ["--tb=line"]):
            self.assert_hidden(secrets, 2 + 1 + 1 + 2 * 12 + 2 * 14 + 2 * 11 + 2 * 2 * 11 + 11 + 5 + 1, *options)

    def test_a_secret_is_hidden_wherever_its_report_shows_it(self):
        self.made("errors/elsewhere.py")
        secrets = ("correct-horse-" + "battery-staple", "Zt5NyMwQ/oLp3iUe/" + "YrT1qAsDfGh/jKlZxCv", "Q7RZ" * 4, "eRq-hqWJYAX" + "eRpzds3mOjAq",
                   "aB3(dE5[gH7*" + "jK9+mN1", "aB3-dE5-gH7-" + "jK9-mN1-pQ2-rS4")
        for options in ([], ["-n", "1"]) if importlib.util.find_spec("xdist") else ([],):
            self.assert_hidden(secrets, 16 + 1 + 40 + 8 + 16 + 16 + 2, *options)

    def test_no_piece_of_a_secret_stays_in_a_line_pytest_or_unittest_prints_rarely(self):
        module = load(LIVEFAIL)
        secret = module.Secrets(module.neighbour(module.LEAKS, "main"), [])
        for printed in (
            "E     +     b'the job of the night postgres://admin:correct-horse'...",
            "AssertionError: 'the [31 chars]dmin:correct-horse[4 chars]ry-staple@db' != 'ok'",
            "E   AssertionError: 'a\\npassword = \"correct-horse-battery-staple\"\\nb' != 'ok'",
            "E   AssertionError: assert 'the job ...rse\\ncorrect-horse-battery-staple\\n-----END RSA KEY-----\\n' == 'ok'",
            "msg = \"'the job[99 chars]\\\\n=' != 'ok'\\n+ ok- the job ...KEY-----\\n- correct-horse-battery-staple\\n- =\"",
            "test_made.py::test_parts (token=\"'correct-horse-battery-staple'\")",
            "E   - [b\"the job can't reach postgres://admin:correct-horse\"\nE   -  b'-battery-staple@db.example.org/app']\nE   + []",
        ):
            with self.subTest(printed=printed):
                self.assertEqual(pieces_of("correct-horse-" + "battery-staple", secret.masked(printed, 0, len(printed))), [])

    def test_a_word_of_eight_characters_at_a_cut_is_masked_and_one_of_seven_stays(self):
        module = load(LIVEFAIL)
        secret = module.Secrets(module.neighbour(module.LEAKS, "main"), [])
        for word, shown in (("abcdefgh", "'[masked] is' == 'ok'"), ("abcdefg", "'abcdefg... is' == 'ok'")):
            text = f"'{word}... is' == 'ok'"
            with self.subTest(word=word):
                self.assertEqual(secret.masked(text, 0, len(text)), shown)

    def test_the_lines_below_a_cut_are_masked_however_often_their_ends_are_escaped(self):
        module = load(LIVEFAIL)
        secret = module.Secrets(module.neighbour(module.LEAKS, "main"), [])
        words = ["abcdefgh" * 2, "ijklmnop" * 2, "qrstuvwx" * 2]
        for end in ("\n", *(slashes + letters for slashes in ("\\", "\\" * 2, "\\" * 4) for letters in ("n", f"r{slashes}n"))):
            with self.subTest(end=end):
                text = "'..." + end + end.join(words) + end + "'"
                self.assertEqual([piece for word in words for piece in pieces_of(word, secret.masked(text, 0, len(text)))], [])

    def test_dashes_or_backslashes_behind_a_cut_do_not_hold_up_the_run(self):
        module = load(LIVEFAIL)
        secret = module.Secrets(module.neighbour(module.LEAKS, "main"), [])
        for text in ("." * 3000 + "\\" * 3000 + " x", "." * 1500 + "\n" + "-" * 1500 + " x", "..." + "-" * 3000 + " x", "...\n" + ("-" * 40 + "\n") * 40):
            with self.subTest(text=text[:5] + text[-5:]):
                started = time.process_time()
                secret.masked(text, 0, len(text))
                self.assertLess(time.process_time() - started, 5)

    def row_of(self, parameters: str, error: str) -> dict:
        module = load(LIVEFAIL)
        recorder = module.Recorder({"KVB_LIVEFAIL": str(self.live)})
        recorder.patterns, recorder.session = module.neighbour(module.LEAKS, "main"), types.SimpleNamespace(testscollected=1)
        return recorder.row(types.SimpleNamespace(
            nodeid=f"test_made.py::test_a[{parameters}]", head_line="test_a", location=("test_made.py", 0, "test_a"), when="call", longrepr=error, longreprtext=error,
        ))

    def test_long_parameters_do_not_hold_up_the_run(self):
        started = time.process_time()
        row = self.row_of("token" * 60_000, "assert False")
        self.assertLess(time.process_time() - started, 8)
        self.assertEqual(len(row["test"]), len("test_made.py::test_a") + 2000)

    def test_a_secret_far_behind_in_long_parameters_leaves_no_piece(self):
        password, key = "plain-words-one-after-another", "ghp_" + random_text(36)
        named = "a b\n" * 1200 + f"password = '{password}'\n" + "a b\n" * 20
        self.assertEqual(pieces_of(password, self.row_of(named, f"login refused for {password}")["error"]), [])
        for colours in (0, 330):
            for before in range(1960, 2001, 5):
                with self.subTest(colours=colours, before=before):
                    parameters = "\x1b[31ma \x1b[0m" * colours + "a " * (before // 2 - colours) + key
                    self.assertEqual(pieces_of(key, self.row_of(parameters, "assert False")["test"]), [])

    def test_a_value_far_from_its_name_is_found(self):
        module = load(LIVEFAIL)
        password = "plain-words-one-after-another"
        for at in (0, 3 * module.CHARS, *range(5 * module.CHARS - 50, 5 * module.CHARS)):
            with self.subTest(at=at):
                text = "a " * (at // 2) + f"password = '{password}'" + " a" * ((9 * module.CHARS - at) // 2)
                self.assertEqual(module.Secrets(module.neighbour(module.LEAKS, "main"), [text]).values, [password])

    def test_an_error_without_a_secret_stays_as_pytest_prints_it(self):
        self.made("errors/plain.py")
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


if __name__ == "__main__":
    unittest.main()
