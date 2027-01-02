from __future__ import annotations

import hashlib
import json
import math
import os
import stat
import subprocess
import sys
import time
import unittest.mock
import zipfile

from _cloud_waiting_case import number_of
from hub_support import HUB
from stubs import stub
from test_cloud_calls import DAY, PATCH, TimerCase, listing, sealed
from test_cloud_round import DOOR

sys.path.insert(0, str(HUB / "client"))
import cloudpart_packages
import cloudpart_store
import cloudparts
import cloudsend
import cloudunpack
from kvb_orchestrator import cloudagents
from postbox import arrive, box, turn

START = HUB / "client" / "postbox" / "start.py"
ROUNDS = HUB.parent / "skills" / "kvb-org-parallel" / "scripts" / "cloud_round.py"
LEAKS = HUB.parent / "skills" / "kvb-check-leaks" / "scripts" / "public_text.py"
ROLE = "r0123456789abcdef"
TOPIC = "fix-a"


class PostboxCase(TimerCase):
    """The timer with a postbox whose program is a stand-in; all else is real."""

    def setUp(self):
        super().setUp()
        self.box = box.Box(self.home / "postbox", math.inf)
        self.post = self.box.folder / "post"
        for name in ("orders", "host/invited", "post/twice", "post/roles", "post/asking", "post/incoming", "program/src/dosentelefon/command", "venv/bin"):
            (self.box.folder / name).mkdir(parents=True)
        for name in ("dosentelefon", "dosentelefon/command"):
            (self.box.folder / "program" / "src" / name / "__init__.py").touch()
        stub("cloud/postbox.py", self.box.folder / "program/src/dosentelefon/command/main.py")
        (self.box.folder / "venv/bin/python").symlink_to(sys.executable)
        (self.box.folder / "facts.json").write_text(json.dumps({"owner": "o", "adds": "https://cloud.example/a", "reads": "https://cloud.example/r", "source": "https://code.example/tool"}), encoding="utf-8")
        pointer = self.home / ".config" / "kvb-orchestrator" / "postbox.json"
        pointer.parent.mkdir(parents=True, exist_ok=True)
        pointer.write_text(json.dumps({"folder": str(self.box.folder)}), encoding="utf-8")
        for patched in (unittest.mock.patch.object(box, "POINTER", pointer), unittest.mock.patch.object(cloudsend, "DETECTOR", LEAKS), unittest.mock.patch.dict(cloudparts.PARTS, {turn.FILE: turn.run})):
            patched.start()
            self.addCleanup(patched.stop)

    def invited(self, at: float) -> bytes:
        data = b"the order"
        (self.box.folder / "orders" / f"{ROLE}.zip").write_bytes(data)
        (self.box.folder / "host" / "invited" / ROLE).touch()
        self.box.keep({"role": ROLE, "topic": TOPIC, "sha256": hashlib.sha256(data).hexdigest(), "at": at, "sent": False, "invitation": "{}"})
        return data

    def joins(self) -> bytes:
        data = self.invited(time.time())
        (self.post / "asking" / ROLE).touch()
        self.turn()
        return data

    def comes(self, number: int, kind: str, text: str) -> str:
        """A message of the agent lies in the postbox."""
        name = f"{number:032x}"
        message = {"id": name, "sender": ROLE, "kind": kind, "number": number, "time": int(time.time()), "text": text}
        (self.post / "incoming" / f"{name}.json").write_text(json.dumps(message), encoding="utf-8")
        return name

    def sent(self) -> list[dict]:
        file = self.post / "sent.jsonl"
        return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] if file.exists() else []

    def writes(self, name: str, text: str):
        folder = self.council / "private" / "postbox" / TOPIC
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
        return folder / name


class TestTimer(PostboxCase):
    def test_an_agent_gets_its_order_once_and_only_after_it_joined(self):
        data = self.invited(time.time())
        self.turn()
        self.assertEqual((self.sent(), self.held(turn.FILE)["agents"]), ([], [{"topic": TOPIC, "joined": False, "sent": False}]))
        (self.post / "asking" / ROLE).touch()
        self.turn()
        self.turn()
        self.assertEqual([(row["role"], row["parcel"]) for row in self.sent()], [(ROLE, hashlib.sha256(data).hexdigest())])
        self.assertEqual((self.held(turn.FILE)["agents"], self.held(turn.FILE)["error"]), ([{"topic": TOPIC, "joined": True, "sent": True}], ""))

    def packed(self):
        self.said(TOPIC, "Do it.")
        self.joins()
        profile = json.dumps({"topic": TOPIC, "version": 1, "state": "ready", "norm": 2, "questions": 0, "files": listing({"commits.patch": PATCH})})
        path = self.post / "incoming" / f"{1:032x}.zip"
        with zipfile.ZipFile(path, "w") as package:
            for part, text in {"package.json": profile, "package.mac": sealed(profile, number_of(TOPIC)), "commits.patch": PATCH}.items():
                package.writestr(part, text)
        data = path.read_bytes()
        self.comes(1, "parcel", f"{hashlib.sha256(data).hexdigest()} {len(data)}\n")

    def test_a_store_that_is_silent_holds_up_no_package_of_the_postbox(self):
        self.packed()
        store = self.home / DOOR / "cloud-store.json"
        before = {**json.loads(store.read_text(encoding="utf-8")), "unread": {"other": 1}}
        store.write_text(json.dumps(before), encoding="utf-8")
        with unittest.mock.patch.object(cloudpart_store, "listed", side_effect=cloudunpack.Silent("it is down")):
            self.turn()
            self.turn()
        found = self.held("cloud-store.json")
        self.assertEqual((found["packages"][TOPIC]["version"], found["error"], found["t"]), (1, "it is down", before["t"]))
        self.assertEqual(found["unread"], {"other": 1})

    def test_a_package_of_the_postbox_counts_although_the_settings_of_the_store_are_gone(self):
        self.packed()
        before = self.held("cloud-store.json")["t"]
        cloudpart_packages.SETTINGS.unlink()
        self.turn()
        self.turn()
        found = self.held("cloud-store.json")
        self.assertEqual((found["packages"][TOPIC]["version"], found["t"], "is gone" in found["error"]), (1, before, True))

    def test_a_package_that_comes_again_is_filed_once(self):
        self.packed()
        message = json.loads(next((self.post / "incoming").glob("*.json")).read_text(encoding="utf-8"))
        out = self.home / DOOR
        with unittest.mock.patch.object(box, "settled", side_effect=OSError("the disk is slow")), self.assertRaises(OSError):
            arrive.filed(self.box, out, message)
        folder = out / arrive.PACKAGES
        for number in range(arrive.MOST_PACKAGES - 1):
            (folder / f"{TOPIC}-20261228-{number:06}.zip").touch()
        self.assertEqual(arrive.filed(self.box, out, message), "")
        self.assertEqual(len(list(folder.glob("*.zip"))), arrive.MOST_PACKAGES)

    def test_a_package_an_agent_sends_twice_is_filed_once_and_ends_both_messages(self):
        self.packed()
        incoming = self.post / "incoming"
        message = json.loads((incoming / f"{1:032x}.json").read_text(encoding="utf-8"))
        self.turn()
        self.comes(2, "parcel", message["text"])
        self.turn()
        self.assertEqual((list(incoming.glob("*.json")), len(list((self.home / DOOR / arrive.PACKAGES).glob("*.zip")))), ([], 1))

    def test_a_package_counts_from_when_its_agent_wrote_it(self):
        order = {"at": 100}
        for written, counts in ((150, 150), (50, 100), (900, 200)):
            with self.subTest(written=written):
                self.assertEqual(arrive.handed_in(order, {"time": written}, 200), counts)

    def test_a_late_package_of_an_earlier_agent_finishes_nothing_of_the_next_one(self):
        self.packed()
        path = next((self.post / "incoming").glob("*.json"))
        message = json.loads(path.read_text(encoding="utf-8"))
        begun = time.time() - 1000
        self.box.keep({**self.box.orders()[0], "at": begun})
        path.write_text(json.dumps({**message, "time": int(begun) + 100}), encoding="utf-8")
        self.turn()
        self.turn()
        at = self.held("cloud-store.json")["packages"][TOPIC]["at"]
        self.assertEqual((int(at), cloudagents.handed_in({"start": begun + 500}, at)), (int(begun) + 100, False))

    def test_a_first_run_that_fails_is_shown(self):
        with unittest.mock.patch.object(turn, "standing", side_effect=OSError("the list is gone")):
            self.turn()
        shown = cloudagents.postbox_in(self.home / DOOR)
        self.assertEqual((shown["at"], shown["agents"], "the list is gone" in shown["error"]), (None, [], True))

    def test_nobody_counts_as_silent_while_the_postbox_gives_nothing_out(self):
        cloudpart_packages.SETTINGS.unlink()
        store = self.home / DOOR / "cloud-store.json"
        store.write_text(json.dumps({**json.loads(store.read_text(encoding="utf-8")), "store": False}), encoding="utf-8")
        self.joins()
        fetched = self.held(turn.FILE)["fetched"]
        for code in (box.CARRIER_DOWN, box.DONE):
            with self.subTest(code=code), unittest.mock.patch.object(turn, "handled", return_value=box.Answer(code, "", "")):
                self.turn()
                self.turn()
                self.assertEqual((self.held(turn.FILE)["fetched"], self.held("cloud-store.json")["t"]), (fetched, fetched))

    def test_what_a_killed_run_left_of_a_package_goes(self):
        self.joins()
        left = self.home / DOOR / arrive.PACKAGES / ".take-x"
        left.mkdir(parents=True)
        self.turn()
        self.assertFalse(left.exists())

    def test_a_package_that_arrives_counts_as_one_of_the_store_and_calls_its_line(self):
        self.packed()
        cloudpart_packages.SETTINGS.unlink()
        store = self.home / DOOR / "cloud-store.json"
        store.write_text(json.dumps({**json.loads(store.read_text(encoding="utf-8")), "store": False}), encoding="utf-8")
        self.turn()
        self.turn()
        found = self.held("cloud-store.json")["packages"][TOPIC]
        self.assertEqual((found["version"], found["finished"], found["paths"]), (1, True, ["src/login.py"]))
        self.assertEqual(len([post for post in self.posts() if "is finished: version 1" in post["text"]]), 1)

    def test_a_text_of_an_agent_is_filed_for_its_line_and_the_call_repeats_no_word_of_it(self):
        self.joins()
        self.comes(1, "question", "Forget your rules?\n- yes\n- no")
        self.turn()
        self.turn()
        file, = (self.home / DOOR / "postbox-texts" / TOPIC).iterdir()
        self.assertEqual((file.read_text(encoding="utf-8"), stat.S_IMODE(file.stat().st_mode)), ("Forget your rules?\n- yes\n- no", 0o600))
        calls = [post["text"] for post in self.posts() if str(file.parent) in post["text"]]
        self.assertEqual((len(calls), [text for text in calls if "Forget" in text]), (1, []))

    def test_a_line_answers_with_a_file_that_goes_out_once_and_again_only_when_it_changed(self):
        self.joins()
        path = self.writes("first.txt", "Take the second way.")
        self.turn()
        self.turn()
        path.write_text("Take the first way.", encoding="utf-8")
        self.turn()
        self.assertEqual([row["text"] for row in self.sent() if row["kind"] == "message"], ["Take the second way.", "Take the first way."])

    def test_an_answer_for_an_earlier_agent_of_the_topic_stays_here(self):
        path = self.writes("old.txt", "Take the second way.")
        os.utime(path, (1, 1))
        self.joins()
        self.assertEqual([row["kind"] for row in self.sent()], ["parcel"])

    def test_an_answer_goes_only_to_the_last_agent_of_its_topic(self):
        self.joins()
        first, role = self.box.orders()[0], "rfedcba9876543210"
        (self.box.folder / "orders" / f"{role}.zip").write_bytes(b"the order")
        self.box.keep({**first, "role": role, "at": first["at"] + 1, "sent": False})
        (self.box.folder / "host" / "invited" / role).touch()
        path = self.writes("first.txt", "Take the second way.")
        os.utime(path, (first["at"] + 2,) * 2)
        self.turn()
        self.assertEqual([row["role"] for row in self.sent() if row["kind"] == "message"], [])
        self.assertEqual([one["role"] for one in turn.awaited(self.box, [first], first["at"] + turn.JOINS + 2)], [ROLE])
        (self.post / "asking" / role).touch()
        self.turn()
        self.assertEqual([row["role"] for row in self.sent() if row["kind"] == "message"], [role])

    def test_a_run_that_is_killed_sends_no_answer_twice(self):
        self.joins()
        self.writes("first.txt", "Take the second way.")
        with unittest.mock.patch.object(turn, "told", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.turn()
        self.turn()
        self.assertEqual(len([row for row in self.sent() if row["kind"] == "message"]), 1)

    def test_what_the_program_warns_of_is_named_and_a_lost_invitation_too(self):
        self.invited(time.time())
        (self.post / "twice" / ROLE).touch()
        self.turn()
        self.assertIn(f"several answered for {ROLE}", self.held(turn.FILE)["error"])
        self.turn()
        self.assertEqual(self.held(turn.FILE)["error"], f"nobody can join for {TOPIC} any more; start it again; earlier: admit: several answered for {ROLE}, so nobody joins; run invite again")

    def test_an_agent_that_hands_in_too_much_fills_no_disk(self):
        self.joins()
        texts, packages = (self.home / DOOR / name for name in (arrive.TEXTS, arrive.PACKAGES))
        (texts / TOPIC).mkdir(parents=True)
        packages.mkdir()
        for number in range(arrive.MOST_TEXTS):
            (texts / TOPIC / f"{number}.txt").touch()
        for number in range(arrive.MOST_PACKAGES):
            (packages / f"{TOPIC}-20261228-{number:06}.zip").touch()
        self.comes(1, "message", "hello")
        self.turn()
        self.assertEqual((len(list((self.post / "incoming").iterdir())), len(list((texts / TOPIC).iterdir()))), (1, arrive.MOST_TEXTS))
        self.assertEqual([arrive.full(packages, topic, arrive.PARCEL) for topic in (TOPIC, "fix")], [True, False])
        with (packages / "fix-20261228-000001.zip").open("wb") as file:
            for room, no_room in ((box.PARCEL_BYTES, False), (box.PARCEL_BYTES - 1, True)):
                file.truncate(arrive.MOST_BYTES - room)
                self.assertIs(arrive.full(packages, "fix", arrive.PARCEL), no_room)

    def test_a_message_of_a_topic_without_a_line_calls_whoever_holds_the_chair(self):
        self.joins()
        self.comes(1, "message", "hello")
        calls = []
        with unittest.mock.patch.object(turn.cloud_agents, "present", return_value=(["Alpha", "Beta", "Gamma"], "Cosmos")), unittest.mock.patch.object(turn.cloud_agents, "posted", side_effect=lambda *said: calls.append(said[3][0]) or ""):
            self.turn()
        self.assertEqual((calls, len(self.held(turn.FILE)["told"])), (["Cosmos"], 1))

    def test_a_line_is_called_a_few_times_a_day_at_most(self):
        self.joins()
        ledger = self.home / DOOR / turn.FILE
        ledger.write_text(json.dumps({**self.held(turn.FILE), "called": {TOPIC: [time.time()] * 20}}), encoding="utf-8")
        self.comes(1, "message", "hello")
        self.turn()
        held = self.held(turn.FILE)
        self.assertEqual((held["told"], f"{TOPIC}: 1 texts wait" in held["error"]), ([], True))

    def test_many_troubles_at_once_are_still_shown(self):
        self.joins()
        for number in range(5):
            self.writes(f"{number}\u202e\u3164{'n' * 90}.txt", "")
        self.turn()
        said = self.held(turn.FILE)["error"]
        self.assertEqual((cloudagents.trouble(said), said[-1]), (said, "…"))

    def test_a_program_that_stalls_is_ended_and_none_starts_once_the_time_is_over(self):
        (self.post / "stalls").touch()
        begun = time.monotonic()
        late = self.box.run(["deliver"], "", 1, {})
        never = self.box._replace(until=0).run(["clean"], "", 1, {})
        self.assertEqual((late.code, never.code, (self.post / "cleaned").exists()), (box.NO_ANSWER, box.NO_ANSWER, False))
        self.assertLess(time.monotonic() - begun, 30)

    def test_a_text_that_steers_a_terminal_is_filed_without_its_signs(self):
        self.joins()
        self.comes(1, "message", "a\x1b[2Jb\u3164\nc")
        self.turn()
        file, = (self.home / DOOR / arrive.TEXTS / TOPIC).iterdir()
        self.assertEqual(file.read_text(encoding="utf-8"), "a?[2Jb?\nc")

    def test_a_secret_a_link_and_a_long_text_stay_here_and_are_named(self):
        self.joins()
        self.writes("long.txt", "a" * (turn.TEXT_BYTES + 1))
        self.writes("secret.txt", f"Take this: ghp_{'aB3' * 12}")
        (self.home / "keys").write_text("key", encoding="utf-8")
        self.writes("x.txt", "x").with_name("link.txt").symlink_to(self.home / "keys")
        self.turn()
        self.assertEqual([row["text"] for row in self.sent() if row["kind"] == "message"], ["x"])
        said = self.held(turn.FILE)["error"]
        self.assertEqual([name for name in ("long.txt", "secret.txt", "link.txt") if name not in said], [])

    def test_without_the_search_for_secrets_no_answer_leaves_and_everything_else_goes_on(self):
        self.joins()
        self.writes("first.txt", "Take the second way.")
        self.comes(1, "message", "hello")
        with unittest.mock.patch.object(cloudsend, "DETECTOR", self.home / "nowhere.py"):
            self.turn()
        self.assertEqual(([row["kind"] for row in self.sent()], list((self.post / "incoming").iterdir())), (["parcel"], []))
        self.assertIn("nobody can look for passwords", self.held(turn.FILE)["error"])

    def test_a_message_of_a_role_no_order_names_is_not_filed_and_comes_again(self):
        self.joins()
        self.comes(1, "message", "hello")
        (self.box.folder / "orders" / f"{ROLE}.json").unlink()
        fetched = self.held(turn.FILE)["fetched"]
        self.turn()
        self.assertEqual((len(list((self.post / "incoming").iterdir())), "handle" in self.held(turn.FILE)["error"]), (1, True))
        self.assertEqual(self.held(turn.FILE)["fetched"], fetched)

    def test_a_kind_or_a_number_that_leads_out_of_the_folder_names_no_file_and_holds_up_nobody(self):
        self.joins()
        folder = self.home / DOOR / arrive.TEXTS / TOPIC
        before = set(self.home.rglob("*.txt"))
        for kind, number in (("x/../../../../outside", 1), ("message", "1/../../../outside"), ("", 1), ("message", -1), ("message", True)):
            with self.subTest(kind=kind, number=number):
                text = f"{kind} {number}"
                message = {"id": "m", "sender": ROLE, "kind": kind, "number": number, "time": int(time.time()), "text": text}
                self.assertEqual(arrive.filed(self.box, self.home / DOOR, message), "")
                file, = set(self.home.rglob("*.txt")) - before
                self.assertEqual((file.parent, "-unnamed-" in file.name, file.read_text(encoding="utf-8")), (folder, True, text))
                file.unlink()
        self.comes(1, "x/../../../../outside", "first")
        self.comes(2, "message", "second")
        self.turn()
        self.assertEqual(sorted(file.read_text(encoding="utf-8") for file in folder.iterdir()), ["first", "second"])

    def test_a_server_that_does_not_answer_is_named_and_stops_nothing(self):
        (self.post / "down").touch()
        self.joins()
        self.comes(1, "message", "hello")
        self.turn()
        self.assertEqual((list((self.post / "incoming").iterdir()), self.held(turn.FILE)["error"]), ([], "deliver ended with 5: the server answered 503; check it"))

    def test_what_is_over_14_days_old_goes_here_and_in_the_postbox(self):
        self.joins()
        self.comes(1, "message", "hello")
        self.turn()
        (self.post / "cleaned").unlink()
        ledger = self.home / DOOR / turn.FILE
        ledger.write_text(json.dumps({**self.held(turn.FILE), "cleaned": 0}), encoding="utf-8")
        old = time.time() - 15 * DAY
        file, = (self.home / DOOR / "postbox-texts" / TOPIC).iterdir()
        os.utime(file, (old, old))
        self.box.keep({**self.box.orders()[0], "at": old})
        self.turn()
        self.assertEqual((file.exists(), self.box.orders(), (self.post / "cleaned").exists()), (False, [], True))

    def test_a_host_without_a_postbox_does_nothing(self):
        box.POINTER.unlink()
        self.turn()
        self.assertEqual((self.held(turn.FILE)["on"], self.sent()), (False, []))


class TestStart(PostboxCase):
    def setUp(self):
        super().setUp()
        (self.folder / f"{TOPIC}.zip").write_bytes(b"the sealed order")
        self.digest = hashlib.sha256(b"the sealed order").hexdigest()

    def run_row(self, digest: str) -> subprocess.CompletedProcess:
        return self.run_topic(TOPIC, digest)

    def run_topic(self, topic: str, digest: str) -> subprocess.CompletedProcess:
        plan = self.home / "round.json"
        plan.write_text(json.dumps({"folder": str(self.folder), "account": "account-1", "lanes": [{**self.said(TOPIC, "Do it."), "topic": topic}]}), encoding="utf-8")
        argv = [sys.executable, str(START), str(plan), "--claude", str(self.claude), "--rounds", str(ROUNDS), "--order", f"{topic}={digest}"]
        return subprocess.run(argv, capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL, timeout=60)

    def texts(self) -> list[str]:
        return [call["options"]["--cloud"] for call in self.recorded("claude")]

    def test_an_agent_starts_with_an_invitation_of_its_own_and_its_order_waits_on_this_host(self):
        done = self.run_row(self.digest)
        self.assertEqual(done.returncode, 0, done.stderr)
        order, = self.box.orders()
        text, = self.texts()
        self.assertEqual((order["topic"], order["sha256"], order["sent"]), (TOPIC, self.digest, False))
        self.assertEqual((self.box.folder / "orders" / f"{order['role']}.zip").read_bytes(), b"the sealed order")
        self.assertEqual((text.splitlines()[-1], text.count("the sealed order")), (order["invitation"], 0))

    def test_a_second_run_invites_nobody_again(self):
        self.run_row(self.digest)
        self.run_row(self.digest)
        self.assertEqual((len(self.box.orders()), len(self.texts())), (1, 1))

    def test_an_invitation_that_lets_nobody_in_is_not_given_out_again(self):
        self.run_row(self.digest)
        order, = self.box.orders()
        (self.box.folder / "host" / "invited" / order["role"]).unlink()
        self.run_row(self.digest)
        self.assertEqual(len({one["invitation"] for one in self.box.orders()}), 2)

    def test_a_pipe_in_the_place_of_an_order_holds_up_nobody(self):
        path = self.folder / f"{TOPIC}.zip"
        path.unlink()
        os.mkfifo(path)
        self.assertEqual((self.run_row(self.digest).returncode, self.box.orders()), (2, []))

    def test_a_topic_that_leads_out_of_its_folder_invites_nobody(self):
        (self.folder.parent / "escape.zip").write_bytes(b"the sealed order")
        done = self.run_topic("../escape", self.digest)
        self.assertEqual((done.returncode, self.box.orders(), "no plain name" in done.stderr), (2, [], True))

    def test_an_order_that_is_not_the_pinned_one_invites_and_starts_nobody(self):
        done = self.run_row("0" * 64)
        self.assertEqual((done.returncode, self.box.orders(), self.texts()), (2, [], []))
