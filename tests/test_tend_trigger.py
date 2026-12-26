from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
TEND = REPO_ROOT / "skills" / "kvb-ci-tend" / "scripts" / "tend.py"
FP = "a1b2c3d4e5f6"


def load():
    spec = importlib.util.spec_from_file_location("tend", TEND)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestRegistry(unittest.TestCase):
    def test_add_list_and_remove_keep_the_registry_and_the_tasks_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "AGENTS_COUNCIL_ROOT": str(Path(tmp) / "council")}
            run = lambda *args: subprocess.run([sys.executable, str(TEND), *args], capture_output=True, text=True, env=env, check=False)
            self.assertEqual(run("add", "o/r", "--owner", "Skills").stdout, "tending o/r for Skills\n")
            self.assertEqual(run("list").stdout, "o/r\tSkills\tlistening\n")
            self.assertEqual(json.loads(run("list", "--json").stdout), [{"repo": "o/r", "owner": "Skills", "listening": True}])
            tasks = json.loads((Path(tmp) / "council" / "rasci.json").read_text(encoding="utf-8"))
            self.assertEqual((tasks["tend/o/r"]["title"], tasks["tend/o/r"]["status"]), ("Tend o/r", "running"))
            self.assertEqual(run("add", "not a repo", "--owner", "x").returncode, 2)
            self.assertEqual(run("remove", "o/r").stdout, "no longer tending o/r\n")
            self.assertEqual(run("list").stdout, "\n")
            self.assertEqual(run("remove", "o/r").returncode, 2)


class TestPoll(unittest.TestCase):
    def setUp(self):
        self.tend = load()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tend.write(self.root / "tend" / "registry.json", {"o/r": {"owner": "Skills", "deaf": False}})
        self.calls, self.marks, self.tracked = [], [], []
        self.taken, self.codes = True, {}
        self.answers = {**dict.fromkeys(self.tend.AREAS, (304, "", None)), "prs": (200, "e1", [{"number": 7}])}
        self.findings = [f"{FP}\tcomments-x\tthread bob\t1\tsecret text of the finding"]
        patches = [
            mock.patch.object(self.tend, "conditional", side_effect=lambda repo, path, etag: self.answers[next(area for area, (_, p) in self.tend.AREAS.items() if p == path)]),
            mock.patch.object(self.tend, "track", side_effect=self.fake_track),
            mock.patch.object(self.tend, "call", side_effect=lambda owner, text: self.calls.append((owner, text)) or self.taken),
            mock.patch.object(self.tend, "marked", side_effect=lambda repo, listening, owner: self.marks.append((repo, listening))),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def fake_track(self, argv):
        self.tracked.append(argv)
        return self.codes.get(argv[0], 0), "comments-x\n" if argv[0] == "add" else "\n".join(self.findings)

    def ack(self, fp):
        self.tend.write(self.root / "track" / "acks.json", {fp: {"verdict": "fixed", "ts": 1}})

    def test_all_304_sends_nothing_and_tracks_nothing(self):
        self.answers["prs"] = (304, "", None)
        self.tend.poll(self.root, 1000)
        self.assertEqual((self.calls, self.tracked), ([], []))

    def test_a_new_fingerprint_calls_the_owner_once_with_the_skill_and_no_finding_text(self):
        self.tend.poll(self.root, 1000)
        self.assertEqual(self.tracked, [["add", "comments", "o/r", "7"], ["poll", "comments-x"]])
        self.assertEqual(len(self.calls), 1)
        owner, text = self.calls[0]
        self.assertEqual(owner, "Skills")
        self.assertIn(FP, text)
        self.assertIn("kvb-ci-tend-prs", text)
        self.assertNotIn("secret text", text)
        self.tend.poll(self.root, 1100)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.tend.read(self.root / "tend" / "etags.json"), {"o/r prs": "e1"})

    def test_many_fingerprints_of_one_skill_travel_in_parts_the_radio_takes(self):
        names = [f"{number:012x}" for number in range(2 * self.tend.BUNDLE + 1)]
        self.findings = [f"{name}\tcomments-x\tthread bob\t1\ttext" for name in names]
        self.tend.poll(self.root, 1000)
        self.assertEqual([sum(name in text for name in names) for _, text in self.calls], [self.tend.BUNDLE, self.tend.BUNDLE, 1])
        self.assertLess(max(len(text) for _, text in self.calls), 4000)

    def test_an_alert_source_that_is_off_or_unreachable_is_named_and_every_other_one_is_still_tracked(self):
        sources = {"code scanning": "--codeql", "secret scanning": "--secrets", "Dependabot": "--dependabot"}
        for missing, answer, words in (("code scanning", (404, "", "no analysis found"), "HTTP 404: no analysis found"), ("secret scanning", (404, "", "Secret scanning is disabled"), "HTTP 404: Secret scanning is disabled"), ("Dependabot", (0, "", "error connecting to api.github.com"), "error connecting to api.github.com")):
            with self.subTest(missing=missing), redirect_stderr(io.StringIO()) as errors:
                self.tracked.clear()
                self.answers = {**dict.fromkeys(self.tend.AREAS, (304, "", None)), **dict.fromkeys(sources, (200, "e2", [])), missing: answer}
                self.tend.poll(self.root, 1000)
                self.assertEqual([argv for argv in self.tracked if argv[0] == "add"], [["add", "alerts", "o/r", flag] for source, flag in sources.items() if source != missing])
                self.assertEqual(errors.getvalue(), f"tend: o/r {missing}: {words}\n")

    def test_an_acked_fingerprint_never_sends(self):
        self.ack(FP)
        self.tend.poll(self.root, 1000)
        self.assertEqual(self.calls, [])

    def test_no_ack_within_30_minutes_resends_once_marks_not_listening_and_the_ack_clears_it(self):
        self.tend.poll(self.root, 1000)
        self.findings = []
        self.tend.poll(self.root, 1000 + self.tend.RESEND - 1)
        self.assertEqual((len(self.calls), self.marks), (1, []))
        self.tend.poll(self.root, 1000 + self.tend.RESEND)
        self.assertEqual((len(self.calls), self.marks), (2, [("o/r", False)]))
        self.tend.poll(self.root, 1000 + 3 * self.tend.RESEND)
        self.assertEqual(len(self.calls), 2)
        self.ack(FP)
        self.tend.poll(self.root, 1000 + 4 * self.tend.RESEND)
        self.assertEqual(self.marks, [("o/r", False), ("o/r", True)])
        self.assertEqual(self.tend.read(self.root / "tend" / "sent.json"), {})

    def test_the_etag_of_an_area_is_kept_only_once_every_target_was_polled_without_an_error(self):
        etags = self.root / "tend" / "etags.json"
        outcomes = [("add", 1), ("add", 2), ("poll", 1), ("poll", 2), ("poll", 3), *(("poll", code) for code in (0, 10, 20, 30))]
        for area in self.tend.AREAS:
            self.answers = {**dict.fromkeys(self.tend.AREAS, (304, "", None)), area: (200, "new", [{"number": 7}])}
            for step, code in outcomes:
                with self.subTest(area=area, step=step, code=code):
                    self.codes = {step: code}
                    self.tend.write(etags, {f"o/r {area}": "old"})
                    self.tend.poll(self.root, 1000)
                    self.assertEqual(self.tend.read(etags), {f"o/r {area}": "old" if code in (1, 2, 3) else "new"})

    def test_a_call_the_radio_refuses_is_sent_by_every_pass_to_the_owner_of_the_day_and_its_30_minutes_start_once_it_is_taken(self):
        self.taken = False
        with redirect_stderr(io.StringIO()) as errors:
            self.tend.poll(self.root, 1000)
            self.findings = []
            self.tend.write(self.root / "tend" / "registry.json", {"o/r": {"owner": "Heir", "deaf": False}})
            self.tend.poll(self.root, 1300)
        self.assertEqual(errors.getvalue().count("failed, the next pass sends it again"), 2)
        self.taken = True
        for now in (1600, 1600 + self.tend.RESEND - 1):
            self.tend.poll(self.root, now)
            self.assertEqual([owner for owner, _ in self.calls], ["Skills", "Heir", "Heir"])
        self.assertEqual(self.marks, [])
        self.tend.poll(self.root, 1600 + self.tend.RESEND)
        self.assertEqual((len(self.calls), self.marks), (4, [("o/r", False)]))

    def test_a_pass_that_dies_in_a_call_leaves_the_finding_for_the_next_one(self):
        with mock.patch.object(self.tend, "call", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.tend.poll(self.root, 1000)
        self.findings = []
        self.tend.poll(self.root, 1300)
        self.assertEqual(len(self.calls), 1)


class TestMerge(unittest.TestCase):
    def setUp(self):
        self.tend = load()
        self.merge = self.tend.load("merge", self.tend.MERGE)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "tend" / "merge.json"
        self.ran = Path(tmp.name) / "ran"
        self.calls, self.taken = [], True
        for target, name, value in ((self.merge, "ROUTINE", Path(tmp.name) / "routine.py"), (self.tend, "call", lambda owner, text: self.calls.append((owner, text)) or self.taken)):
            patched = mock.patch.object(target, name, value)
            patched.start()
            self.addCleanup(patched.stop)

    def round(self, code: int, printed: str) -> tuple[int, str]:
        """Returns:
            The exit code of one timer run and what it said, while the
            routine ends with code after it printed a text.
        """
        self.merge.ROUTINE.write_text(f"import pathlib, sys\nwith pathlib.Path({str(self.ran)!r}).open('a') as ran:\n    ran.write(' '.join(sys.argv[1:]) + ';')\nprint({printed!r})\nsys.exit({code})\n", encoding="utf-8")
        with redirect_stderr(io.StringIO()) as errors, redirect_stdout(io.StringIO()):
            found = self.merge.turn(self.file, None, self.tend)
        return found, errors.getvalue()

    def test_only_a_card_calls_the_named_agent_with_the_text_of_the_round(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(self.merge.turn(self.file, "Main", self.tend), 0)
        self.assertEqual((self.round(0, "no change"), self.calls), ((0, ""), []))
        self.assertEqual((self.round(10, "Send the card."), self.calls), ((0, ""), [("Main", "Send the card.")]))
        self.assertEqual(self.ran.read_text(encoding="utf-8"), "round;round;")

    def test_a_round_or_a_call_that_fails_is_named_and_calls_nobody_with_an_error(self):
        self.tend.write(self.file, {"owner": "Main"})
        self.assertEqual((self.round(2, "half a text"), self.calls), ((1, "tend: the merge round failed, exit 2\n"), []))
        self.taken = False
        self.assertEqual(self.round(10, "Send the card."), (1, "tend: the call to Main failed, the next round sends it again\n"))

    def test_without_a_named_agent_no_round_runs(self):
        self.assertEqual((self.round(10, "Send the card.")[0], self.calls, self.ran.exists()), (0, [], False))

    def test_the_command_names_the_agent_and_refuses_what_is_no_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "AGENTS_COUNCIL_ROOT": str(Path(tmp) / "council")}
            run = lambda *args: subprocess.run([sys.executable, "-I", str(TEND), "merge", *args], capture_output=True, text=True, env=env, check=False)
            self.assertIn("no agent takes the merge cards", run().stdout)
            self.assertEqual(run("--owner", "a\nb").returncode, 2)
            self.assertEqual(run("--owner", "Main 2.0").stdout, "merge cards go to Main 2.0\n")
            self.assertEqual(json.loads((Path(tmp) / "council" / "tend" / "merge.json").read_text(encoding="utf-8")), {"owner": "Main 2.0"})


class TestConditional(unittest.TestCase):
    def test_the_etag_travels_as_if_none_match_and_the_answer_parses(self):
        tend = load()
        answer = "HTTP/2.0 200 OK\r\nEtag: W/\"abc\"\r\n\r\n[{\"number\": 3}]"
        with mock.patch.object(tend.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, answer, "")) as ran:
            self.assertEqual(tend.conditional("o/r", "pulls", "W/\"old\""), (200, "W/\"abc\"", [{"number": 3}]))
        self.assertEqual(ran.call_args[0][0], ["gh", "api", "-i", "-H", "If-None-Match: W/\"old\"", "repos/o/r/pulls"])
        with mock.patch.object(tend.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "HTTP/2.0 304 Not Modified\r\n\r\n", "")):
            self.assertEqual(tend.conditional("o/r", "pulls", "x"), (304, "", None))
        self.assertTrue(os.access(TEND, os.X_OK))

    def test_a_refusal_comes_with_the_words_of_github_else_with_those_of_gh(self):
        tend = load()
        for printed, error, answer in (
            ('HTTP/2.0 404 Not Found\r\n\r\n{"message": "no analysis found"}', "gh: no analysis found (HTTP 404)", (404, "", "no analysis found")),
            ("HTTP/2.0 502 Bad Gateway\r\n\r\n<html>", "gh: HTTP 502\nmore", (502, "", "gh: HTTP 502")),
            ("", "error connecting to api.github.com\ncheck your internet connection", (0, "", "error connecting to api.github.com")),
        ):
            with self.subTest(answer=answer), mock.patch.object(tend.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, printed, error)):
                self.assertEqual(tend.conditional("o/r", "code-scanning/alerts", ""), answer)


if __name__ == "__main__":
    unittest.main()
