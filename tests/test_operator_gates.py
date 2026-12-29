from __future__ import annotations

import json
import time
import unittest

import test_operator as base


class TestGates(unittest.TestCase):
    setUp = base.TestOperator.setUp
    _feedback_settings = base.TestOperator._feedback_settings
    _run = base.TestOperator._run
    _out = base.TestOperator._out
    _add = base.TestOperator._add
    _register = base.TestOperator._register
    _messages = base.TestOperator._messages
    _git = base.TestOperator._git
    _repo = base.TestOperator._repo
    def _ran(self) -> object:
        self.env["SHELL"] = "/bin/sh"
        return self._run("run")

    def _gated(self, slug: str, *gate: str) -> None:
        self.assertEqual(self._out("add", slug, "--dir", str(self.base), "--command", "true", "--reason", "r", "--check", "manual", *gate), [f"added operator/{slug}"])

    def _listed(self) -> dict[str, str]:
        return {row["task"]: row["waits"] for row in json.loads("\n".join(self._out("list", "--json")))}

    def _shift(self, task: str, **gate: int) -> None:
        tasks = self._register()
        tasks[task]["gate"].update(gate)
        (self.root / "rasci.json").write_text(json.dumps(tasks), encoding="utf-8")

    def test_a_clock_gate_waits_until_its_time_and_run_names_it(self):
        self._gated("later", "--in", "1h")
        entry = self._register()["operator/later"]
        self.assertAlmostEqual(entry["gate"]["not_before"], time.time() + 3600, delta=60)
        self.assertRegex(entry["waits"], r"^Waits until \d\d:\d\d UTC$")
        self.assertNotIn("released", entry)
        self.assertEqual(self._listed(), {"operator/later": entry["waits"]})
        ran = self._ran()
        self.assertEqual(ran.returncode, 1, ran.stderr)
        self.assertIn(f"waits operator/later: {entry['waits']}; the row stays open", ran.stdout)

    def test_a_gate_already_open_at_add_releases_the_row_without_a_post(self):
        self._gated("now", "--not-before", "2020-01-01T00:00Z")
        entry = self._register()["operator/now"]
        self.assertIn("released", entry)
        self.assertNotIn("waits", entry)
        self.assertEqual(self._listed(), {"operator/now": ""})
        self.assertEqual(self._messages(), [])

    def test_the_clock_passing_releases_the_row_once_with_one_post_to_operator_and_the_adder(self):
        self._gated("later", "--in", "1h")
        self._shift("operator/later", not_before=int(time.time()) - 1)
        self.assertEqual(self._out("release"), ["released operator/later"])
        self.assertEqual(self._out("release"), [])
        entry = self._register()["operator/later"]
        self.assertIn("released", entry)
        self.assertNotIn("waits", entry)
        posts = self._messages()
        self.assertEqual(len(posts), 1, posts)
        self.assertEqual(posts[0][0], "post")
        self.assertEqual(posts[0][2], ["Operator", "One"])
        self.assertIn("operator/later released", posts[0][3])

    def test_a_done_test_gate_waits_for_its_check(self):
        lock = self.base / "lock"
        lock.write_text("x", encoding="utf-8")
        self._gated("after-lock", "--after-check", f"absent:{lock}")
        self.assertEqual(self._listed(), {"operator/after-lock": f"Waits for absent:{lock}"})
        lock.unlink()
        self.assertEqual(self._listed(), {"operator/after-lock": ""})
        self.assertIn("released", self._register()["operator/after-lock"])

    def test_a_push_without_an_upstream_meets_its_pushed_check_through_the_remote_branch(self):
        repo, bare = self._repo("plain", upstream=False), self.base / "plain.git"
        self._git(self.base, "init", "-q", "--bare", str(bare))
        self._git(repo, "remote", "add", "origin", str(bare))
        self._gated("after-push", "--after-check", f"pushed:{repo}")
        self.assertEqual(self._listed(), {"operator/after-push": f"Waits for pushed:{repo}"})
        self._git(repo, "push", "-q", "origin", "main")
        self.assertEqual(self._listed(), {"operator/after-push": ""})

    def test_a_row_gate_waits_until_the_other_row_is_done(self):
        self._add("first", self.base, "true", "r", "manual")
        self._gated("second", "--after", "first")
        self.assertEqual(self._listed()["operator/second"], "Waits for operator/first")
        self._out("done", "first")
        self.assertEqual(self._listed(), {"operator/second": ""})

    def _ended(self, slug: str, verb: str, *words: str) -> None:
        self._out(verb, slug, *words, "--command", "true", "--dir", str(self.base))

    def test_a_row_behind_a_failed_one_waits_until_that_one_was_added_again_and_ran_green(self):
        self._add("first", self.base, "true", "r", "manual")
        self._gated("second", "--after", "first")
        self._ended("first", "failed", "--why", "exit 2")
        waits = "Waits for operator/first, which failed; add that row again, or this one without --after"
        self.assertEqual(self._listed()["operator/second"], waits)
        self.assertNotIn("released", self._register()["operator/second"])
        self._add("first", self.base, "true", "r", "manual")
        self.assertEqual(self._listed()["operator/second"], "Waits for operator/first")
        self._ended("first", "ran")
        self.assertEqual(self._listed(), {"operator/second": ""})

    def test_a_row_behind_a_cancelled_or_a_dismissed_one_says_so_and_waits(self):
        for slug, end, words in (("cancelled", lambda: self._ended("cancelled", "noted", "--reason", "not today"), "which the operator cancelled"),
                                 ("dropped", lambda: (self._ended("dropped", "failed", "--why", "exit 2"), self._out("dismiss", "dropped")), "which was dropped")):
            with self.subTest(slug):
                self._add(slug, self.base, "true", "r", "manual")
                self._gated(f"behind-{slug}", "--after", slug)
                end()
                self.assertEqual(self._listed()[f"operator/behind-{slug}"], f"Waits for operator/{slug}, {words}; add that row again, or this one without --after")
                self._gated(f"behind-{slug}")
                self.assertEqual(self._listed()[f"operator/behind-{slug}"], "")

    def test_a_row_past_its_window_is_missed_and_never_released(self):
        self._gated("window", "--in", "1h", "--not-after", "2099-01-01T00:00Z")
        self._shift("operator/window", not_before=int(time.time()) - 120, not_after=int(time.time()) - 60)
        self.assertEqual(self._out("release"), [])
        entry = self._register()["operator/window"]
        self.assertTrue(entry["missed"])
        self.assertTrue(entry["waits"].startswith("Window missed"))
        self.assertNotIn("released", entry)
        self.assertEqual(self._ran().returncode, 1)

    def test_a_release_pass_that_frees_nothing_leaves_the_register_file_as_it_was(self):
        register = self.root / "rasci.json"
        for add in (lambda: self._add("plain", self.base, "true", "r", "manual"), lambda: self._gated("now", "--not-before", "2020-01-01T00:00Z")):
            add()
            before = (register.stat().st_ino, register.stat().st_mtime_ns)
            self.assertEqual(self._out("release"), [])
            self.assertEqual((register.stat().st_ino, register.stat().st_mtime_ns), before)

    def test_malformed_gates_are_refused_at_add(self):
        for gate, words in (
            (("--in", "5x"), "--in '5x' needs a number and a unit"),
            (("--not-before", "2026-12-02T10:08"), "needs an ISO time with a zone"),
            (("--not-before", "2026-12-02T10:08Z", "--in", "1h"), "name the same gate"),
            (("--after-check", "manual"), "--after-check 'manual' needs one of"),
            (("--after", "nothing"), "--after 'nothing' names no other operator row"),
            (("--in", "1h", "--not-after", "2020-01-01T00:00Z"), "--not-after must lie after the release time"),
        ):
            with self.subTest(gate=gate):
                done = self._run("add", "bad", "--dir", str(self.base), "--command", "true", "--reason", "r", "--check", "manual", *gate)
                self.assertEqual(done.returncode, 2)
                self.assertIn(words, done.stderr)
        self.assertNotIn("operator/bad", self._register() if (self.root / "rasci.json").exists() else {})


if __name__ == "__main__":
    unittest.main()
