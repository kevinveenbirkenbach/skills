"""The Notes view of the hub: its versions, its signed changes and the cards of its copies."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
import unittest.mock
from typing import ClassVar
from urllib.parse import quote

from hub_case import HubCase
from hub_support import REPO_ROOT, RUNNER_ONCE, runner
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.notes import PATIENCE, copy_watch
from kvb_orchestrator.signed import notes, signing
from stubs import stub
from test_hub_tab_flyout import DOM_STUB

SCRIPTS = REPO_ROOT / "skills" / "kvb-dream" / "scripts"
NOTE = ".claude/projects/-home-ada-app/memory/trip.md"
SECRET = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
COPY = ["set", "--hours", "24", "--daily", "7", "--weekly", "4", "--monthly", "12"]
HOUR = 3600


class NotesCase(HubCase):
    def setUp(self):
        super().setUp()
        self.home = self.outside / "home"
        self.folder = self.kept
        (self.home / ".local" / "state").mkdir(parents=True)
        (self.home / ".local" / "state" / "agents-council").symlink_to(self.kept)
        self.council.mkdir(exist_ok=True)
        self.file = self.home / NOTE
        self.file.parent.mkdir(parents=True)

    def write(self, text: str) -> None:
        self.file.write_text(text, encoding="utf-8")
        subprocess.run([sys.executable, "-I", str(SCRIPTS / "history.py"), "run"], env={"HOME": str(self.home), "PATH": os.environ["PATH"]}, check=True, timeout=60)

    def read(self, path: str) -> dict:
        status, _, body = self.call("GET", path, None, self.guard(self.host))
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def versions(self) -> list[dict]:
        return self.read(f"/api/notes/versions?note={quote(NOTE)}")["versions"]

    def change(self, argv: list[str]) -> None:
        items = [{"kind": "notes", "argv": argv}]
        status, _, body = self.post_json("/api/notes", {"items": items, "proof": self.signed(items, self.pin())}, self.guard(self.host))
        self.assertEqual(status, 200, body)

    def run_notes_runner(self, *flags: str) -> dict:
        trust = ["--approvers", str(self.approvers), "--replay", str(self.replay / "runner.json"), "--state", str(self.state)]
        waiting = next(job["id"] for job in self.httpd.hub.jobs.listed() if job["status"] == "queued")
        command = [sys.executable, str(RUNNER_ONCE), str(self.masking), "--port", str(self.port), "--interval", "0.1", *trust, *flags, "--once"]
        done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "HOME": str(self.home)})
        self.assertEqual(done.returncode, 0, done.stderr)
        return next(job for job in self.httpd.hub.jobs.listed() if job["id"] == waiting)

    def flags(self) -> list[str]:
        return ["--notes", str(SCRIPTS), "--council", str(self.council), "--rasci", str(REPO_ROOT / "skills" / "kvb-org-rasci" / "scripts" / "rasci.py")]


class TestReading(NotesCase):
    def test_the_view_says_why_there_is_no_history_yet_and_that_nothing_is_copied(self):
        view = self.read("/api/notes")
        self.assertIn("has not looked at the notes yet", view["problem"])
        self.assertEqual((view["copies"]["targets"], view["copies"]["hours"], view["notes"]), ([], 24, []))

    def test_every_version_of_a_note_is_listed_with_its_agent_and_what_it_changed(self):
        self.write("one\ntwo\n")
        self.write("one\nthree\n")
        self.file.unlink()
        self.write_gone()
        rows = self.versions()
        self.assertEqual([(row["agent"], row["gone"]) for row in rows], [("unknown", True), ("unknown", False), ("as found", False)])
        self.assertEqual([row["at"] >= rows[-1]["at"] for row in rows], [True] * 3)
        changes = [self.read(f"/api/notes/changes?note={quote(NOTE)}&commit={row['commit']}")["lines"] for row in rows]
        self.assertEqual([[line for line in lines if not line.startswith("@@")] for lines in changes], [["-one", "-three"], [" one", "-two", "+three"], ["+one", "+two"]])
        self.assertEqual(self.read("/api/notes")["notes"], [{"note": NOTE, "gone": True}])

    def write_gone(self) -> None:
        subprocess.run([sys.executable, "-I", str(SCRIPTS / "history.py"), "run"], env={"HOME": str(self.home), "PATH": os.environ["PATH"]}, check=True, timeout=60)

    def test_a_secret_in_a_note_is_named_and_never_shown(self):
        self.write("fine\n")
        self.write(f"fine\ntoken {SECRET}\n")
        view = self.read("/api/notes")
        self.assertEqual(view["round"]["held"], [{"note": NOTE, "line": 2, "name": "token-prefix"}])
        lines = self.read(f"/api/notes/changes?note={quote(NOTE)}&commit={self.versions()[0]['commit']}")["lines"]
        self.assertIn("+a line with a finding of the leak check", lines)
        self.assertNotIn(SECRET, json.dumps([view, lines]))

    def test_no_line_of_a_private_key_is_shown_also_not_when_the_note_loses_it(self):
        body = "MIIexampleexampleexample"
        self.write(f"-----BEGIN {'PRIVATE'} KEY-----\n{body}\n-----END {'PRIVATE'} KEY-----\n")
        self.write("fine\n")
        for row in self.versions():
            with self.subTest(gone=row["gone"]):
                changes = self.read(f"/api/notes/changes?note={quote(NOTE)}&commit={row['commit']}")
                self.assertEqual((changes["lines"], changes["withheld"]), ([], "the note holds a private key"))

    def test_no_line_of_a_private_key_is_shown_once_its_first_and_last_line_are_gone(self):
        body = base64.b64encode(hashlib.sha512(b"no key").digest()).decode()[:64] + "\n"
        last = f"-----END {'PRIVATE'} KEY-----\n"
        for text in (f"-----BEGIN {'PRIVATE'} KEY-----\n{body}{last}", f"{body}{last}", f"{body}{last}more\n", f"{body}more\n", f"{body}more\nand more\n"):
            self.write(text)
        for row in self.versions():
            with self.subTest(commit=row["commit"]):
                changes = self.read(f"/api/notes/changes?note={quote(NOTE)}&commit={row['commit']}")
                self.assertEqual((changes["lines"], changes["withheld"]), ([], "the note holds a private key"))

    def test_an_unknown_note_or_version_is_not_found(self):
        self.write("one\n")
        for path in ("/api/notes/versions?note=.claude/settings.json", f"/api/notes/changes?note={quote(NOTE)}&commit={'0' * 40}"):
            with self.subTest(path=path):
                self.assertEqual(self.call("GET", path, None, self.guard(self.host))[0], 404)

    def test_a_kept_file_of_another_shape_and_a_history_git_cannot_read_are_the_problem_the_view_names(self):
        self.write("one\n")
        settings = self.folder / "memory-backup.json"
        settings.write_text("[1]", encoding="utf-8")
        self.assertIn("cannot be read, TypeError", self.read("/api/notes")["problem"])
        settings.unlink()
        shutil.rmtree(self.folder / "memory-history.git" / "objects")
        view = self.read("/api/notes")
        self.assertIn("cannot be read, ChildProcessError", view["problem"])
        self.assertEqual((view["copies"]["hours"], view["notes"]), (24, []))

    def test_the_versions_and_changes_of_a_note_name_the_damage_and_the_next_step(self):
        self.write("one\n")
        commit = self.versions()[0]["commit"]
        shutil.rmtree(self.folder / "memory-history.git" / "objects")
        for path in (f"/api/notes/versions?note={quote(NOTE)}", f"/api/notes/changes?note={quote(NOTE)}&commit={commit}"):
            with self.subTest(path=path):
                status, _, body = self.call("GET", path, None, self.guard(self.host))
                self.assertEqual(status, 503)
                self.assertRegex(body.decode(), r"(?s)cannot be read, ChildProcessError: git \S+: \S.*look at memory-history\.git")


class TestChanging(NotesCase):
    def test_a_signed_version_comes_back_through_the_runner_and_the_wrong_text_stays_in_the_history(self):
        self.write("right\n")
        self.write("wrong\n")
        self.change(["back", self.versions()[1]["commit"], NOTE])
        self.assertEqual(self.file.read_text(encoding="utf-8"), "wrong\n")
        job = self.run_notes_runner(*self.flags())
        self.assertEqual((job["status"], job["code"], job["output"]), ("done", 0, "1 note(s) brought back\n"))
        self.assertEqual(self.file.read_text(encoding="utf-8"), "right\n")
        self.assertEqual([row["agent"] for row in self.versions()], ["brought back", "unknown", "as found"])

    def test_signed_settings_reach_the_copies_and_a_refused_target_fails_the_job_with_its_reason(self):
        self.change([*COPY[:2], "6", *COPY[3:], "--paused"])
        self.assertEqual(self.run_notes_runner(*self.flags())["status"], "done")
        copies = self.read("/api/notes")["copies"]
        self.assertEqual((copies["hours"], copies["paused"], copies["targets"]), (6, True, []))
        self.change([*COPY, "--target", str(self.home / "unplugged" / "notes")])
        job = self.run_notes_runner(*self.flags())
        self.assertEqual((job["status"], job["code"]), ("failed", 2))
        self.assertRegex(job["output"], r"^backup: .+")
        self.assertEqual(self.read("/api/notes")["copies"]["hours"], 6)

    def test_a_note_comes_back_where_the_state_of_the_laptop_lies_in_another_folder(self):
        elsewhere = self.home / "states"
        elsewhere.mkdir()
        (self.home / ".local" / "state" / "agents-council").rename(elsewhere / "agents-council")
        with unittest.mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(elsewhere)}):
            for text in ("right\n", "wrong\n"):
                self.file.write_text(text, encoding="utf-8")
                subprocess.run([sys.executable, "-I", str(SCRIPTS / "history.py"), "run"], env={**os.environ, "HOME": str(self.home)}, check=True, timeout=60)
            self.change(["back", self.versions()[1]["commit"], NOTE])
            self.assertEqual(self.run_notes_runner(*self.flags())["output"], "1 note(s) brought back\n")
        self.assertEqual(self.file.read_text(encoding="utf-8"), "right\n")

    def test_a_signed_change_finds_the_programs_its_timer_finds(self):
        unit = (REPO_ROOT / "skills" / "kvb-dream" / "systemd" / "kvb-memory-copy.service").read_text(encoding="utf-8")
        folder = self.home / "scripts"
        for name in ("backup.py", "circles.py", "history.py"):
            stub("notes/prints-path.py", folder / name)
        self.write("right\n")
        self.change(["back", self.versions()[0]["commit"], NOTE])
        flags = ["--notes", str(folder), *self.flags()[2:]]
        self.assertIn(f"Environment=PATH={self.run_notes_runner(*flags)['output']}", unit)

    def test_a_runner_without_the_scripts_and_a_job_with_another_argv_change_nothing(self):
        self.write("right\n")
        self.write("wrong\n")
        commit = self.versions()[1]["commit"]
        self.change(["back", commit, NOTE])
        self.assertEqual(self.run_notes_runner()["output"], runner.UNNOTED)
        self.change(["back", commit, NOTE])
        queued = next(job["id"] for job in self.httpd.hub.jobs.listed() if job["status"] == "queued")
        self.httpd.hub.jobs.change(queued, {"argv": ["back", commit]})
        self.assertIn("does not list this item", self.run_notes_runner(*self.flags())["output"])
        self.assertEqual(self.file.read_text(encoding="utf-8"), "wrong\n")

    def test_only_a_note_a_commit_and_a_plain_folder_or_server_pass(self):
        commit = "a" * 40
        good = (["back", commit], ["back", commit, NOTE], COPY, [*COPY, "--paused"], [*COPY, "--target", "/media/disk/notes", "--target", "sftp:ada@backup.example:/srv/notes"])
        for argv in good:
            with self.subTest(argv=argv):
                self.assertEqual(notes.notes_argv(argv), argv)
        bad = (
            "back", ["back"], ["run"], ["back", "HEAD"], ["back", commit, ".bashrc"], ["back", commit, ".claude/projects/x/memory/../../../../.bashrc"], ["back", commit, NOTE, NOTE],
            COPY[:-2], [*COPY[:2], "0", *COPY[3:]], [*COPY, "--target"], [*COPY, "--target", "notes"], [*COPY, "--target", "/a/../b"], [*COPY, "--target", "/a", "--target", "/a"],
            [*COPY, "--target", "sftp:-oProxyCommand=x:/a"], [*COPY, "--target", "rest:http://x/a"], [*COPY, "--target", "/a\nb"], [*COPY, "--password-command", "x"],
        )
        for argv in bad:
            with self.subTest(argv=argv):
                self.assertRaises(signing.Refused, notes.notes_argv, argv)


class TestCards(NotesCase):
    def store(self, copied: float | None, problem: str = "", **more: object) -> None:
        since = int(time.time()) - 90 * HOUR
        (self.folder / "memory-backup.json").write_text(json.dumps({"targets": [{"target": "/disk", "since": since}], "hours": 24, "daily": 7, "weekly": 4, "monthly": 12, "paused": False, "key": True, **more}), encoding="utf-8")
        (self.folder / "memory-copy.json").write_text(json.dumps({"/disk": {"copied": copied, "checked": since, "away": "", "problem": problem}}), encoding="utf-8")

    def questions(self) -> list[str]:
        return self.questions_after(PATIENCE)

    def questions_after(self, looks: int) -> list[str]:
        """Args:
            looks: how often in a row the hub looks at the copies.
        """
        stood = {}
        for _ in range(looks):
            stood = self.httpd.hub.copy_cards(stood)
        return [record["question"] for record in self.httpd.hub.decisions.listed()]

    def test_a_laptop_that_was_off_gets_the_time_for_the_copy_it_missed(self):
        now = int(time.time())
        self.store(now - 60 * HOUR)
        self.assertEqual(self.questions_after(PATIENCE - 1), [])
        self.store(now)
        self.assertEqual(self.questions(), [])

    def test_a_copy_older_than_twice_its_interval_asks_once_and_again_after_the_next_good_copy(self):
        now = int(time.time())
        self.store(now - 47 * HOUR)
        self.assertEqual(self.questions(), [])
        self.store(now - 49 * HOUR)
        self.assertEqual(len(self.questions()), 1)
        self.assertEqual(len(self.questions()), 1)
        self.assertIn("No copy of the agents' notes reached /disk since", self.questions()[0])
        self.store(now - 50 * HOUR)
        self.assertEqual(len(self.questions()), 2)

    def test_a_target_that_never_got_a_copy_counts_from_the_day_it_was_set(self):
        self.store(None)
        self.assertEqual(len(self.questions()), 1)

    def test_a_failed_check_asks_and_a_pause_asks_nothing(self):
        now = int(time.time())
        self.store(now, "the check failed: pack 12 does not match", paused=True)
        self.assertEqual(self.questions(), [])
        self.store(now, "the check failed: pack 12 does not match")
        self.assertIn("damaged", self.questions()[0])
        self.assertEqual(self.read("/api/notes")["copies"]["targets"][0]["complaint"], self.questions()[0])

    def test_a_damaged_copy_asks_once_however_the_next_check_words_it(self):
        self.store(int(time.time()), "the check failed: pack 12 does not match")
        self.assertEqual(len(self.questions()), 1)
        file = self.folder / "memory-copy.json"
        file.write_text(file.read_text(encoding="utf-8").replace("pack 12", "pack 13"), encoding="utf-8")
        self.assertEqual(len(self.questions()), 1)
        self.assertIn("pack 13", self.read("/api/notes")["copies"]["targets"][0]["problem"])

    def test_a_card_the_hub_refuses_keeps_no_other_target_from_its_own(self):
        since, asked = int(time.time()) - 90 * HOUR, self.httpd.hub.decision_request

        def refusing(arguments: dict, principal: str) -> dict:
            if "/disk" in arguments["question"]:
                raise ToolError("no such question")
            return asked(arguments, principal)

        self.store(None, targets=[{"target": target, "since": since} for target in ("/disk", "/server")])
        with unittest.mock.patch.object(type(self.httpd.hub), "decision_request", side_effect=refusing), contextlib.redirect_stderr(io.StringIO()) as said:
            (question,) = self.questions()
        self.assertIn("/server", question)
        self.assertRegex(said.getvalue(), r"no card for .*/disk.*no such question")

    def test_the_watch_goes_on_after_a_failed_pass(self):
        stop = unittest.mock.Mock()
        stop.wait.side_effect = [False, False, False, True]
        hub = unittest.mock.Mock()
        hub.copy_cards.side_effect = [{"late": 1}, OSError("gone"), AttributeError("a list has no get"), {"late": 2}]
        copy_watch(hub, stop).join(10)
        self.assertEqual(hub.copy_cards.call_args_list, [unittest.mock.call({}), *[unittest.mock.call({"late": 1})] * 3])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPage(unittest.TestCase):
    NEW, OLD, GONE = "c" * 40, "a" * 40, "b" * 40
    OTHER = ".claude/projects/-home-ada-app/memory/packing.md"
    ROUND: ClassVar[dict] = {"at": 9, "held": [], "unread": []}

    def page(self, targets: list[dict], refused: str = "", **view: object) -> dict:
        """Args:
            targets: the targets of the copies in the answer of /api/notes.
            refused: why the hub gives no changes of the open note.
            view: what differs in its round.

        Returns:
            What tests/fixtures/notes/page.js saw and sent.
        """
        copies = {"hours": 24, "daily": 7, "weekly": 4, "monthly": 12, "paused": False, "targets": targets}
        named = quote(NOTE, safe="")
        changes = f"/api/notes/changes?note={named}&commit={self.NEW}"
        answers = {
            "/api/notes": {"problem": "", "round": {**self.ROUND, **view}, "copies": copies, "notes": [{"note": self.OTHER, "gone": True}, {"note": NOTE, "gone": False}]},
            f"/api/notes/versions?note={named}": {"note": NOTE, "more": 0, "versions": [{"commit": commit, "at": at, "agent": agent, "gone": gone} for commit, at, agent, gone in ((self.NEW, 3, "Ada", False), (self.GONE, 2, "Bo", True), (self.OLD, 1, "as found", False))]},
            changes: {"note": NOTE, "commit": self.NEW, "withheld": "", "lines": ["@@ -1 +1 @@", "-right", "+wrong", " same"]},
        }
        if refused:
            answers[changes] = refused
        probe = DOM_STUB + (REPO_ROOT / "tests" / "fixtures" / "notes" / "page.js").read_text(encoding="utf-8")
        done = subprocess.run(["node", "-e", probe, str(REPO_ROOT / "orchestrator" / "templates"), json.dumps({"answers": answers, "note": NOTE, "filter": "TRIP"})], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])
        return json.loads(done.stdout)

    def test_a_note_shows_its_versions_and_changes_and_comes_back_with_exactly_what_was_signed(self):
        seen = self.page([])
        self.assertEqual([text.split()[0] for text in seen["notes"]], ["packing.md", "trip.md"])
        self.assertEqual([text.split()[0] for text in seen["filtered"]], ["trip.md"])
        self.assertEqual([text[:5] for text in seen["versions"]], ["t3Ada", "t2Bod", "t1as "])
        self.assertEqual(seen["changes"], [["hunk", "@@ -1 +1 @@\n"], ["del", "-right\n"], ["add", "+wrong\n"], ["same", " same\n"]])
        self.assertEqual(seen["ways"], [self.OLD])
        argvs = [["back", self.OLD, NOTE], ["back", self.OLD], ["set", "--hours", "6", "--daily", "7", "--weekly", "4", "--monthly", "12", "--target", "/disk/notes", "--target", "sftp:ada@backup.example:/srv/notes"]]
        self.assertEqual([entry["items"] for entry in seen["signed"]], [[{"kind": "notes", "argv": argv}] for argv in argvs])
        self.assertTrue(all(entry["same"] for entry in seen["signed"]))
        self.assertEqual([body["items"][0]["argv"] for _, body in seen["sent"]], argvs)
        self.assertEqual([notes.notes_argv(argv) for argv in argvs], argvs)
        self.assertEqual(seen["signed"][0]["label"], "Bring back trip.md of t1")

    def test_the_page_shows_a_refusal_to_its_last_word(self):
        reason = f"the kept notes cannot be read, {'x' * 300}; put the named one right and open this page again"
        self.assertEqual((self.page([], reason)["problem"], self.page([])["problem"]), ([reason], []))

    def test_a_note_with_a_line_break_in_its_name_leaves_the_page_standing(self):
        with unittest.mock.patch.object(TestPage, "OTHER", ".claude/projects/-home-ada-app/memory/two\nlines.md"):
            self.assertEqual(len(self.page([])["notes"]), 2)

    def test_the_page_stands_and_says_so_until_the_first_look_at_the_notes_ended(self):
        self.assertTrue(self.page([])["looked"][0].startswith("Looked at t9."))
        with unittest.mock.patch.object(TestPage, "ROUND", {}):
            seen = self.page([])
        self.assertEqual((len(seen["notes"]), len(seen["versions"])), (2, 3))
        self.assertTrue(seen["looked"][0].startswith("The first look at the notes has not ended yet"))

    def test_the_copies_say_how_each_target_stands_and_which_notes_stay_out_of_them(self):
        row = {"target": "/disk", "since": 1, "copied": 5, "checked": 5, "away": "", "problem": "", "added": 1, "complaint": ""}
        cases = (({}, "copied"), ({"copied": None, "checked": None}, "no copy yet"), ({"away": "no such folder"}, "away"), ({"complaint": "No copy"}, "too old"), ({"problem": "pack 12", "complaint": "damaged"}, "damaged"))
        for change, word in cases:
            with self.subTest(word=word):
                self.assertTrue(self.page([{**row, **change}])["targets"][0].startswith(f"/disk{word}"))
        seen = self.page([], held=[{"note": NOTE, "line": 2, "name": "token-prefix"}])
        self.assertEqual(seen["noTarget"], ["No target is set: only the history on this laptop runs."])
        self.assertIn(f"{NOTE}, line 2: token-prefix", seen["held"][0])


if __name__ == "__main__":
    unittest.main()
