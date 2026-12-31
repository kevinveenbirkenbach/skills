"""Kill a real session process with jobs of its own in the queue (requirement 475)."""

from __future__ import annotations

import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
import unittest
from collections.abc import Callable
from pathlib import Path

from stubs import STUBS

from kvb_org_queue.support import QUEUE, REPO_ROOT, Commands, stored

SESSION = REPO_ROOT / "tests" / "_queue_session.py"
JOB = REPO_ROOT / "tests" / "_queue_outliving_job.py"
GROWING = REPO_ROOT / "tests" / "_queue_growing_child.py"
HARNESS = REPO_ROOT / "tests" / "_queue_harness.py"
REVIEW = REPO_ROOT / "skills" / "kvb-code-review" / "scripts"
FILTER = REPO_ROOT / "tests" / "_queue_filter.py"
OUTLIVE = STUBS / "skills" / "queue" / "outlive"
RADIO = REPO_ROOT / "skills" / "kvb-org-radio" / "scripts" / "radio.py"
POLL = "1"
AWAY = 40


class Sessions(Commands):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.swept)

    def left(self) -> dict[int, str]:
        """Returns:
            Every process this test started that still runs, by pid, with
            its command line: each names the folder of the test.
        """
        found = {}
        for path in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                line = path.read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
            except OSError:
                continue
            if str(self.base) in line and int(path.parent.name) != os.getpid():
                found[int(path.parent.name)] = line
        return found

    def swept(self) -> None:
        for pid in self.left():
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                continue

    def until(self, condition: Callable[[], bool]) -> None:
        deadline = time.monotonic() + AWAY
        while not condition():
            self.assertLess(time.monotonic(), deadline, self.left())
            time.sleep(0.05)

    def limited(self, gigabytes: str, *command: str) -> list[str]:
        hold = self.held(*command)
        at = hold.index("--")
        return [*hold[:at], "--max-gb", gigabytes, *hold[at:]]

    def held(self, *command: str) -> list[str]:
        return self.looking(POLL, *command)

    def looking(self, seconds: str, *command: str) -> list[str]:
        """Args:
            seconds: how long the hold waits between two looks at the queue.
        """
        return [sys.executable, str(HARNESS), str(QUEUE), seconds, "-", "-", "hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", *command]

    def job(self, name: str, code: int, **tries: str) -> list[str]:
        return [sys.executable, str(JOB), str(self.base), name, str(code), json.dumps(tries)]

    def session(self, *holds: list[str]) -> subprocess.Popen:
        return self.session_in((), *holds)

    def session_in(self, room: tuple[str, ...], *holds: list[str]) -> subprocess.Popen:
        """Args:
            room: the command that starts the session in limits of its own, empty for none.
        """
        started = subprocess.Popen([*room, sys.executable, str(SESSION), "s1", str(self.base), json.dumps(holds)],
                                   cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, start_new_session=True)
        self.addCleanup(started.wait)
        self.addCleanup(started.kill)
        self.until((self.base / "session").exists)
        return started

    def ended_session(self, session: subprocess.Popen) -> None:
        session.kill()
        session.wait(timeout=30)

    def runs(self) -> list[str]:
        path = self.base / "runs"
        return path.read_text(encoding="utf-8").split() if path.exists() else []

    def facts(self, name: str, when: str) -> dict:
        return json.loads((self.base / f"{name}.{when}").read_text(encoding="utf-8"))

    def go(self, *names: str) -> None:
        for name in names:
            (self.base / f"{name}.go").touch()

    def told(self) -> str:
        return self.heard_at_the_start("s1")

    def heard_at_the_start(self, session: str) -> str:
        """Returns:
            What a session hears at its start, through the hook every agent
            program runs then.
        """
        hook = subprocess.run([sys.executable, str(REPO_ROOT / "skills" / "kvb-org-organize" / "scripts" / "hooks.py"), "session-start"],
                              input=json.dumps({"hook_event_name": "SessionStart", "session_id": session, "source": "resume"}),
                              cwd=self.base, env=self.env, capture_output=True, text=True, timeout=60, check=True)
        answer = json.loads(hook.stdout) if hook.stdout.strip() else {}
        lines = answer.get("hookSpecificOutput", {}).get("additionalContext", "").splitlines()
        return "\n".join(line for line in lines if re.search(r"ended with|queue jobs (ended|go on)|^test-\d+ ", line))

    def empty(self) -> bool:
        return self.entries() == [] and not self.left()

    def listed(self) -> list[dict]:
        result = self.run_queue("list", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)


class TestASessionThatIsGone(Sessions, unittest.TestCase):
    def test_a_running_and_a_waiting_job_go_on_as_the_same_process_and_their_session_hears_of_both_once(self):
        session = self.session(self.held(*self.job("first", 7)), self.held(*self.job("second", 5)))
        self.until((self.base / "first.before").exists)
        self.ended_session(session)
        time.sleep(1)
        self.assertEqual((self.runs(), [row["status"] for row in self.listed()]), (["first"], ["active", "waiting"]))
        self.go("first", "second")
        self.until((self.base / "second.after").exists)
        self.until(self.empty)
        for name in ("first", "second"):
            with self.subTest(job=name):
                before, after = self.facts(name, "before"), self.facts(name, "after")
                self.assertEqual(before, after)
        self.assertEqual(self.runs(), ["first", "second"])
        said = self.told()
        self.assertRegex(said, r"2 of your queue jobs ended while your session was gone")
        self.assertRegex(said, r"test-1 ended with exit code 7: .*; log \S+/logs/test-1-\d+\.log")
        self.assertRegex(said, r"test-2 ended with exit code 5: ")
        self.assertEqual(self.told(), "")

    def test_a_session_that_closes_and_kills_its_whole_process_tree_leaves_its_jobs_running(self):
        session = self.session(self.held(*self.job("first", 7)), self.held(*self.job("second", 0)))
        self.until((self.base / "first.before").exists)
        session.terminate()
        session.wait(timeout=30)
        self.go("first", "second")
        self.until(self.empty)
        self.assertEqual(self.runs(), ["first", "second"])
        self.assertRegex(self.told(), r"(?s)test-1 ended with exit code 7.*test-2 ended with exit code 0")

    def test_another_session_hears_nothing_of_these_jobs(self):
        session = self.session(self.held(*self.job("first", 7)))
        self.until((self.base / "first.before").exists)
        self.ended_session(session)
        self.go("first")
        self.until(self.empty)
        self.assertEqual(self.heard_at_the_start("s2"), "")
        self.assertIn("exit code 7", self.told())

    def test_the_list_says_that_the_session_is_gone_and_the_operator_ends_both_jobs(self):
        session = self.session(self.held(*self.job("first", 7)), self.held(*self.job("second", 5)))
        self.until((self.base / "first.before").exists)
        refused = self.run_queue("cancel", "test-1", "--operator", "--reason", "no longer needed")
        self.assertEqual((refused.returncode, "never cut short" in refused.stderr), (2, True))
        self.ended_session(session)
        self.until(lambda: [row.get("alone") for row in self.listed()] == [True, True])
        for entry_id in ("test-2", "test-1"):
            with self.subTest(job=entry_id):
                self.assertEqual(self.run_queue("cancel", entry_id, "--operator", "--reason", "no longer needed").returncode, 0)
        self.until(self.empty)
        self.assertEqual(self.runs(), ["first"])
        self.assertFalse((self.base / "first.after").exists())
        self.assertRegex(self.told(), r"test-1 ended with exit code 143")

    def test_a_running_job_ends_at_its_limit_of_memory(self):
        session = self.session(self.limited("0.07", sys.executable, str(GROWING), str(self.base / "never")))
        self.until(lambda: any(e["status"] == "active" and e["child"] for e in self.entries()))
        self.ended_session(session)
        (self.base / "asked").write_bytes(b"." * 4000)
        self.until(self.empty)
        self.assertRegex(self.told(), r"test-1 ended with exit code 137")


class TestASessionThatComesBack(Sessions, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.env["CLAUDE_CODE_SESSION_ID"] = "s1"

    def at_the_prompt(self) -> str:
        """Returns:
            What the radio tells the session at its next prompt.
        """
        done = subprocess.run([sys.executable, str(RADIO), "hook"], input=json.dumps({"session_id": "s1"}), cwd=self.base, env=self.env, capture_output=True, text=True, timeout=60, check=True)
        return done.stdout

    def test_it_hears_which_jobs_still_go_on_and_of_the_end_of_each(self):
        gone = self.session(self.held(*self.job("first", 7)), self.held(*self.job("second", 5)))
        self.until((self.base / "first.before").exists)
        self.ended_session(gone)
        self.until(lambda: [row.get("alone") for row in self.listed()] == [True, True])
        (self.base / "session").unlink()
        self.session()
        said = self.heard_at_the_start("s1")
        self.assertRegex(said, r"(?s)2 of your queue jobs go on.*test-1 runs: .*test-2 waits: ")
        self.assertNotIn("ended with", said)
        self.assertNotIn("test-1", self.at_the_prompt())
        self.go("first", "second")
        self.until(self.empty_but_for_the_session)
        self.assertRegex(self.at_the_prompt(), r"(?s)kvb-org-queue to Ada: [^\n]*test-1 ended with exit code 7.*kvb-org-queue to Ada: [^\n]*test-2 ended with exit code 5")
        self.assertRegex(self.run_queue("ended").stdout, r"(?s)test-1 ended with exit code 7: .*; log \S+/logs/test-1-\d+\.log.*test-2 ended with exit code 5: ")
        self.assertEqual(self.run_queue("ended").stdout, "")

    def test_it_hears_of_a_job_whose_hold_did_not_look_again_yet(self):
        gone = self.session(self.looking("60", *self.job("first", 7)))
        self.until((self.base / "first.before").exists)
        self.assertEqual(self.heard_at_the_start("s1"), "")
        self.ended_session(gone)
        self.assertRegex(self.heard_at_the_start("s1"), r"(?s)1 of your queue jobs go on.*test-1 runs: ")
        self.assertNotIn("alone", self.entries()[0])

    def test_a_reader_that_sees_neither_the_hold_nor_its_session_does_not_call_the_session_gone(self):
        ended = subprocess.Popen(["true"])
        ended.wait()
        (self.root / "holds").mkdir(parents=True)
        with (self.root / "holds" / "5-6.lock").open("w", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            entry = {**stored(1, "active", (ended.pid, "1"), (ended.pid, "1")), "lock": "5-6", "session_process": [ended.pid, "1"]}
            for mark, told in (({}, False), ({"alone": True}, True)):
                with self.subTest(mark=mark):
                    self.write_store([{**entry, **mark}])
                    self.assertIs("test-1 runs: " in self.run_queue("ended").stdout, told)
                    self.assertEqual([one["id"] for one in self.entries()], ["test-1"])

    def empty_but_for_the_session(self) -> bool:
        return self.entries() == [] and not any(str(QUEUE) in line for line in self.left().values())


class TestWhoReadsAResult(Sessions, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.row = {"id": "test-1", "session": "s1", "title": "Run the tests", "cmd": "true", "status": "active", "code": 7, "log": None, "at": time.time()}
        (self.root / "queue.json").write_text(json.dumps({"seq": 1, "entries": [], "ended": [self.row]}), encoding="utf-8")

    def results(self) -> list[dict]:
        return json.loads((self.root / "queue.json").read_text(encoding="utf-8"))["ended"]

    def test_no_session_reads_or_takes_the_result_of_another_one(self):
        self.env["CLAUDE_CODE_SESSION_ID"] = "s2"
        asked = self.run_queue("ended", "--session", "s1")
        self.assertEqual((asked.returncode, asked.stdout), (0, ""))
        self.assertEqual(self.heard_at_the_start("s1"), "")
        self.assertEqual(self.results(), [self.row])

    def test_a_session_reads_its_own_result_without_naming_itself_and_without_waiting_for_input(self):
        self.env["CLAUDE_CODE_SESSION_ID"] = "s1"
        read, write = os.pipe()
        self.addCleanup(os.close, read)
        self.addCleanup(os.close, write)
        done = subprocess.run([sys.executable, str(QUEUE), "ended"], cwd=self.base, env=self.env, stdin=read, capture_output=True, text=True, timeout=30, check=False)
        self.assertRegex(done.stdout, r"1 of your queue jobs ended while your session was gone[\s\S]*test-1 ended with exit code 7: Run the tests")
        self.assertEqual((done.returncode, self.results()), (0, []))


class TestAnUpdate(Sessions, unittest.TestCase):
    def test_a_job_that_a_version_without_a_keeper_hands_over_keeps_its_place_and_its_marks(self):
        self.assertEqual(self.run_queue("pause").returncode, 0)
        command = self.job("first", 7)
        kept = {"id": "test-7", "seq": 7, "enqueued": time.time() - 600, "session": "s1", "cmd": shlex.join(command), "parked": {"ts": time.time() - 60, "reason": "until CI frees the slots"}}
        self.session([sys.executable, str(OUTLIVE / "handed.py"), str(self.root / "queue.json"), json.dumps(kept), json.dumps(self.held(*command))])
        [entry] = self.entries()
        self.assertEqual({key: entry.get(key) for key in kept}, kept)
        front = json.loads((self.base / "session").read_text(encoding="utf-8"))[0]
        self.assertNotEqual(entry["pid"], front)
        self.assertEqual(self.run_queue("resume").returncode, 0)
        self.until(lambda: "parked" in (self.listed()[0]["reason"] or ""))
        self.assertEqual(self.runs(), [])


class TestAHeldReview(Sessions, unittest.TestCase):
    def reviewed(self) -> subprocess.Popen:
        self.assertEqual(self.run_queue("pause").returncode, 0)
        return self.session([sys.executable, str(OUTLIVE / "review.py"), "take", str(REVIEW), str(self.base), json.dumps(self.held())])

    def test_a_review_knows_the_hold_it_took_while_its_session_lives_and_after_it_ended(self):
        for ends in (False, True):
            with self.subTest(session_ends=ends):
                (self.base / "own").unlink(missing_ok=True)
                (self.base / "session").unlink(missing_ok=True)
                session = self.reviewed()
                if ends:
                    self.ended_session(session)
                self.assertEqual(self.run_queue("resume").returncode, 0)
                self.until(lambda: self.entries() == [])
                self.assertEqual((self.base / "own").read_text(encoding="utf-8"), "True")
                if not ends:
                    self.ended_session(session)

    def test_the_number_of_a_program_that_ended_is_no_hold_of_a_review(self):
        gone = subprocess.Popen(["true"])
        gone.wait()
        marker = dict.fromkeys(("KVB_REVIEW_HOLD", "KVB_QUEUE_ABOVE"), str(gone.pid))
        # Exception: the suite itself may run inside a hold; without --fork that queue.py would stand above the review.
        subprocess.run(["setsid", "--fork", sys.executable, str(OUTLIVE / "review.py"), "held", str(REVIEW), str(self.base)], cwd=self.base, env={**self.env, **marker}, timeout=60, check=True)
        own = self.base / "own"
        self.until(lambda: own.exists() and own.read_text(encoding="utf-8") != "")
        self.assertEqual(own.read_text(encoding="utf-8"), "False")


class TestARestartOfTheComputer(Sessions, unittest.TestCase):
    def test_nothing_runs_twice_and_both_jobs_count_as_ended_without_a_result(self):
        session = self.session(self.held(*self.job("first", 7)), self.held(*self.job("second", 5)))
        self.until((self.base / "first.before").exists)
        self.ended_session(session)
        self.until(lambda: [row.get("alone") for row in self.listed()] == [True, True])
        self.swept()
        self.until(lambda: not self.left())
        self.go("first", "second", "third")
        self.assertEqual(self.listed(), [])
        after = self.run_queue("hold", "--kind", "test", "--task", "work/a", "--session", "s2", "--", *self.job("third", 0))
        self.assertEqual(after.returncode, 0, after.stderr)
        self.assertEqual(self.runs(), ["first", "third"])
        said = self.told()
        self.assertRegex(said, r"test-1 ended without a result: it was running .*nothing started it again")
        self.assertRegex(said, r"test-2 ended without a result: it was waiting .*nothing started it again")
        self.assertEqual((self.told(), self.runs()), ("", ["first", "third"]))


class TestASessionThatLives(Sessions, unittest.TestCase):
    def code(self, index: int) -> int | None:
        pid = json.loads((self.base / "session").read_text(encoding="utf-8"))[index]
        path = self.base / f"code-{pid}"
        return int(path.read_text(encoding="utf-8")) if path.exists() else None

    def pid(self, index: int) -> int:
        return json.loads((self.base / "session").read_text(encoding="utf-8"))[index]

    def test_the_caller_gets_the_output_and_the_exit_code_as_before(self):
        self.session(self.held(*self.job("first", 7)))
        self.until((self.base / "first.before").exists)
        self.go("first")
        self.until(lambda: self.code(0) is not None)
        self.assertEqual((self.code(0), self.empty(), self.told()), (7, False, ""))
        self.assertIn("first works", (self.base / f"heard-{self.pid(0)}").read_text(encoding="utf-8"))

    def test_a_waiting_hold_that_restarts_with_newly_installed_code_still_answers_its_caller(self):
        skills = self.base / "home" / ".agents" / "skills"
        for name in ("kvb-org-queue", "kvb-org-organize", "kvb-org-rasci", "kvb-org-radio"):
            shutil.copytree(QUEUE.parents[2] / name, skills / name)
        installed = skills / "kvb-org-queue" / "scripts" / "queue.py"
        self.assertEqual(self.run_queue("pause").returncode, 0)
        self.session(self.held(*self.job("first", 7)))
        heard = self.base / f"heard-{self.pid(0)}"
        self.until(lambda: "queue paused by Operator" in heard.read_text(encoding="utf-8"))
        self.go("first")
        installed.write_text(installed.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        self.until(lambda: "Restarting this hold" in heard.read_text(encoding="utf-8"))
        self.assertEqual(self.run_queue("resume").returncode, 0)
        self.until(lambda: self.code(0) is not None)
        self.assertEqual((self.code(0), self.runs(), self.entries()), (7, ["first"], []))
        self.assertNotIn("KVB_QUEUE_TIE", self.facts("first", "before")["environment"])

    def end_commands(self, signum: int, code: int) -> None:
        self.session(self.held(*self.job("first", 7)), self.held(*self.job("second", 5)))
        self.until((self.base / "first.before").exists)
        for index in (1, 0):
            os.kill(self.pid(index), signum)
        self.until(lambda: (self.code(0), self.code(1)) == (code, code))
        self.until(lambda: self.entries() == [])
        self.assertNotIn("second", self.runs())
        self.assertFalse((self.base / "first.after").exists())
        self.assertEqual(self.told(), "")

    def test_a_command_the_agent_ends_ends_its_job_whether_it_runs_or_waits(self):
        for signum, code in ((signal.SIGTERM, 128 + signal.SIGTERM), (signal.SIGKILL, -signal.SIGKILL)):
            with self.subTest(signal=signum.name):
                (self.base / "session").unlink(missing_ok=True)
                (self.base / "first.before").unlink(missing_ok=True)
                self.end_commands(signum, code)
                self.swept()


class TestAStoreNobodyCanRead(Sessions, unittest.TestCase):
    def test_the_hold_ends_with_the_code_and_the_words_of_one_without_a_keeper(self):
        records = self.base / "home" / ".claude" / "sessions"
        records.mkdir(parents=True)
        start = Path("/proc/self/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()[19]
        (records / "own.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": "s1", "procStart": start}), encoding="utf-8")
        (self.root / "queue.json").write_text("{", encoding="utf-8")
        done = self.run_queue("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", "true")
        self.assertEqual((done.returncode, "without an exit code" in done.stderr), (2, False), done.stderr)
        self.assertIn("is not valid JSON", done.stderr)


class TestJobsThatStay(Sessions, unittest.TestCase):
    def test_a_job_with_docker_ends_with_its_session_and_the_list_says_so_before(self):
        session = self.session(self.held("sh", "-c", 'exec "$@"', "docker", *self.job("first", 7)), self.held("docker", "ps", str(self.base)))
        self.until((self.base / "first.before").exists)
        self.assertEqual([row["stays"] for row in self.listed()], ["docker", "docker"])
        self.assertEqual(self.run_queue("list").stdout.count("ends with its session, as it uses Docker"), 2)
        self.ended_session(session)
        self.until(self.empty)
        self.assertEqual((self.runs(), (self.base / "first.after").exists()), (["first"], False))

    def test_a_job_that_turns_to_docker_without_its_session_ends(self):
        client = self.base / "bin" / "docker"
        client.parent.mkdir()
        shutil.copy(OUTLIVE / "docker.sh", client)
        session = self.session(self.held("sh", str(OUTLIVE / "turn.sh"), str(self.base)))
        self.until((self.base / "ready").exists)
        self.ended_session(session)
        (self.base / "turn").touch()
        self.until(self.empty)
        self.assertRegex(self.told(), r"test-1 ended with exit code 143")


class TestAForgedEntry(Sessions, unittest.TestCase):
    def forge(self, entry_id: str, **fields: object) -> None:
        store = self.root / "queue.json"
        data = json.loads(store.read_text(encoding="utf-8"))
        for entry in data["entries"]:
            if entry["id"] == entry_id:
                entry.update(fields)
        store.write_text(json.dumps(data), encoding="utf-8")

    def test_a_changed_entry_changes_neither_the_command_nor_the_limit_nor_the_log_nor_who_hears_of_it(self):
        outside = self.base / "outside.log"
        session = self.session(self.held(*self.job("first", 7)), self.limited("4", *self.job("second", 5)))
        self.until((self.base / "first.before").exists)
        self.ended_session(session)
        self.forge("test-2", cmd=f"touch {self.base}/forged", session="s2", name="Bob", title="another job", max_gb=0.001, cap_ram=0.0001, log="../../outside")
        self.go("first", "second")
        self.until(self.empty)
        self.assertEqual((self.runs(), (self.base / "forged").exists(), outside.exists()), (["first", "second"], False, False))
        self.assertEqual(self.heard_at_the_start("s2"), "")
        self.assertRegex(self.told(), r"test-2 ended with exit code 5: .*queue_outliving_job.*; log \S+/logs/test-2-\d+\.log")

    def test_a_log_folder_that_is_a_link_to_the_outside_is_not_written(self):
        outside = self.base / "outside"
        outside.mkdir()
        (self.root / "logs").symlink_to(outside, target_is_directory=True)
        session = self.session(self.held(*self.job("first", 7)))
        self.until((self.base / "first.before").exists)
        self.ended_session(session)
        self.go("first")
        self.until(self.empty)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertRegex(self.told(), r"test-1 ended with exit code 7: [^;]*$")


ROOM = ("unshare", "--user", "--map-root-user", "--mount", "--net")


@unittest.skipUnless(shutil.which("unshare") and subprocess.run([*ROOM, "true"], capture_output=True, check=False).returncode == 0, "no user namespaces here")
class TestTheRoomOfTheSession(Sessions, unittest.TestCase):
    def test_a_job_keeps_the_limits_of_its_session_and_has_no_network_once_the_filter_ended_with_it(self):
        closed = self.base / "closed"
        closed.mkdir()
        door = self.base / "door"
        proxy = subprocess.Popen([sys.executable, str(FILTER), str(door)], cwd=self.base)
        self.addCleanup(proxy.wait)
        self.addCleanup(proxy.kill)
        self.until((self.base / "door.ready").exists)
        session = self.session_in((*ROOM, "sh", str(OUTLIVE / "room.sh"), str(closed)), self.held(*self.job("first", 7, write=str(closed / "file"), host="192.0.2.1", socket=str(door))))
        self.until((self.base / "first.before").exists)
        self.assertEqual(self.facts("first", "before")["tries"], {"write": "Read-only file system", "host": "Network is unreachable", "socket": "done"})
        self.ended_session(session)
        proxy.kill()
        proxy.wait()
        self.go("first")
        self.until(self.empty)
        before, after = self.facts("first", "before"), self.facts("first", "after")
        self.assertEqual({**before, "tries": None}, {**after, "tries": None})
        self.assertNotEqual(before["spaces"]["net"], os.readlink("/proc/self/ns/net"))
        self.assertEqual(after["tries"], {"write": "Read-only file system", "host": "Network is unreachable", "socket": "Connection refused"})


if __name__ == "__main__":
    unittest.main()
