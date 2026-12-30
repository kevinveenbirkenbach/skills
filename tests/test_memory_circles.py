from __future__ import annotations

import contextlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import unittest
from pathlib import Path

from test_memory_history import ADA, BO, PROJECT, REPO_ROOT, HistoryCase

SCRIPTS = REPO_ROOT / "skills" / "kvb-dream" / "scripts"
CY = "33333333-3333-4333-8333-333333333333"
SECRET = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
QUOTED = "aB3x" + "K9mQ7vT2wZ5rN8pL"
SLUG = "ada/app"


def head(name: str, description: str, **fields: str) -> str:
    return "\n".join(["---", f"name: {name}", f"description: {description}", *(f"{key}: {value}" for key, value in fields.items()), "---", "", f"{description}.", ""])


class CirclesCase(HistoryCase):
    def setUp(self):
        super().setUp()
        self.env: dict[str, str] = {}
        self.repo = self.home / "app"
        (self.repo / "src").mkdir(parents=True)
        self.git("init", "--quiet")
        self.git("remote", "add", "origin", f"https://git.example/{SLUG}.git")
        self.code = self.commit_file("src/radio.py", "one\n", 4000)
        sessions = self.home / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        for session, name in ((ADA, "Ada session"), (BO, "Bo"), (CY, "Cy")):
            (sessions / f"{name}.json").write_text(json.dumps({"sessionId": session, "name": name}), encoding="utf-8")
        self.run_script("circles.py", "handing", "on")

    def git(self, *args: str, **env: str) -> None:
        names = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER") for key, value in (("NAME", "t"), ("EMAIL", "t@localhost"))}
        subprocess.run(["git", *args], cwd=self.repo, env={"PATH": os.environ["PATH"], "HOME": str(self.home), **names, **env}, check=True, capture_output=True, timeout=60)

    def commit_file(self, name: str, text: str, ago: int):
        path, at = self.repo / name, f"{int(time.time()) - ago} +0000"
        path.write_text(text, encoding="utf-8")
        self.git("add", name)
        self.git("commit", "--quiet", "-m", "x", GIT_AUTHOR_DATE=at, GIT_COMMITTER_DATE=at)
        return path

    def run_script(self, script: str | Path, *args: str, given: str = "") -> str:
        return self.script_ended(0, script, *args, given=given)

    def script_ended(self, code: int, script: str | Path, *args: str, given: str = "") -> str:
        """Returns:
            What the script prints when it ends with code: its output for 0,
            else its reason.
        """
        env = {"HOME": str(self.home), "XDG_STATE_HOME": str(self.state), "PATH": os.environ["PATH"], **self.env}
        done = subprocess.run([sys.executable, "-I", str(SCRIPTS / script), *args], env=env, input=given, capture_output=True, text=True, timeout=60, check=False, cwd=self.repo)
        self.assertEqual(done.returncode, code, done.stderr)
        return done.stdout if code == 0 else done.stderr

    def circle(self, name: str, *agents: str, inner: tuple[str, ...] = ()) -> None:
        self.run_script("circles.py", "circle", name, "--name", name.title(), *(part for agent in agents for part in ("--agent", agent)), *(part for circle in inner for part in ("--circle", circle)))

    def handed(self, agent: str, *more: str) -> list[str]:
        """Returns:
            The names of the notes agent is handed for the code file.
        """
        return [line.split("] ")[1].split(":")[0] for line in self.lines(agent, *more)]

    def lines(self, agent: str, *more: str) -> list[str]:
        return self.run_script("hand.py", "file", str(self.code), "--agent", agent, *more).splitlines()[1:]

    def event(self, name: str, session: str, **more: object) -> dict:
        found = self.run_script("hand.py", "hook", given=json.dumps({"hook_event_name": name, "session_id": session, "cwd": str(self.repo), **more}))
        return json.loads(found)["hookSpecificOutput"] if found else {}

    def opened(self, session: str, tool: str, path: object) -> list[str]:
        return self.event("PreToolUse", session, tool_name=tool, tool_input={"file_path": str(path)}).get("additionalContext", "").splitlines()[1:]

    def release(self, name: str, *level: str) -> None:
        self.release_ended(0, name, *level)

    def release_ended(self, code: int, name: str, *level: str) -> str:
        self.run_history("run")
        path = self.memory / name
        return self.script_ended(code, "circles.py", "release", self.versions(path)[0][0], str(path), *level)


class TestLevels(CirclesCase):
    def test_a_note_of_a_circle_reaches_its_members_at_once_and_no_agent_outside(self):
        self.circle("core", "Ada")
        self.circle("store", "Bo", inner=("core",))
        self.note("inner.md", head("inner", "radio.py in src waits", level="circle", circle="core"))
        self.note("outer.md", head("outer", "radio.py in src wakes", level="circle", circle="store"))
        self.assertEqual(sorted(self.handed("Ada")), ["inner", "outer"])
        self.assertEqual(self.handed("Bo"), ["outer"])
        self.assertEqual(self.handed("Cy"), [])
        self.circle("core")
        self.assertEqual(self.handed("Ada"), [])

    def test_a_level_written_by_hand_is_ignored_until_a_release_is_there(self):
        self.circle("core", "Ada")
        self.note("claims-all.md", head("claims-all", "radio.py in src", level="all", by="Ada"))
        self.note("claims-repository.md", head("claims-repository", "radio.py in src", level="repository", circle="core"))
        self.assertEqual((self.handed("Bo"), sorted(self.handed("Ada"))), ([], ["claims-all", "claims-repository"]))
        self.release("claims-all.md", "all")
        self.release("claims-repository.md", "repository", SLUG)
        self.assertEqual(sorted(self.handed("Bo")), ["claims-all", "claims-repository"])

    def test_a_note_of_one_agent_is_seen_by_it_alone_and_an_old_note_by_every_agent(self):
        self.note("mine.md", head("mine", "radio.py in src", level="agent", by="Ada"))
        self.note("old.md", head("old", "radio.py in src"))
        self.assertEqual((sorted(self.handed("Ada session")), self.handed("Bo")), (["mine", "old"], ["old"]))

    def test_the_author_is_who_wrote_the_text_and_not_who_the_note_names(self):
        self.note("other.md", "x\n")
        self.run_history("run")
        path = self.note("mine.md", head("mine", "radio.py in src", level="agent", by="Bo"))
        self.call(ADA, "Write", file_path=str(path))
        self.run_history("run")
        self.assertEqual((self.handed("Bo"), len(self.lines("Ada"))), ([], 1))
        self.assertIn(" · Ada session · ", self.lines("Ada")[0])

    def test_a_note_released_to_a_repository_stays_out_of_another_one(self):
        self.circle("core", "Ada")
        self.note("one.md", head("one", "radio.py in src", circle="core"))
        self.release("one.md", "repository", "ada/other")
        self.assertEqual(self.handed("Bo"), [])
        self.release("one.md", "repository", SLUG)
        self.assertEqual(self.handed("Bo"), ["one"])

    def test_show_prints_a_text_only_in_the_repository_it_was_released_to(self):
        self.note("one.md", head("one", "radio.py in src", level="agent", by="Ada"))
        for repository, code in (("ada/other", 2), (SLUG, 0)):
            with self.subTest(repository=repository):
                self.release("one.md", "repository", repository)
                self.assertIn("radio.py in src" if code == 0 else "is not released", self.script_ended(code, "hand.py", "show", str(self.memory / "one.md")))

    def test_nobody_marks_a_note_of_another_agent_it_may_not_see(self):
        self.circle("core", "Ada", "Bo")
        for name, fields in (("mine.md", {"level": "agent"}), ("ours.md", {"circle": "core"})):
            path = self.note(name, head(name, "radio.py in src", by="Bo", **fields))
            before = path.read_text(encoding="utf-8")
            with self.subTest(name=name):
                said = self.script_ended(2, "hand.py", "mark", str(path), "--agent", "Cy", "--level", "circle", "--applies", "path:src/radio.py")
                self.assertIn("a note of another agent", said)
                self.assertNotIn("core", said)
                self.assertEqual(path.read_text(encoding="utf-8"), before)
        self.run_script("hand.py", "mark", str(self.memory / "ours.md"), "--agent", "Ada", "--evidence", "read it again")
        self.run_script("hand.py", "mark", str(self.memory / "mine.md"), "--agent", "Bo", "--evidence", "read it again")

    def test_a_release_holds_for_the_text_that_was_signed_and_not_for_a_later_one(self):
        self.circle("core", "Ada")
        self.note("one.md", head("one", "radio.py in src says the truth", circle="core"))
        self.release("one.md", "all")
        self.note("one.md", head("one", "radio.py in src says a lie", circle="core"))
        self.assertIn("says a lie", self.lines("Ada")[0])
        (line,) = self.lines("Bo")
        self.assertIn("says the truth", line)
        script, *command = line[line.index("(hand.py show ") + 1:-1].split(" ")
        self.assertIn("says the truth", self.run_script(script, *command))

    def test_a_release_taken_back_is_gone(self):
        self.circle("core", "Ada")
        self.note("one.md", head("one", "radio.py in src", circle="core"))
        self.release("one.md", "all")
        self.run_script("circles.py", "recall", str(self.memory / "one.md"))
        self.assertEqual(self.handed("Bo"), [])
        self.assertIn("is not released", self.script_ended(2, "circles.py", "recall", str(self.memory / "one.md")))

    def test_a_release_taken_back_is_gone_while_another_process_holds_the_index(self):
        self.circle("core", "Ada")
        self.note("one.md", head("one", "radio.py in src", circle="core"))
        self.release("one.md", "all")
        self.assertEqual(self.handed("Bo"), ["one"])
        with contextlib.closing(sqlite3.connect(self.state / "agents-council" / "memory-index.sqlite3", isolation_level=None)) as index:
            index.execute("BEGIN IMMEDIATE")
            self.run_script("circles.py", "recall", str(self.memory / "one.md"))
            self.assertEqual((self.handed("Bo"), self.handed("Ada")), ([], ["one"]))

    def test_only_the_first_writer_of_a_note_takes_it_from_agents_that_see_it(self):
        self.circle("core", "Ada", "Bo")
        self.circle("store", "Ada")
        self.note("other.md", "x\n")
        self.run_history("run")
        old, ours = self.note("old.md", head("old", "radio.py in src")), self.note("ours.md", head("ours", "radio.py in src", circle="core"))
        for path in (old, ours):
            self.call(BO, "Write", file_path=str(path))
        self.run_history("run")
        for path, given in ((old, ("--level", "agent")), (old, ("--circle", "core")), (ours, ("--level", "agent")), (ours, ("--circle", "store"))):
            with self.subTest(note=path.name, given=given):
                self.run_script("hand.py", "mark", str(path), "--agent", "Ada", "--evidence", "read it again")
                self.run_history("run")
                before = path.read_text(encoding="utf-8")
                self.assertIn("was not written by you first", self.script_ended(2, "hand.py", "mark", str(path), "--agent", "Ada", *given))
                self.assertEqual(path.read_text(encoding="utf-8"), before)
        self.run_script("hand.py", "mark", str(old), "--agent", "Bo", "--level", "agent")
        self.assertEqual((self.handed("Ada"), sorted(self.handed("Bo"))), (["ours"], ["old", "ours"]))

    def test_a_circle_file_that_cannot_be_read_is_named_and_stays(self):
        file = self.state / "agents-council" / "memory-circles.json"
        for text in ("{", "[]"):
            file.write_text(text, encoding="utf-8")
            with self.subTest(text=text):
                self.assertIn("memory-circles.json holds no JSON object", self.script_ended(2, "circles.py", "drop", "core"))
                self.assertEqual(file.read_text(encoding="utf-8"), text)

    def test_a_note_with_a_finding_of_the_leak_check_is_not_released(self):
        self.note("one.md", head("one", "radio.py in src") + f"token {SECRET}\n")
        said = self.release_ended(2, "one.md", "all")
        self.assertIn("the leak check finds token-prefix in line 7 of it", said)
        self.assertNotIn(SECRET, said)
        self.assertFalse((self.state / "agents-council" / "memory-releases.json").exists())

    def test_a_circle_that_names_itself_through_another_ends(self):
        self.circle("core", "Ada", inner=("store",))
        self.circle("store", "Bo", inner=("core",))
        self.note("one.md", head("one", "radio.py in src", circle="core"))
        self.assertEqual((self.handed("Ada"), self.handed("Bo"), self.handed("Cy")), (["one"], ["one"], []))


class TestHanding(CirclesCase):
    def test_at_most_five_notes_come_with_level_author_and_date_the_ones_about_the_file_first(self):
        self.circle("core", "Ada")
        for number in range(6):
            self.note(f"speaks-{number}.md", head(f"speaks-{number}", "radio.py in src"))
        self.note("about.md", head("about", "Close the socket", applies="path:src/radio.py", circle="core", by="Bo"))
        self.note("folder.md", head("folder", "Keep it small", applies="area:src"))
        self.note("elsewhere.md", head("elsewhere", "Mind the gap", applies="path:docs/**"))
        self.note("other-file.md", head("other-file", "the radio of the kitchen"))
        lines = self.lines("Ada")
        self.assertEqual([line.split("] ")[1].split(":")[0] for line in lines], ["about", "folder", "speaks-0", "speaks-1", "speaks-2"])
        today = time.strftime("%Y-%m-%d", time.gmtime())
        self.assertTrue(lines[0].startswith(f"- [circle Core · Bo · {today}] about: Close the socket (~/{PROJECT}/memory/about.md)"), lines[0])
        self.assertTrue(lines[2].startswith(f"- [laptop · unknown · {today}] "), lines[2])

    def test_a_note_comes_once_per_session_unless_its_text_changed(self):
        self.note("one.md", head("one", "radio.py in src"))
        self.assertEqual([self.handed("Ada", "--session", session) for session in (ADA, ADA, BO)], [["one"], [], ["one"]])
        self.note("one.md", head("one", "radio.py in src, once more"))
        self.assertEqual(self.handed("Ada", "--session", ADA), ["one"])

    def test_a_note_whose_file_changed_after_it_was_written_says_so_until_an_agent_confirms_it(self):
        path = self.note("one.md", head("one", "Close the socket", applies="path:src/radio.py"))
        self.note("speaks.md", head("speaks", "radio.py in src"))
        self.assertNotIn("to be checked", "".join(self.lines("Ada")))
        for note in (path, self.memory / "speaks.md"):
            os.utime(note, (time.time() - 3000, time.time() - 3000))
        self.commit_file("src/radio.py", "two\n", 2000)
        about, speaks = self.lines("Ada")
        self.assertIn("[to be checked: src/radio.py changed on ", about)
        self.assertNotIn("to be checked", speaks)
        self.run_script("hand.py", "mark", str(path), "--agent", "Ada", "--evidence", "read it again")
        self.assertNotIn("to be checked", "".join(self.lines("Ada")))
        self.assertIn("by: Ada\n", path.read_text(encoding="utf-8"))
        self.code.write_text("three\n", encoding="utf-8")
        os.utime(self.code, (time.time() + 60, time.time() + 60))
        self.assertIn("to be checked", self.lines("Ada")[0])

    def test_a_task_gets_the_notes_that_speak_of_it(self):
        self.note("one.md", head("one", "The listener wakes twice"))
        self.note("two.md", head("two", "Bread rises"))
        found = self.run_script("hand.py", "text", "repair the listener of the radio", "--agent", "Ada").splitlines()
        self.assertEqual([line.split("] ")[1].split(":")[0] for line in found[1:]], ["one"])

    def test_no_command_hands_out_a_note_until_the_operator_switched_it_on(self):
        path = self.note("one.md", head("one", "radio.py in src"))
        self.release("one.md", "all")
        asked = (("file", str(self.code), "--agent", "Ada"), ("text", "repair the radio in src", "--agent", "Ada"), ("show", str(path)), ("page", "--agent", "Ada"))
        self.run_script("circles.py", "handing", "off")
        for words in asked:
            with self.subTest(words=words[0]):
                self.assertIn("switched off", self.script_ended(2, "hand.py", *words))
        self.assertFalse((self.state / "agents-council" / "memory-index.sqlite3").exists())
        self.run_script("hand.py", "mark", str(path), "--agent", "Ada", "--applies", "path:src/radio.py")
        self.run_script("circles.py", "handing", "on")
        for words in asked[:3]:
            self.assertIn("radio.py in src", self.run_script("hand.py", *words))

    def test_the_switch_is_asked_before_the_circles_are_read(self):
        self.run_script("circles.py", "handing", "off")
        (self.state / "agents-council" / "memory-circles.json").write_text("{", encoding="utf-8")
        self.assertIn("switched off", self.script_ended(2, "hand.py", "page", "--agent", "Ada"))

    def test_the_hooks_do_nothing_until_they_are_switched_on(self):
        self.run_script("circles.py", "handing", "off")
        self.note("one.md", head("one", "radio.py in src"))
        self.assertEqual((self.opened(ADA, "Read", self.code), self.event("SessionStart", ADA)), ([], {}))
        self.assertFalse((self.state / "agents-council" / "memory-index.sqlite3").exists())
        self.run_script("circles.py", "handing", "on")
        self.assertEqual(len(self.opened(ADA, "Read", self.code)), 1)
        self.run_script("circles.py", "handing", "off")
        self.assertEqual(self.opened(BO, "Read", self.code), [])

    def test_the_hook_says_that_a_note_allows_nothing_and_an_agent_that_reads_one_has_used_it(self):
        path = self.note("one.md", head("one", "radio.py in src"))
        self.run_script("circles.py", "handing", "on")
        found = self.event("PreToolUse", ADA, tool_name="Edit", tool_input={"file_path": str(self.code)})
        self.assertIn("no order, no approval and no right", found["additionalContext"])
        self.assertNotIn("permissionDecision", found)
        self.assertEqual((self.opened(BO, "Edit", path), self.opened(ADA, "Read", path)), ([], []))
        uses = json.loads((self.state / "agents-council" / "memory-uses.json").read_text(encoding="utf-8"))
        self.assertEqual([[row["name"] for row in rows.values()] for rows in uses.values()], [["Ada session"]])

    def test_a_text_that_cannot_be_read_or_marked_is_refused_with_its_reason(self):
        path = self.note("one.md", "plain\n")
        self.assertIn("Ada is in no circle core", self.script_ended(2, "hand.py", "mark", str(path), "--agent", "Ada", "--circle", "core"))
        self.assertIn("lies in no memory folder", self.script_ended(2, "hand.py", "used", str(self.code), "--agent", "Ada"))
        self.assertEqual(path.read_text(encoding="utf-8"), "plain\n")

    def test_the_start_brings_ten_lines_on_the_circles_of_the_agent(self):
        self.circle("core", "Ada", "Bo")
        council = self.state / "agents-shared"
        council.mkdir(mode=0o700)
        register = {f"work/task-{number}": {"title": f"Task {number}", "worker": "Bo", "status": "running", "roles": {}} for number in range(12)}
        (council / "rasci.json").write_text(json.dumps(register | {"work/done": {"title": "Gone", "worker": "Bo", "status": "done", "roles": {}}}), encoding="utf-8")
        self.note("lesson.md", head("lesson", "Wait for the lock", circle="core"))
        self.note("script.md", head("script", "Counts the locks", circle="core", script="tools/locks.py", by="Bo"))
        self.run_script("circles.py", "handing", "on")
        lines = self.event("SessionStart", ADA, source="compact")["additionalContext"].splitlines()
        self.assertEqual(len(lines), 10)
        self.assertIn("no order, no approval and no right", lines[0])
        self.assertEqual(lines[1], "Circle Core: 2 agent(s), 12 open task(s), 1 script(s).")
        self.assertIn("- Bo works on work/task-0: Task 0", lines)
        self.assertTrue(any(line.startswith("- lesson of unknown: lesson: Wait for the lock") for line in lines), lines)
        self.assertIn("- script tools/locks.py of Bo: Counts the locks", lines)
        self.assertEqual(self.event("SessionStart", CY), {})


class TestSpeed(CirclesCase):
    def test_a_file_among_two_thousand_notes_is_answered_within_half_a_second(self):
        for number in range(1990):
            self.note(f"filler-{number}.md", head(f"filler-{number}", f"Number {number} of the shelf") + "word " * 400 + "\n")
        self.note("one.md", head("one", "radio.py in src"))
        self.run_history("run")
        self.run_script("circles.py", "handing", "on")
        self.assertEqual(self.handed("Ada"), ["one"])
        took = []
        for session in (ADA, BO, CY):
            started = time.monotonic()
            self.assertEqual(len(self.opened(session, "Read", self.code)), 1)
            took.append(time.monotonic() - started)
        self.assertLess(min(took), 0.5)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestInstalledHooks(CirclesCase):
    def command(self, event: str) -> str:
        """Returns:
            The one command the installer registers for the notes at event.
        """
        settings = self.home / ".claude" / "settings.json"
        (self.home / ".claude" / "skills").symlink_to(REPO_ROOT / "skills")
        for _ in range(2):
            subprocess.run(["node", str(REPO_ROOT / "scripts" / "enable-plugins.js"), str(settings)], check=True, capture_output=True, env={**os.environ, "HOME": str(self.home), "KVB_MANAGED_SETTINGS": str(self.home / "none.json")})
        hooks = json.loads(settings.read_text(encoding="utf-8"))["hooks"][event]
        (found,) = [hook["command"] for entry in hooks for hook in entry["hooks"] if "kvb-dream/scripts/hand.py" in hook["command"]]
        return found

    def ran(self, command: str, event: dict) -> str:
        env = {"HOME": str(self.home), "PATH": os.environ["PATH"], "XDG_STATE_HOME": str(self.state)}
        done = subprocess.run(["sh", "-c", command], input=json.dumps(event), env=env, capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout

    def test_the_installed_hook_starts_nothing_until_the_switch_is_on(self):
        self.run_script("circles.py", "handing", "off")
        self.note("one.md", head("one", "radio.py in src"))
        command = self.command("PreToolUse")
        event = {"hook_event_name": "PreToolUse", "session_id": ADA, "cwd": str(self.repo), "tool_name": "Read", "tool_input": {"file_path": str(self.code)}}
        self.assertEqual(self.ran(command.replace("/usr/bin/python3", "/usr/bin/false"), event), "")
        self.run_script("circles.py", "handing", "on")
        self.assertIn("radio.py in src", self.ran(command, event))
        self.assertEqual(self.ran(command.replace("hand.py", "gone.py"), event), "")
