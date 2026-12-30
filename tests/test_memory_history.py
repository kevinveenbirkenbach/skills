from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
HISTORY = REPO_ROOT / "skills" / "kvb-dream" / "scripts" / "history.py"
PROJECT = Path(".claude/projects/-home-ada-app")
ADA, BO = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"


class HistoryCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.state = self.home / ".local" / "state"
        self.memory = self.home / PROJECT / "memory"
        self.memory.mkdir(parents=True)

    def history_ended(self, code: int, *args: str) -> bytes:
        """Returns:
            What history.py prints when it ends with code: its output for 0,
            else its reason.
        """
        env = {"HOME": str(self.home), "XDG_STATE_HOME": str(self.state), "PATH": os.environ["PATH"]}
        done = subprocess.run([sys.executable, "-I", str(HISTORY), *args], env=env, capture_output=True, timeout=60, check=False)
        self.assertEqual(done.returncode, code, done.stderr)
        return done.stdout if code == 0 else done.stderr

    def run_history(self, *args: str) -> str:
        return self.history_ended(0, *args).decode()

    def refused_history(self, *args: str) -> str:
        return self.history_ended(2, *args).decode()

    def note(self, name: str, text: str) -> Path:
        path = self.memory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def call(self, session: str, tool: str, **given: str) -> None:
        self.call_ago(0, session, tool, **given)

    def call_ago(self, ago: int, session: str, tool: str, **given: str) -> None:
        """Args:
            ago: how many seconds ago the tool was called.
            session: the session whose transcript gets the tool call.
            tool: the tool's name.
            given: the tool's input.
        """
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - ago))
        entry = {"type": "assistant", "sessionId": session, "timestamp": stamp, "message": {"content": [{"type": "text", "text": "ok"}, {"type": "tool_use", "name": tool, "input": given}]}}
        with (self.home / PROJECT / f"{session}.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry) + "\n")

    def versions(self, path: Path) -> list[tuple[str, str]]:
        """Returns:
            Per version of a note, newest first, its commit and its agent.
        """
        return [(line.split("  ")[0], line.split("  ")[2]) for line in self.run_history("log", str(path)).splitlines()]

    def status(self) -> dict:
        return json.loads((self.state / "agents-council" / "memory-history.json").read_text(encoding="utf-8"))


class TestMemoryHistory(HistoryCase):
    def test_a_changed_a_new_and_a_deleted_note_stand_in_one_commit_per_agent_that_wrote(self):
        kept, gone = self.note("kept.md", "one\n"), self.note("gone.md", "old\n")
        self.run_history("run")
        kept.write_text("two\n", encoding="utf-8")
        new = self.note("deep/new.md", "new\n")
        gone.unlink()
        self.call(ADA, "Edit", file_path=str(kept))
        self.call(BO, "Write", file_path=str(new))
        self.call(BO, "Bash", command=f"rm {gone}")
        self.run_history("run")
        self.assertEqual([agent for _, agent in self.versions(kept)], [ADA, "as found"])
        self.assertEqual([agent for _, agent in self.versions(new)], [BO])
        self.assertEqual([agent for _, agent in self.versions(gone)], [BO, "as found"])
        self.assertEqual(self.versions(new)[0][0], self.versions(gone)[0][0])
        self.assertEqual(self.run_history("show", self.versions(kept)[1][0], str(kept)), "one\n")
        self.assertEqual(self.run_history("show", self.versions(gone)[1][0], str(gone)), "old\n")
        self.assertEqual(self.status()["notes"], 2)

    def test_a_round_without_a_change_makes_no_commit(self):
        self.note("a.md", "one\n")
        self.run_history("run")
        before = self.status()["commit"]
        self.run_history("run")
        self.assertEqual(self.status()["commit"], before)

    def test_an_edit_counts_before_a_shell_that_only_read_the_note_and_a_call_from_before_the_last_round_not_at_all(self):
        path = self.note("a.md", "one\n")
        self.call_ago(600, BO, "Write", file_path=str(path))
        self.run_history("run")
        path.write_text("two\n", encoding="utf-8")
        self.call(ADA, "Edit", file_path=str(path))
        self.call(BO, "Bash", command=f"cat {path}")
        self.call(BO, "Read", file_path=str(path))
        self.run_history("run")
        self.assertEqual(self.versions(path)[0][1], ADA)
        path.write_text("three\n", encoding="utf-8")
        (self.home / PROJECT / f"{ADA}.jsonl").unlink()
        (self.home / PROJECT / f"{BO}.jsonl").unlink()
        self.call_ago(600, BO, "Write", file_path=str(path))
        self.run_history("run")
        self.assertEqual(self.versions(path)[0][1], "unknown")

    def test_the_name_of_a_running_agent_stands_for_its_session(self):
        path = self.note("a.md", "one\n")
        self.run_history("run")
        folder = self.home / ".claude" / "sessions"
        folder.mkdir(parents=True)
        (folder / f"{os.getpid()}.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": ADA, "name": "Skills <session>\n"}), encoding="utf-8")
        path.write_text("two\n", encoding="utf-8")
        self.call(ADA, "Edit", file_path=str(path))
        self.run_history("run")
        self.assertEqual(self.versions(path)[0][1], "Skills session")

    def test_a_note_with_a_secret_is_kept_and_named_without_its_text(self):
        secret = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
        path = self.note("a.md", f"fine\ntoken {secret}\n")
        self.run_history("run")
        self.assertEqual(self.status()["held"], [{"note": str(path.relative_to(self.home)), "line": 2, "name": "token-prefix"}])
        self.assertNotIn(secret, json.dumps(self.status()))
        self.assertIn(secret, self.run_history("show", self.versions(path)[0][0], str(path)))

    def test_nothing_of_the_user_decides_what_is_kept_and_nothing_lands_in_the_memory_folder(self):
        (self.home / ".gitconfig").write_text("[core]\n\texcludesFile = ~/ignore\n[commit]\n\tgpgSign = true\n", encoding="utf-8")
        (self.home / "ignore").write_text("*.md\n", encoding="utf-8")
        (self.home / ".gitignore").write_text("*\n", encoding="utf-8")
        path = self.note("a.md", "one\n")
        (self.home / PROJECT / "secret.jsonl").write_text("{}\n", encoding="utf-8")
        self.run_history("run")
        self.assertEqual((self.status()["notes"], len(self.versions(path))), (1, 1))
        self.assertEqual([entry.name for entry in self.memory.iterdir()], ["a.md"])
        self.assertFalse((self.home / ".git").exists())

    def test_a_link_a_second_name_and_a_nested_repository_bring_no_foreign_file_into_the_history(self):
        self.note("a.md", "one\n")
        secret = self.home / "private.txt"
        secret.write_text("private\n", encoding="utf-8")
        (self.memory / "link.md").symlink_to(secret)
        (self.memory / "name.md").hardlink_to(secret)
        (self.home / "folder").mkdir()
        (self.home / "folder" / "b.md").write_text("private\n", encoding="utf-8")
        (self.memory / "linked").symlink_to(self.home / "folder")
        subprocess.run(["git", "init", "--quiet", str(self.memory / "nested")], check=True)
        nested = self.note("nested/c.md", "kept\r\n")
        self.note(".gitattributes", "* text eol=lf\n")
        self.run_history("run")
        self.assertEqual(self.status()["notes"], 3)
        self.assertEqual([Path(row["note"]).name for row in self.status()["unread"]], ["link.md", "name.md"])
        self.assertEqual(self.history_ended(0, "show", self.versions(nested)[0][0], str(nested)), b"kept\r\n")

    def test_a_note_that_cannot_be_read_any_more_keeps_its_versions(self):
        path = self.note("a.md", "one\n")
        self.run_history("run")
        path.unlink()
        path.symlink_to(self.home / "elsewhere")
        self.run_history("run")
        self.assertEqual([agent for _, agent in self.versions(path)], ["as found"])

    def test_no_note_at_all_is_a_quiet_round_and_a_file_outside_the_notes_is_refused(self):
        self.run_history("run")
        self.assertEqual((self.status()["commit"], self.status()["notes"]), ("", 0))
        self.assertIn("lies in no memory folder", self.refused_history("log", str(self.home / ".bashrc")))
        self.assertIn("lies in no memory folder", self.refused_history("log", str(self.memory / ".." / "x.jsonl")))


class TestHostileFolder(HistoryCase):
    def test_a_file_an_agent_plants_beside_its_notes_neither_stops_the_history_nor_names_another_author(self):
        path = self.note("a.md", "one\n")
        self.run_history("run")
        (self.memory / "gone.jsonl").symlink_to(self.home / "nowhere")
        os.mkfifo(self.memory / "pipe.jsonl")
        (self.home / PROJECT / "folder.jsonl").mkdir()
        (self.home / PROJECT / f"{BO}.jsonl").write_text("[" * 200_000 + "\n", encoding="utf-8")
        self.call(ADA, "Edit", file_path=str(path))
        forged = (self.home / PROJECT / f"{ADA}.jsonl").read_text(encoding="utf-8").replace(ADA, BO).replace("000Z", "999Z")
        self.note("subagents/deep/agent.jsonl", forged)
        self.note("agent.jsonl", forged)
        path.write_text("two\n", encoding="utf-8")
        self.run_history("run")
        self.assertEqual([agent for _, agent in self.versions(path)], [ADA, "as found"])

    def test_a_linked_memory_folder_brings_nothing_in_and_a_note_too_large_to_keep_is_named(self):
        self.note("a.md", "one\n")
        foreign = self.home / "foreign"
        foreign.mkdir()
        (foreign / "private.md").write_text("private\n", encoding="utf-8")
        linked = self.home / ".claude" / "projects" / "-linked" / "memory"
        linked.parent.mkdir()
        linked.symlink_to(foreign)
        with (self.memory / "huge.md").open("wb") as file:
            file.truncate(6 << 30)
        self.run_history("run")
        self.assertEqual(self.status()["notes"], 1)
        self.assertEqual({Path(row["note"]).name: row["reason"] for row in self.status()["unread"]}, {"huge.md": "File too large", "memory": "a link to another folder"})

    def test_a_name_git_does_not_take_is_said_and_makes_no_commit_in_a_later_round(self):
        self.note("a.md", "one\n")
        self.run_history("run")
        before = self.status()["commit"]
        self.note(".git", "gitdir: /elsewhere\n")
        self.note("git~1/b.md", "two\n")
        self.run_history("run")
        self.assertEqual(self.status()["commit"], before)
        self.assertEqual({(row["note"].removeprefix(f"{PROJECT}/memory/"), row["reason"]) for row in self.status()["unread"]}, {(".git", "git keeps no file of this name"), ("git~1/b.md", "git keeps no file of this name")})

    def test_control_characters_in_the_name_of_a_note_and_an_agent_of_dots_keep_their_versions(self):
        path = self.note(f"x\x1e{'a' * 40}\x1f1\x1fAda\x1f\nM", "one\n")
        self.run_history("run")
        path.write_text("two\n", encoding="utf-8")
        self.call("...", "Edit", file_path=str(path))
        self.run_history("run")
        self.assertEqual([agent for _, agent in self.versions(path)], ["unknown", "as found"])


class TestBringingBack(HistoryCase):
    def test_every_note_that_can_be_written_comes_back_and_each_that_cannot_is_named(self):
        picture = self.memory / "picture.png"
        picture.write_bytes(b"\x89PNG\r\n\x00\xff")
        blocked, last = self.note("blocked/a.md", "one\n"), self.note("z.md", "one\n")
        self.run_history("run")
        first = self.versions(last)[0][0]
        picture.write_bytes(b"spoiled")
        last.write_text("two\n", encoding="utf-8")
        blocked.unlink()
        blocked.parent.rmdir()
        blocked.parent.symlink_to(self.home)
        said = self.refused_history("back", first)
        self.assertEqual((picture.read_bytes(), last.read_text(encoding="utf-8")), (b"\x89PNG\r\n\x00\xff", "one\n"))
        self.assertIn("blocked/a.md' stays as it is: ", said)
        self.assertEqual(len(said.splitlines()), 1)

    def test_a_note_replaced_by_a_link_comes_back_as_its_newest_kept_version(self):
        path = self.note("a.md", "one\n")
        self.run_history("run")
        path.unlink()
        path.symlink_to(self.home / "elsewhere")
        self.assertEqual(self.run_history("back", self.versions(path)[0][0], str(path)), "1 note(s) brought back\n")
        self.assertEqual((path.is_symlink(), path.read_text(encoding="utf-8")), (False, "one\n"))

    def test_one_note_comes_back_as_its_newest_version_and_what_was_there_stays(self):
        path, other = self.note("a.md", "one\n"), self.note("b.md", "b\n")
        self.run_history("run")
        first = self.versions(path)[0][0]
        path.write_text("wrong\n", encoding="utf-8")
        other.write_text("newer\n", encoding="utf-8")
        self.assertEqual(self.run_history("back", first, str(path)), "1 note(s) brought back\n")
        self.assertEqual((path.read_text(encoding="utf-8"), other.read_text(encoding="utf-8")), ("one\n", "newer\n"))
        versions = self.versions(path)
        self.assertEqual([agent for _, agent in versions], ["brought back", "unknown", "as found"])
        self.assertEqual(self.run_history("show", versions[1][0], str(path)), "wrong\n")

    def test_the_whole_memory_of_a_point_in_time_comes_back(self):
        path, gone = self.note("a.md", "one\n"), self.note("deep/gone.md", "old\n")
        self.run_history("run")
        first = self.versions(path)[0][0]
        path.write_text("two\n", encoding="utf-8")
        gone.unlink()
        gone.parent.rmdir()
        new = self.note("new.md", "new\n")
        self.assertEqual(self.run_history("back", first), "3 note(s) brought back\n")
        self.assertEqual((path.read_text(encoding="utf-8"), gone.read_text(encoding="utf-8"), new.exists()), ("one\n", "old\n", False))
        self.assertEqual(self.run_history("show", self.versions(new)[1][0], str(new)), "new\n")

    def test_nothing_is_written_through_a_link_an_agent_put_in_the_way(self):
        path = self.note("deep/a.md", "one\n")
        self.run_history("run")
        first = self.versions(path)[0][0]
        path.unlink()
        path.parent.rmdir()
        target = self.home / "elsewhere"
        target.mkdir()
        path.parent.symlink_to(target)
        self.refused_history("back", first, str(path))
        self.assertEqual(list(target.iterdir()), [])

    def test_a_commit_or_a_note_the_history_does_not_hold_is_refused(self):
        path = self.note("a.md", "one\n")
        self.run_history("run")
        commit = self.versions(path)[0][0]
        for wrong in ("0" * 40, commit[:12], "HEAD", "--all"):
            with self.subTest(commit=wrong):
                self.assertIn("is no commit of the history", self.refused_history("back", "--", wrong, str(path)))
        self.assertIn("does not exist at", self.refused_history("back", commit, str(self.memory / "b.md")))


if __name__ == "__main__":
    unittest.main()
