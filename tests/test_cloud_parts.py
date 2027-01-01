from __future__ import annotations

import importlib
import json
import os
import pickle
import shutil
import sys
import tempfile
import time
import types
import unittest
import unittest.mock
from collections.abc import Callable
from pathlib import Path

from hub_support import HUB

sys.path.insert(0, str(HUB / "client"))
import cloudpart_full
import cloudpart_packages
import cloudpart_rules
import cloudparts
import cloudsend
import github
from test_cloud_rules import CLOUD, NUMBER, OWNER, GitHub, cloud_rules, place

NOW = 1_800_000_000.0
DAY = 86400
RESETS = "2026-12-25T02:00:00Z"
LEAKS = Path(__file__).resolve().parents[1] / "skills" / "kvb-check-leaks" / "scripts" / "public_text.py"
ROOTS = Path(__file__).resolve().parents[1] / "skills" / "kvb-org-organize" / "scripts"
RULES = '''
import json, pathlib, sys
here = pathlib.Path(__file__)
with here.with_name("calls").open("a") as calls:
    calls.write(" ".join(sys.argv[1:]) + "\\n")
script = here.with_name("during.py")
if script.exists():
    exec(script.read_text())
sys.stdout.write(here.with_name("answer").read_text())
sys.exit(1)
'''
def rules(stop: str, at: str) -> str:
    return json.dumps({"v": 1, "at": at, "stop": stop, "repositories": [{"name": "o/r", "main": "locked", "stop": stop, "note": ""}]})


def lane(topic: str) -> dict:
    return {"topic": topic, "repository": "o/r", "account": "account-1", "ended": None, "pull": {"number": 7}, "status": {"state": "working", "account": "account-1", "use": None, "handover": None}}


def using(topic: str, use: dict) -> dict:
    """Returns a lane() whose agent measured this use of its account."""
    row = lane(topic)
    return {**row, "status": {**row["status"], "use": use}}


def share(week: float) -> dict:
    return {"week": week, "resets": RESETS, "measured": "2026-12-23T01:25:00Z"}


def answering(answer: tuple[int, str, str], kept: list) -> Callable:
    """Returns a gh that keeps every call and gives this answer."""
    def gh(argv: list[str], stdin: str) -> tuple[int, str, str]:
        kept.append((argv, stdin))
        return answer

    return gh


class PartsCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out, self.council, self.scripts = self.root / "out", self.root / "council", self.root / "skills" / "kvb-org-parallel" / "scripts"
        for folder in (self.out, self.scripts):
            folder.mkdir(parents=True)
        shutil.copytree(ROOTS, self.root / "skills" / "kvb-org-organize" / "scripts")
        patched = unittest.mock.patch.object(cloudpart_packages, "SETTINGS", self.root / "no-store.json")
        patched.start()
        self.addCleanup(patched.stop)
        self.answer(rules("off", "one"))
        (self.scripts / "cloud_rules.py").write_text(RULES, encoding="utf-8")

    def answer(self, text: str) -> None:
        (self.scripts / "answer").write_text(text, encoding="utf-8")

    def listed(self, *lanes: dict, accounts: tuple[dict, ...] = ()) -> None:
        (self.out / cloudparts.LIST).write_text(json.dumps({"version": 1, "lanes": list(lanes), "accounts": list(accounts)}), encoding="utf-8")

    def turn(self) -> None:
        self.turn_at(NOW)

    def turn_at(self, now: float) -> None:
        cloudparts.sync((self.out, self.council, self.scripts / "cloudstat.py"), now, github.read_json, github.replace)

    def file(self, name: str) -> dict:
        return json.loads((self.out / name).read_text(encoding="utf-8"))

    def calls(self, folder: Path) -> list[str]:
        file = folder / "calls"
        return file.read_text(encoding="utf-8").splitlines() if file.exists() else []


class TestRules(PartsCase):
    def test_the_rules_are_read_once_a_day_and_kept_as_the_script_prints_them(self):
        self.turn()
        self.turn_at(NOW + DAY - 1)
        found = self.file("cloud-rules.json")
        self.assertEqual((found["stop"], found["at"], found["repositories"][0]["main"], found["error"]), ("off", "one", "locked", ""))
        self.assertEqual(self.calls(self.scripts), ["check --json"])
        self.answer(rules("partly", "two"))
        self.turn_at(NOW + DAY)
        self.assertEqual(self.file("cloud-rules.json")["stop"], "partly")

    def test_a_failed_look_names_its_error_keeps_the_stop_and_is_tried_again_after_an_hour(self):
        self.answer(rules("on", "one"))
        self.turn()
        for text in ("", "[]", '{"stop": "maybe", "at": "x", "repositories": []}'):
            self.answer(text)
            self.turn_at(NOW + DAY)
            found = self.file("cloud-rules.json")
            self.assertEqual((found["stop"], found["at"]), ("on", "one"))
            self.assertIn("printed no state of the rules, exit 1", found["error"])
        self.assertEqual(len(self.calls(self.scripts)), 2)
        self.answer(rules("off", "two"))
        self.turn_at(NOW + DAY + 3600)
        self.assertEqual((self.file("cloud-rules.json")["stop"], self.file("cloud-rules.json")["error"]), ("off", ""))

    def test_an_answer_without_a_known_state_of_the_stop_is_none(self):
        self.answer(rules("maybe", "one"))
        self.turn()
        self.assertNotIn("stop", self.file("cloud-rules.json"))
        self.assertIn("printed no state", self.file("cloud-rules.json")["error"])

    def test_a_stop_pressed_while_github_is_asked_wins_over_the_answer(self):
        during = f"pathlib.Path({str(self.out / 'cloud-rules.json')!r}).write_text({rules('on', 'later')!r})"
        (self.scripts / "during.py").write_text(during, encoding="utf-8")
        self.turn()
        self.assertEqual((self.file("cloud-rules.json")["stop"], self.file("cloud-rules.json")["at"]), ("on", "later"))


class TestRealRules(PartsCase):
    """The real cloud_rules.py as the timer runs it; only gh is a stand-in."""

    def setUp(self):
        super().setUp()
        source = Path(cloud_rules.__file__)
        shutil.copy(source, self.scripts)
        shutil.copy(source.with_name("rulesets.py"), self.scripts)
        self.entries = [{"name": f"o/{name}", "lock": True, "invite": True, "bots": [], "robots": [], "tags": [], "guard": None} for name in ("first", "second")]
        listed = {"v": 1, "operator": {"login": OWNER, "id": NUMBER}, "cloud_login": CLOUD, "repositories": self.entries}
        (self.scripts.parent / "cloud-repositories.json").write_text(json.dumps(listed), encoding="utf-8")
        self.gh = self.root / "bin" / "gh"
        self.gh.parent.mkdir()
        folder = Path(__file__).resolve().parent
        self.gh.write_text(f"#!{sys.executable}\nimport pickle, sys\nsys.path.insert(0, {str(folder)!r})\nimport test_cloud_rules\ndone = pickle.load(open(__file__ + '.held', 'rb'))(sys.argv, input='')\nsys.stdout.write(done.stdout)\nsys.stderr.write(done.stderr)\nsys.exit(done.returncode)\n", encoding="utf-8")
        self.gh.chmod(0o755)
        patched = unittest.mock.patch.dict(os.environ, {"PATH": str(self.gh.parent)})
        patched.start()
        self.addCleanup(patched.stop)
        self.github = GitHub(first=place(False), second=place(True))
        self.stands(first="disabled", second="disabled")

    def stands(self, **stops: str) -> None:
        """Args:
            stops: per repository how its stop is set; its main is locked.
        """
        for entry in self.entries:
            name = entry["name"].removeprefix("o/")
            self.github.places[entry["name"]]["sets"] = {1: cloud_rules.lock(entry, NUMBER), 2: cloud_rules.halt(stops[name], NUMBER), 3: cloud_rules.kept(entry, NUMBER), 4: cloud_rules.tagged(entry, NUMBER)} if name in stops else {}

    def look(self, day: int) -> dict:
        with open(f"{self.gh}.held", "wb") as kept:
            pickle.dump(self.github, kept)
        self.turn_at(NOW + day * DAY)
        return self.file("cloud-rules.json")

    def test_an_open_repository_is_an_answer_and_a_silent_github_keeps_the_old_state(self):
        first = self.look(0)
        self.assertEqual((first["stop"], first["error"], [row["main"] for row in first["repositories"]]), ("off", "", ["locked", "locked"]))
        self.stands(first="active")
        opened = self.look(1)
        self.assertEqual((opened["stop"], opened["error"], [(row["main"], row["stop"]) for row in opened["repositories"]]), ("partly", "", [("locked", "on"), ("open", "missing")]))
        self.stands(first="active", second="active")
        known = self.look(2)
        self.assertEqual((known["stop"], known["error"]), ("on", ""))
        for one in self.github.places.values():
            one["why"] = "Bad Gateway (HTTP 502)"
        silent = self.look(3)
        self.assertEqual({key: silent[key] for key in ("stop", "at", "repositories")}, {key: known[key] for key in ("stop", "at", "repositories")})
        self.assertIn("exit 1: FAILED nobody can tell whether the stop is on: o/first", silent["error"])


class TestFull(PartsCase):
    """The rule and the sender are written elsewhere; here stand-ins of their interface."""

    def setUp(self):
        super().setUp()
        self.result = "sent"
        self.sent: list[dict] = []
        self.asked: list[tuple] = []
        self.due: list[str] = []
        rule = types.ModuleType("cloudfull")
        rule.due = self.fake_due
        sender = types.ModuleType("cloudsend")
        sender.composed = lambda kind, name, text, answers: (f"m-{len(self.asked)}", f"{kind} {name} {text}")
        sender.send = self.fake_send
        gh = self.root / "bin" / "gh"
        gh.parent.mkdir()
        gh.touch(mode=0o755)
        patches = [unittest.mock.patch.dict(sys.modules, {"cloudfull": rule, "cloudsend": sender}), unittest.mock.patch.dict(os.environ, {"PATH": str(gh.parent)})]
        for patched in patches:
            patched.start()
            self.addCleanup(patched.stop)

    def fake_due(self, accounts, agents, ledger, now):
        self.asked.append((accounts, agents, ledger))
        requests, self.due = [{"topic": topic} for topic in self.due], []
        return requests, {**ledger, "runs": len(self.asked)}, ["account-2: not measured"]

    def fake_send(self, messages, tools, ledger):
        self.assertTrue(callable(tools.gh))
        self.assertEqual(ledger, self.out / "cloud-sent.jsonl")
        self.assertEqual(self.file("cloud-full.json")["waiting"][:len(messages)], messages)
        self.sent += messages
        return [{"result": self.result, "reason": "closed"} for _ in messages]

    def test_the_agents_of_the_list_reach_the_rule_and_its_request_goes_out_once_as_the_hub(self):
        use = share(81.0)
        done = using("done", share(80))
        done["status"]["state"] = "done"
        self.listed(using("fix-a", use), done, {**lane("early"), "status": None}, {**lane("broken"), "status": {"broken": "its JSON"}}, {**lane("unseen"), "pull": None}, accounts=({"label": "account-1", "use": use, "agents": 2},))
        self.due = ["fix-a"]
        self.turn()
        self.turn()
        self.assertEqual(self.asked[0], ([{"label": "account-1", "use": use}], [{"topic": "fix-a", "account": "account-1", "state": "working"}, {"topic": "done", "account": "account-1", "state": "done"}], {}))
        self.assertEqual(self.asked[1][2], {"runs": 1})
        self.assertEqual([(one["repo"], one["number"], one["kind"], one["sender"]) for one in self.sent], [("o/r", 7, "handover", "Hub")])
        found = self.file("cloud-full.json")
        self.assertEqual((found["waiting"], found["asked"], found["reasons"], found["error"]), ([], {"fix-a": NOW}, ["account-2: not measured"], ""))

    def test_an_account_counts_as_full_when_two_agents_say_so_or_its_only_one(self):
        liar, calm = using("liar", share(100)), using("calm", share(30))
        for lanes, known in (
            ((liar, calm, lane("new")), False),
            ((liar, using("old", {**share(95), "resets": "2026-12-18T02:00:00Z"})), False),
            ((liar, calm, {**using("gone", share(90)), "ended": NOW}), False),
            ((liar, calm, using("other", {**share(80), "resets": "2026-12-25T02:00:01Z"})), True),
            ((liar,), True),
        ):
            with self.subTest(lanes=[one["topic"] for one in lanes]):
                live = sum(one["ended"] is None for one in lanes)
                self.listed(*lanes, accounts=({"label": "account-1", "use": share(100), "agents": live},))
                self.turn()
                accounts, agents, _ = self.asked[-1]
                self.assertEqual((len(accounts), len(agents)), (1, len(lanes)) if known else (0, 0))
                self.assertEqual("account-1: fewer than 2 of its agents measured 80 percent" in self.file("cloud-full.json")["reasons"], not known)

    def test_a_message_that_did_not_go_out_waits_under_the_same_id_and_one_github_refused_is_named(self):
        self.listed(lane("fix-a"))
        self.due, self.result = ["fix-a"], "unknown"
        self.turn()
        self.turn()
        self.assertEqual([one["id"] for one in self.sent], ["m-1", "m-1"])
        self.result = "failed"
        self.turn()
        self.turn()
        self.assertEqual((len(self.sent), self.file("cloud-full.json")["failed"]), (3, {"fix-a": "closed"}))

    def test_a_run_sends_a_batch_and_an_hour_at_most_what_a_sender_may(self):
        topics = [f"t{number}" for number in range(40)]
        self.listed(*(lane(topic) for topic in topics))
        self.due = topics
        counts = []
        for minute in (0, 5, 10, 61):
            self.turn_at(NOW + minute * 60)
            counts.append(len(self.sent))
        self.assertEqual(counts, [15, 30, 30, 40])
        self.assertEqual(sorted(one["topic"] for one in self.sent), sorted(topics))


class TestOff(PartsCase):
    def test_without_the_rule_the_part_is_quietly_off_keeps_what_waits_and_a_broken_rule_is_an_error(self):
        file = self.out / "cloud-full.json"
        file.write_text(json.dumps({"v": 1, "error": "old", "waiting": [{"id": "m-1"}]}), encoding="utf-8")
        for missing, state, error in (("cloudfull", "off", ""), ("numbers_it_needs", "off", "ModuleNotFoundError: gone")):
            absent = ModuleNotFoundError("gone", name=missing)
            with self.subTest(missing=missing), unittest.mock.patch.object(cloudpart_full.importlib, "import_module", side_effect=[absent]):
                self.listed(using("fix-a", share(95)), accounts=({"label": "account-1", "use": share(95), "agents": 1},))
                self.turn()
                found = self.file("cloud-full.json")
                self.assertEqual((found["state"], found["error"], found["waiting"]), (state, error, [{"id": "m-1"}]))


class TestRealSender(PartsCase):
    def test_the_real_sender_posts_the_request_once_and_drops_what_github_refuses(self):
        self.enterContext(unittest.mock.patch.object(cloudsend, "DETECTOR", LEAKS))
        rule = types.ModuleType("cloudfull")
        rule.due = lambda accounts, agents, ledger, now: ([] if ledger else [{"topic": "fix-a"}], {"asked": True}, [])
        for answer, waiting, failed in (((0, "HTTP/2.0 201 Created", ""), 0, {}), ((1, "", "gh: Not Found (HTTP 404)"), 0, {"fix-a"}), ((124, "", "no answer"), 1, {})):
            with self.subTest(answer=answer):
                (self.out / "cloud-full.json").unlink(missing_ok=True)
                posted = []
                with unittest.mock.patch.dict(sys.modules, {"cloudfull": rule}), unittest.mock.patch.object(cloudpart_full.shutil, "which", return_value="/usr/bin/gh"), unittest.mock.patch.object(cloudpart_full.github_actions, "gh_runner", return_value=answering(answer, posted)):
                    self.listed(lane("fix-a"))
                    self.turn()
                found = self.file("cloud-full.json")
                self.assertEqual((found["error"], len(found["waiting"]), set(found["failed"])), ("", waiting, set(failed)))
                self.assertEqual((len(posted), posted[0][0][4]), (1, "repos/o/r/issues/7/comments"))
                self.assertIn("cloud-agent handover", json.loads(posted[0][1])["body"])


class TestFailures(PartsCase):
    def test_a_part_that_fails_names_its_error_in_its_own_file_and_the_others_still_run(self):
        real = importlib.import_module
        with unittest.mock.patch.object(cloudpart_full.importlib, "import_module", side_effect=lambda name: real(f"missing_{name}")):
            self.listed(lane("fix-a"))
            self.turn()
        self.assertIn("ModuleNotFoundError", self.file("cloud-full.json")["error"])
        self.assertEqual((self.file("cloud-rules.json")["stop"], self.file("cloud-packages.json")["error"]), ("off", ""))

    def test_a_script_that_never_answers_ends_with_its_time_and_the_others_still_run(self):
        (self.scripts / "during.py").write_text("import time; time.sleep(60)", encoding="utf-8")
        begun = time.monotonic()
        with unittest.mock.patch.object(cloudpart_rules, "SECONDS", 0.5):
            self.listed(lane("fix-a"))
            self.turn()
        self.assertLess(time.monotonic() - begun, 30)
        self.assertIn("timed out", self.file("cloud-rules.json")["error"])
        self.assertEqual(self.packages_error(), "")

    def packages_error(self) -> str:
        return self.file("cloud-packages.json")["error"]


if __name__ == "__main__":
    unittest.main()
