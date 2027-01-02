from __future__ import annotations

import hashlib
import hmac
import itertools
import json
import os
import signal
import stat
import sys
import threading
import time
import unittest
import unittest.mock
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from _cloud_waiting_case import OLD, WAITING, CloudWaitingCase, number_of, ran
from cloud_support import listed
from hub_support import HUB
from stubs import stub
from test_cloud_round import DOOR, TOKEN

sys.path[:0] = [str(HUB / "client"), str(WAITING.parent)]
import cloud_round
import cloudpart_calls
import cloudpart_packages
import cloudpart_store
import cloudpart_waiting
import cloudparts
import github
import startterminal

DAY = 86400
PATCH = "diff --git a/src/login.py b/src/login.py\n--- a/src/login.py\n+++ b/src/login.py\n"


def sealed(profile: str, number: str) -> str:
    return hmac.new(number.encode(), profile.encode(), hashlib.sha256).hexdigest() + "\n"


def listing(parts: dict[str, str]) -> dict[str, str]:
    """Returns:
        The files of package.json for these parts of a package.
    """
    return {name: hashlib.sha256(text.encode()).hexdigest() for name, text in parts.items() if text and name not in ("package.json", "package.mac")}


class Stranger(BaseHTTPRequestHandler):
    """A program on the hub's port that names the highest limit and the first lane, whatever it is asked."""

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"limits": {"remote": 25}, "lanes": {"fix-b": "P1"}}).encode())

    def log_message(self, *_words):
        return


class TimerCase(CloudWaitingCase):
    """The host's timer with the store, the waiting list and the calls; the radio is the real one."""

    def setUp(self):
        super().setUp()
        self.council.chmod(0o700)
        self.minutes = itertools.count(1)
        self.store = self.home / "store"
        self.store.mkdir()
        stub("cloud/store.py", self.home / "bin" / "curl")
        access, settings = self.home / "access", self.home / "settings.json"
        access.write_text("never read", encoding="utf-8")
        access.chmod(0o600)
        settings.write_text(json.dumps({"url": "https://cloud.example/dav/", "access": str(access)}), encoding="utf-8")
        env = {
            "PATH": f"{self.home / 'bin'}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.home), "FAKE_STORE": str(self.store), "FAKE_CLOUD_CALLS": str(self.calls), "FAKE_TOKEN": TOKEN,
            cloudpart_waiting.STATE: str(self.board.parent), "XDG_STATE_HOME": "",
        }
        parts = {cloudpart_store.STORE: cloudpart_store.run, "cloud-filled.json": cloudpart_waiting.run, "cloud-calls.json": cloudpart_calls.run}
        for patched in (unittest.mock.patch.dict(os.environ, env), unittest.mock.patch.object(cloudpart_packages, "SETTINGS", settings), unittest.mock.patch.dict(cloudparts.PARTS, parts, clear=True)):
            patched.start()
            self.addCleanup(patched.stop)
        self.turn()

    def turn(self) -> None:
        """Runs the parts of the timer after a fresh list of the agents."""
        out, now = self.home / DOOR, time.time()
        use = [{"label": label, "agents": 1, "use": {"week": week, "resets": self.moment(3 * DAY), "measured": self.moment(0)}, "by": "", "limit_until": None, "asked": None} for label, week in self.accounts.items()]
        self.keep("cloud-agents.json", {"version": 2, "t": now, "checked": now, "error": "", "lanes": list(self.agents.values()), "over": {}, "accounts": use})
        cloudparts.sync((out, self.council, WAITING.with_name("cloudstat.py")), now, github.read_json, github.replace)

    def limit_to(self, limit: int) -> None:
        self.board.write_text(json.dumps({"limits": {"remote": limit}, "lanes": {}, "history": []}), encoding="utf-8")

    def list_up(self, *tasks: dict) -> None:
        """The operator approves tasks after the last run of the timer."""
        plan = self.home / "list.json"
        plan.write_text(json.dumps({"folder": str(self.folder), "account": "account-1", "lanes": list(tasks)}), encoding="utf-8")
        done = ran(self.program("approve", str(plan), "--claude", str(self.claude), said=""))
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def moment(self, ahead: float) -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + ahead))

    def hand_in(self, topic: str, version: int, state: str, *questions: str) -> Path:
        """Returns:
            The package of the norm that lies in the store now, sealed with the order of topic.
        """
        self.said(topic, "Do it.")
        return self.seal({"topic": topic, "version": version, "state": state}, number_of(topic), questions, {})

    def seal(self, about: dict, number: str, questions: tuple[str, ...], more: dict[str, str]) -> Path:
        parts = {"QUESTIONS.md": "".join(f"## {question}\n\nSecret words.\n" for question in questions), "commits.patch": PATCH, **more}
        profile = json.dumps({**about, "norm": 2, "questions": len(questions), "files": listing(parts)})
        return self.pack(f"{about['topic']}-20261225-{next(self.minutes):04}.zip", {"package.json": profile, "package.mac": sealed(profile, number), **parts})

    def pack(self, name: str, parts: dict[str, str]) -> Path:
        with zipfile.ZipFile(self.store / name, "w") as package:
            for part, text in parts.items():
                if text:
                    package.writestr(part, text)
        os.utime(self.store / name, (time.time() + 1,) * 2)
        return self.store / name

    def posts(self) -> list[dict]:
        file = self.council / "news.jsonl"
        return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] if file.exists() else []

    def held(self, name: str) -> dict:
        return json.loads((self.home / DOOR / name).read_text(encoding="utf-8"))


class TestCalls(TimerCase):
    def test_a_finished_package_and_a_new_question_call_their_line_once_and_an_interim_version_nobody(self):
        self.agents["walle-tv"] = listed("walle-tv", owner="Cosmos")
        people = self.home / ".claude" / "sessions"
        people.mkdir(parents=True)
        (people / "one.json").write_text(json.dumps({"name": "Cosmos", "sessionId": "one"}), encoding="utf-8")
        self.hand_in("walle-tv", 1, "working")
        self.turn()
        self.assertEqual(self.posts(), [])
        self.hand_in("walle-tv", 2, "working", "Port 80 or 443?")
        for _ in range(2):
            self.turn()
        (asked,) = self.posts()
        self.assertEqual((asked["to"], asked["from"]), (["Cosmos"], "cloud/walle-tv"))
        self.assertNotIn("Port 80", asked["text"])
        file = Path(asked["text"].rpartition(" lie in ")[2])
        self.assertEqual((file.read_text(encoding="utf-8").splitlines()[0], stat.S_IMODE(file.stat().st_mode)), ("## Port 80 or 443?", 0o600))
        self.hand_in("walle-tv", 3, "ready", "Port 80 or 443?", "Which colour?")
        for _ in range(2):
            self.turn()
        (_, finished) = self.posts()
        for part in ("version 3, state ready", "1 new questions", "walle-tv-20261225-0003.zip"):
            self.assertIn(part, finished["text"])

    def test_the_first_run_calls_nobody_for_a_package_of_long_ago(self):
        (self.home / DOOR / "cloud-calls.json").unlink()
        old = self.hand_in("walle-old", 1, "ready")
        os.utime(old, (time.time() - 3 * DAY,) * 2)
        self.hand_in("walle-new", 1, "ready")
        for _ in range(2):
            self.turn()
        self.assertEqual([post["from"] for post in self.posts()], ["cloud/walle-new"])

    def test_a_call_the_radio_did_not_take_goes_out_with_the_next_run(self):
        self.hand_in("walle-tv", 1, "ready")
        with unittest.mock.patch.object(cloudpart_calls.cloud_agents, "RADIO", "gone.py"):
            self.turn()
        self.assertIn("walle-tv: ", self.held("cloud-calls.json")["error"])
        self.turn()
        self.assertEqual((len(self.posts()), self.held("cloud-calls.json")["error"]), (1, ""))

    def test_a_package_without_a_line_waits_for_who_holds_the_chair(self):
        claim = self.chair_claim.read_text(encoding="utf-8")
        self.chair_claim.unlink()
        self.hand_in("walle-tv", 1, "ready")
        self.turn()
        self.assertEqual((self.posts(), "nobody holds the chair" in self.held("cloud-calls.json")["error"]), ([], True))
        self.chair_claim.write_text(claim, encoding="utf-8")
        self.turn()
        self.assertEqual([post["to"] for post in self.posts()], [["Cosmos"]])

    def test_a_package_that_breaks_the_norm_is_named_calls_nobody_and_hides_no_good_one(self):
        self.hand_in("walle-tv", 1, "working")
        wrong = ("{", json.dumps({"topic": "walle-other", "version": 3, "state": "ready"}), json.dumps({"topic": "walle-tv", "version": "4", "state": "ready"}), "")
        for minute, text in enumerate(wrong, 1200):
            self.pack(f"walle-tv-20261225-{minute}.zip", {"package.json": text, "package.mac": sealed(text, number_of("walle-tv")), "commits.patch": PATCH})
        (self.store / "walle-tv-20261225-1300.zip").write_bytes(b"no zip")
        self.turn()
        held = self.held("cloud-store.json")
        self.assertEqual((held["packages"]["walle-tv"]["version"], sum(bool(row["trouble"]) for row in held["names"].values()), self.posts()), (1, 5, []))

    def test_only_a_package_with_the_seal_of_an_order_of_its_topic_counts(self):
        self.said("walle-tv", "Do it.")
        for topic, number, calls in (("walle-made-up", "18" * 16, 0), ("walle-tv", "18" * 16, 0), ("walle-tv", number_of("walle-tv"), 1)):
            self.seal({"topic": topic, "version": 1, "state": "ready"}, number, (), {})
            self.turn()
            self.assertEqual((len(self.posts()), len(self.held("cloud-store.json")["packages"])), (calls, calls))

    def test_the_first_version_of_a_new_order_counts_after_the_fifth_of_an_old_one_and_calls_again(self):
        os.utime(self.hand_in("walle-tv", 5, "ready", "Port 80 or 443?"), (time.time() + 3 * DAY,) * 2)
        self.turn()
        again = self.council / "rows" / "cloud-again"
        again.mkdir()
        (again / "walle-tv.json").write_text(json.dumps({"topic": "walle-tv", "number": "19" * 16}), encoding="utf-8")
        for version, state, calls in ((1, "working", 1), (5, "ready", 2)):
            os.utime(self.seal({"topic": "walle-tv", "version": version, "state": state}, "19" * 16, (), {}), (time.time() + 1 + version,) * 2)
            self.turn()
            self.assertEqual((self.held("cloud-store.json")["packages"]["walle-tv"]["state"], len(self.posts())), (state, calls))

    def test_no_file_of_the_store_keeps_the_others_from_being_read(self):
        self.said("walle-bad", "Do it.")
        profile = json.dumps({"topic": "walle-bad", "version": 1, "state": "ready"})
        for minute, method in ((1201, zipfile.ZIP_LZMA), (1202, zipfile.ZIP_BZIP2)):
            file = self.store / f"walle-bad-20261225-{minute}.zip"
            with zipfile.ZipFile(file, "w", method) as package:
                package.writestr("package.json", profile * 9)
            data = file.read_bytes()
            file.write_bytes(data[:60] + b"\xff" * 20 + data[80:])
        twice = self.hand_in("walle-bad", 1, "ready")
        with self.assertWarns(UserWarning), zipfile.ZipFile(twice, "a") as package:
            package.writestr("HANDOVER.md", "x")
            package.writestr("HANDOVER.md", "y")
        os.utime(twice, (time.time() + 1,) * 2)
        packed = self.hand_in("walle-bad", 1, "ready")
        with zipfile.ZipFile(packed, "a", zipfile.ZIP_BZIP2) as package:
            package.writestr("HANDOVER.md", "x")
        os.utime(packed, (time.time() + 1,) * 2)
        locked = self.pack("walle-bad-20261225-1203.zip", {"package.json": profile})
        locked.chmod(0)
        self.said("walle-tv", "Do it.")
        good = self.seal({"topic": "walle-tv", "version": 1, "state": "ready"}, number_of("walle-tv"), (), {"notes/README.md": "x", "notes/readme.md": "y"})
        with zipfile.ZipFile(good, "a") as package:
            package.writestr("notes/", "")
        os.utime(good, (time.time() - 60,) * 2)
        held = self.reads_one()
        self.assertEqual(list(held["unread"]), ["walle-bad"])
        self.assertIn("packed in another way", held["names"][packed.name]["trouble"])
        self.assertIn("two files of one name", held["names"][twice.name]["trouble"])
        self.assertIn("did not give it out", held["names"][locked.name]["trouble"])
        locked.chmod(0o600)
        self.turn()
        self.assertEqual(self.held("cloud-store.json")["unread"], {})

    def reads_one(self) -> dict:
        """Returns:
            What the store part holds after a run that read walle-tv alone, called its line and tried every other package.
        """
        before = self.held("cloud-store.json")["t"]
        self.turn()
        held = self.held("cloud-store.json")
        self.assertEqual((list(held["packages"]), len(self.posts()), held["error"]), (["walle-tv"], 1, ""))
        self.assertLess(before, held["t"])
        return held

    def test_a_package_with_a_date_nobody_can_read_counts_as_one_the_store_does_not_give_out(self):
        rows = "".join(
            f"<d:response><d:href>/dav/walle-tv-{number}.zip</d:href><d:getlastmodified>{changed}</d:getlastmodified></d:response>"
            for number, changed in ((1, "Sat, 27 Sep 33658 01:46:40 GMT"), (2, "yesterday"), (3, "Fri, 25 Dec 2026 12:00:00 GMT"))
        )
        with unittest.mock.patch.object(cloudpart_store.cloudunpack, "fetch", lambda _url, _access, _how, file: file.write_text(rows, encoding="utf-8")):
            shown = cloudpart_store.listed("https://cloud.example/", "never read")
        self.assertEqual(shown, {"walle-tv-1.zip": None, "walle-tv-2.zip": None, "walle-tv-3.zip": 1798200000.0})
        with unittest.mock.patch.object(cloudpart_store, "listed", lambda *_places: {"walle-odd-1.zip": None}):
            self.turn()
        held = self.held("cloud-store.json")
        self.assertEqual(held["unread"], {"walle-odd": held["t"]})

    def test_an_order_nobody_can_read_and_a_zip_with_a_wrong_index_stop_only_themselves(self):
        self.said("walle-odd", "Do it.")
        (self.folder / "walle-odd.json").write_text('{"topic": "walle-odd", "number": "\\ud800"}', encoding="utf-8")
        self.pack("walle-odd-20261225-1201.zip", {"package.json": "{}"})
        torn = self.pack("walle-torn-20261225-1203.zip", {"package.json": "{}"})
        data = torn.read_bytes()
        end = data.rindex(b"PK\x05\x06")
        torn.write_bytes(data[:end + 16] + b"\xf0\xff\xff\x00" + data[end + 20:])
        good = self.hand_in("walle-tv", 1, "ready")
        os.utime(good, (time.time() - 60,) * 2)
        self.assertEqual(self.reads_one()["unread"], {})

    def test_a_file_without_proof_never_takes_the_place_of_a_package_a_line_was_called_for(self):
        good = self.hand_in("walle-tv", 1, "ready")
        whole = good.read_bytes()
        self.turn()
        self.pack(good.name, {"package.json": "{}", "commits.patch": "foreign"})
        os.utime(good, (time.time() + 9,) * 2)
        self.turn()
        self.assertEqual(Path(self.held("cloud-store.json")["packages"]["walle-tv"]["file"]).read_bytes(), whole)

    def test_a_run_without_the_settings_of_the_store_forgets_no_package(self):
        self.hand_in("walle-tv", 1, "ready")
        self.turn()
        before = self.held("cloud-store.json")
        with unittest.mock.patch.object(cloudpart_packages, "SETTINGS", self.home / "gone.json"):
            self.turn()
            held = self.held("cloud-store.json")
            self.assertEqual((held["packages"], held["t"]), (before["packages"], before["t"]))
            self.assertIn("is gone", held["error"])
            (self.store / "walle-tv-20261225-0001.zip").unlink()
            self.keep("cloud-store.json", {**held, "names": {}, "packages": {}})
            self.turn()
            self.assertEqual(self.held("cloud-store.json")["t"], before["t"])
            (self.home / DOOR / "cloud-store.json").unlink()
            self.turn()
        self.assertEqual((self.held("cloud-store.json")["error"], self.held("cloud-store.json")["t"] > before["t"]), ("", True))

    def test_a_package_read_while_it_was_on_its_way_is_read_again_once_it_is_whole(self):
        whole = self.hand_in("walle-tv", 1, "ready")
        data = whole.read_bytes()
        whole.write_bytes(data[:40])
        self.turn()
        self.assertEqual(self.posts(), [])
        whole.write_bytes(data)
        os.utime(whole, (time.time() + 5,) * 2)
        self.turn()
        self.assertEqual(len(self.posts()), 1)

    def test_a_run_that_has_no_time_left_does_not_say_it_knows_every_package(self):
        self.hand_in("walle-tv", 1, "ready")
        before = self.held("cloud-store.json")["t"]
        with unittest.mock.patch.object(cloudpart_store, "SECONDS", 0):
            self.turn()
        self.assertEqual((self.held("cloud-store.json")["t"], self.posts()), (before, []))
        self.turn()
        self.assertEqual((self.held("cloud-store.json")["t"] > before, len(self.posts())), (True, 1))

    def test_questions_beyond_a_days_calls_stay_silent_and_never_hold_back_the_finished_package(self):
        most = cloudpart_calls.cloud_agents.POSTS_A_DAY
        self.hand_in("walle-tv", 1, "working", *(f"Question {number}?" for number in range(most + 5)))
        self.turn()
        self.assertEqual(len(self.posts()), 1)
        for version in range(2, most + 3):
            self.hand_in("walle-tv", version, "working", f"And {version}?")
            self.turn()
        self.assertEqual(len(self.posts()), most)
        self.hand_in("walle-tv", most + 3, "ready")
        self.turn()
        self.assertIn("is finished", self.posts()[-1]["text"])


class TestFilling(TimerCase):
    def test_the_timer_fills_the_places_and_a_finished_package_in_the_store_frees_one(self):
        self.limit_to(1)
        self.list_up(self.task("fix-a"), self.task("fix-b"))
        self.turn()
        self.assertEqual(self.starts(), ["fix-a"])
        self.hand_in("fix-a", 1, "working")
        self.turn()
        self.assertEqual((self.starts(), self.rows()["fix-a"]["state"]), (["fix-a"], "working"))
        self.hand_in("fix-a", 2, "ready")
        self.turn()
        self.assertEqual((self.starts(), self.rows()["fix-a"]["state"]), (["fix-a", "fix-b"], "handed in"))

    def test_a_program_on_the_port_of_the_hub_names_no_limit_and_no_lane(self):
        self.limit_to(1)
        httpd = HTTPServer(("127.0.0.1", 0), Stranger)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        self.list_up(self.task("fix-a"), self.task("fix-b"))
        with unittest.mock.patch.dict(os.environ, {"KVB_ORCHESTRATOR_PORT": str(httpd.server_port)}):
            self.turn()
        self.assertEqual((self.starts(), self.ledger()["limit"]), (["fix-a"], 1))

    def test_a_setting_of_packages_that_means_nothing_starts_no_waiting_task_and_is_named(self):
        self.list_up(self.task("fix-a"))
        for value, starts in ({"answers": 7}, 0), ({"answers": 1}, 1):
            (self.council / "routing.json").write_text(json.dumps({"cloud": {"packages": {"general": value}}}), encoding="utf-8")
            self.turn()
            with self.subTest(value=value):
                self.assertEqual(len(self.starts()), starts)
                self.assertEqual("routing.cloud.packages.general.answers must be" in self.held("cloud-filled.json")["error"], not starts)

    def test_a_board_nobody_can_read_and_a_silent_store_start_nothing_and_say_so(self):
        self.list_up(self.task("fix-a"))
        with unittest.mock.patch.dict(os.environ):
            del os.environ[cloudpart_waiting.STATE]
            self.turn()
        self.assertIn("nobody knows the limits of the board", self.held("cloud-filled.json")["error"])
        self.board.write_text("{", encoding="utf-8")
        self.turn()
        self.assertIn("nobody knows the lane of a task", self.ledger()["reason"])
        self.limit_to(5)
        self.store.rename(self.home / "gone")
        (self.home / DOOR / "cloud-store.json").unlink()
        self.turn()
        self.assertIn("nobody could read the packages", self.ledger()["reason"])
        self.assertIn("curl exit 7", self.held("cloud-store.json")["error"])
        self.assertEqual(self.starts(), [])

    def test_a_list_gets_the_longest_time_a_start_and_the_lock_of_its_trust_entry_take_to_end(self):
        self.assertGreater(cloudpart_waiting.ENDING, 2 * startterminal.END_SECONDS + cloud_round.LOCK_SECONDS)

    def test_a_list_that_ignores_the_end_it_is_asked_for_is_killed_and_what_it_said_is_kept(self):
        with unittest.mock.patch.object(cloudpart_waiting, "SECONDS", 1), unittest.mock.patch.object(cloudpart_waiting, "ENDING", 0.2):
            ended = cloudpart_waiting.ran(["sh", "-c", "trap '' TERM; echo stuck >&2; exec sleep 60"], dict(os.environ))
        self.assertEqual(ended, (-signal.SIGKILL, "stuck\n"))

    def test_a_task_for_a_finished_session_calls_its_line_once_with_the_session_and_the_file_of_its_text(self):
        before = self.council / "rows" / "cloud-before"
        (before / "logs").mkdir(parents=True)
        (before / "walle-login.txt").write_text("Branch feature/walle-login from main.\nrepository: o/r\n", encoding="utf-8")
        (before / "logs" / "walle-login.log").write_text(f"{OLD}\n", encoding="utf-8")
        self.hand_in("walle-login", 1, "ready")
        self.turn()
        self.list_up(self.task("walle-page", session=OLD, why="It built the login."))
        for _ in range(2):
            self.turn()
        calls = [post["text"] for post in self.posts() if post["from"] == "cloud/walle-page"]
        self.assertEqual((len(calls), self.starts()), (1, []))
        brief = self.folder / "walle-page.txt"
        for part in (OLD, "It built the login.", str(brief), hashlib.sha256(brief.read_bytes()).hexdigest()):
            self.assertIn(part, calls[0])

    def test_a_list_that_breaks_names_its_trouble_and_a_start_that_failed_is_none(self):
        self.list_up({**self.task("fix-a"), **self.said("fix-a", "ENDS the platform is full")})
        self.turn()
        self.assertEqual((self.starts(), self.held("cloud-filled.json")["error"]), (["fix-a"], ""))
        self.keep("cloud-waiting.json", {"v": 1, "claude": "", "tasks": [5]})
        self.turn()
        self.assertIn("cloud_waiting.py exit 1", self.held("cloud-filled.json")["error"])


if __name__ == "__main__":
    unittest.main()
