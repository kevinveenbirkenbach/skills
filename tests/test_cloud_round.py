from __future__ import annotations

import hashlib
import json
import os
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from stubs import stub

REPO_ROOT = Path(__file__).resolve().parents[1]
DOOR = Path(".local/state/agents-council/github")
ROUND = REPO_ROOT / "skills" / "kvb-org-parallel" / "scripts" / "cloud_round.py"
LIMIT = 6144
PATIENCE = 45
TOKEN = "ghp_" + "aB3dE5gH7jK9" * 3
TRICKY = "Keep \"$HOME\", 'quotes', `ticks` and $(touch pwned) literal.\nSecond line."
CONFIG = {"numStartups": 7, "projects": {"/work/é": {"hasTrustDialogAccepted": True, "history": []}}, "theme": "dark"}


def gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


class CloudRoundCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.folder = self.home / "round"
        self.folder.mkdir()
        self.config = self.home / ".claude.json"
        self.config.write_text(json.dumps(CONFIG), encoding="utf-8")
        self.config.chmod(0o600)
        self.claude = stub("cloud/claude.py", self.home / "bin" / "claude")
        stub("cloud/git.py", self.home / "bin" / "git")
        stub("cloud/visibility.py", self.home / "bin" / "gh")
        self.calls = self.home / "calls.jsonl"
        self.keep("cloud-step.json", {"v": 1, "step": "all"})
        self.keep("cloud-agents.json", {"version": 1, "checked": time.time(), "lanes": [], "over": {}})

    def keep(self, name: str, data: dict) -> None:
        """Writes one file of the host-only root the door reads."""
        file = self.home / DOOR / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(data), encoding="utf-8")

    def lines(self, held: object) -> None:
        (self.home / DOOR.parent / "agent-settings.json").write_text(json.dumps(held), encoding="utf-8")

    def lane(self, topic: str, text: str, **fields: str) -> dict[str, str]:
        """Args:
            fields: what differs from a lane of o/r on main.

        Returns:
            The lane, its brief written and pinned.
        """
        brief = self.folder / f"{topic}.txt"
        brief.write_text(f"Branch feature/{topic} from main.\n{text}\n", encoding="utf-8")
        pin = hashlib.sha256(brief.read_bytes()).hexdigest()
        return {"topic": topic, "branch": f"feature/{topic}", "repository": "o/r", "base": "main", "model": "opus", "effort": "xhigh", "sha256": pin, **fields}

    def command(self, lanes: list[dict], account: str, seconds: float) -> dict:
        """Returns:
            The arguments of subprocess.run for one round of lanes.
        """
        plan = self.home / "round.json"
        plan.write_text(json.dumps({"folder": str(self.folder), "account": account, "lanes": lanes}), encoding="utf-8")
        env = {"PATH": f"{self.home / 'bin'}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.home), "FAKE_CLOUD_CALLS": str(self.calls), "FAKE_TOKEN": TOKEN}
        argv = [sys.executable, str(ROUND), str(plan), "--claude", str(self.claude), "--seconds", str(seconds)]
        return {"args": argv, "env": env, "cwd": self.home, "text": True, "stdin": subprocess.DEVNULL}

    def start(self, *lanes: dict) -> subprocess.CompletedProcess:
        return self.start_as("account-1", PATIENCE, *lanes)

    def start_as(self, account: str, seconds: float, *lanes: dict) -> subprocess.CompletedProcess:
        return subprocess.run(**self.command(list(lanes), account, seconds), capture_output=True, check=False, timeout=PATIENCE)

    def recorded(self, program: str) -> list[dict]:
        said = [json.loads(line) for line in self.calls.read_text(encoding="utf-8").splitlines()] if self.calls.exists() else []
        return [call for call in said if call["program"] == program]

    def log(self, topic: str) -> str:
        return (self.folder / "logs" / f"{topic}.log").read_text(encoding="utf-8")

    def wait_for(self, met) -> None:
        until = time.monotonic() + PATIENCE
        while not met():
            self.assertLess(time.monotonic(), until, "nothing happened")
            time.sleep(0.05)

    def assert_clean(self):
        self.assertEqual(list((self.home / ".cache").glob("*")), [])
        self.assertEqual(json.loads(self.config.read_text(encoding="utf-8")), CONFIG)
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o600)
        self.assertFalse((self.home / ".claude.json.lock").exists())
        self.assertEqual([call["pid"] for call in self.recorded("claude") if not gone(call["pid"])], [])


class TestStart(CloudRoundCase):
    def test_each_lane_starts_from_a_trusted_clone_of_its_base_and_nothing_stays_behind(self):
        first = self.lane("fix-a", TRICKY)
        second = self.lane("fix-b", "x" * (LIMIT - len("Branch feature/fix-b from main.\n\n")), base="release/v1", model="fable")
        self.assertEqual((self.folder / "fix-b.txt").stat().st_size, LIMIT)
        done = self.start(first, second)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout.splitlines(), ["lane feature/fix-a: https://claude.ai/code/session_start0000", "lane feature/fix-b: https://claude.ai/code/session_start0001"])
        calls = self.recorded("claude")
        self.assertEqual([call["options"]["--cloud"] for call in calls], [(self.folder / f"{topic}.txt").read_text(encoding="utf-8").rstrip("\n") for topic in ("fix-a", "fix-b")])
        self.assertEqual([call["origin"] for call in calls], ["git@github.com:o/r.git main", "git@github.com:o/r.git release/v1"])
        self.assertEqual([(call["options"]["--model"], call["options"]["--effort"]) for call in calls], [("opus", "xhigh"), ("fable", "xhigh")])
        self.assertFalse((self.home / "pwned").exists())
        self.assertRegex(self.log("fix-a"), r'^Script started on \S+ \S+ \[ACCOUNT="account-1" MODEL="opus" EFFORT="xhigh"\]')
        self.assert_clean()

    def test_a_lane_takes_from_the_signed_line_of_the_cloud_agents_only_what_it_leaves_out(self):
        bare, own = self.lane("fix-a", "one"), self.lane("fix-b", "two", effort="low")
        for name in ("model", "effort"):
            del bare[name]
        del own["model"]
        self.lines({"agent": {}, "hub": {"all": {"model": "opus"}}, "cloud": {"all": {"model": "fable", "effort": "max"}}})
        done = self.start(bare, own)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual([(call["options"]["--model"], call["options"]["--effort"]) for call in self.recorded("claude")], [("fable", "max"), ("fable", "low")])

    def test_a_lane_without_model_starts_nothing_while_no_line_names_one_or_the_file_is_broken(self):
        lane = self.lane("fix-a", "one")
        del lane["model"]
        for held, words in ((None, "names no model, and neither does the line"), ({"agent": {}, "hub": {}, "cloud": {"all": {"effort": "max"}}}, "names no model, and neither does the line"), ([], "agent-settings.json cannot be read")):
            with self.subTest(held=held):
                if held is not None:
                    self.lines(held)
                done = self.start(lane)
                self.assertEqual((done.returncode, self.recorded("claude")), (2, []))
                self.assertIn(words, done.stderr)

    def test_the_same_row_again_starts_only_what_has_no_session(self):
        first = self.lane("fix-a", "one")
        self.assertEqual(self.start(first).returncode, 0)
        done = self.start(first, self.lane("fix-b", "two"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("session_start0000, started before", done.stdout)
        self.assertEqual(len(self.recorded("claude")), 2)

    def test_an_entry_for_packages_that_means_nothing_stops_the_start_and_is_named(self):
        shared = self.home / ".local/state/agents-shared/routing.json"
        shared.parent.mkdir(parents=True, exist_ok=True)
        for held, words in (({"general": {"colour": "blue"}}, "routing.cloud.packages.general.colour is no setting"), ({"orders": {"fix-a": {"answers": 7}}}, "routing.cloud.packages.orders.fix-a.answers must be")):
            shared.write_text(json.dumps({"cloud": {"packages": held}}), encoding="utf-8")
            done = self.start(self.lane("fix-a", "one"))
            with self.subTest(held=held):
                self.assertEqual((done.returncode, done.stdout, self.recorded("claude")), (2, "", []))
                self.assertIn(words, done.stderr)
        shared.write_text(json.dumps({"cloud": {"packages": {"orders": {"fix-a": {"answers": 1}}}}}), encoding="utf-8")
        self.assertEqual(self.start(self.lane("fix-a", "one")).returncode, 0)

    def test_an_address_of_another_page_is_no_session_and_the_same_row_tries_again(self):
        lane = self.lane("setup", "ENDS Set up first: https://claude.ai/code/onboarding?step=github")
        for tries in (1, 2):
            done = self.start(lane)
            self.assertEqual((done.returncode, done.stdout, len(self.recorded("claude"))), (1, "", tries))

    def test_the_program_is_found_by_its_path_or_its_name_and_a_missing_one_refused_before_any_start(self):
        for named in ("nowhere", "bin/nowhere", str(self.config)):
            with self.subTest(named=named):
                self.claude = named
                done = self.start(self.lane("fix-a", "one"))
                self.assertEqual((done.returncode, done.stdout, self.calls.exists()), (2, "", False))
                self.assertIn(f"{named} is no program", done.stderr)
        for named in ("bin/claude", "claude"):
            with self.subTest(named=named):
                self.claude = named
                done = self.start(self.lane(named.replace("/", "-"), "one"))
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_second_run_of_a_round_beside_the_first_is_refused_and_starts_nothing(self):
        lane = self.lane("fix-a", "SILENT")
        with subprocess.Popen(**self.command([lane], "account-1", PATIENCE), stdout=subprocess.PIPE, stderr=subprocess.PIPE) as running:
            self.addCleanup(running.kill)
            self.wait_for(lambda: self.recorded("claude"))
            second = self.start_as("account-1", 1, lane)
            running.send_signal(signal.SIGTERM)
            running.communicate(timeout=PATIENCE)
        self.assertEqual((second.returncode, second.stdout, len(self.recorded("claude"))), (2, "", 1))
        self.assertIn("another run of this round is still going", second.stderr)
        self.assert_clean()

    def test_it_waits_while_another_program_writes_the_configuration(self):
        lock = self.home / ".claude.json.lock"
        lock.mkdir()
        with subprocess.Popen(**self.command([self.lane("fix-a", "one")], "account-1", PATIENCE), stdout=subprocess.PIPE, stderr=subprocess.PIPE) as running:
            self.addCleanup(running.kill)
            self.wait_for(lambda: self.recorded("git"))
            self.assertEqual(json.loads(self.config.read_text(encoding="utf-8")), CONFIG)
            lock.rmdir()
            _, said = running.communicate(timeout=PATIENCE)
        self.assertEqual((running.returncode, said), (0, ""))
        self.assert_clean()

    def test_a_stopped_row_ends_its_session_and_cleans_up(self):
        with subprocess.Popen(**self.command([self.lane("fix-a", "SILENT")], "account-1", PATIENCE), stdout=subprocess.PIPE, stderr=subprocess.PIPE) as running:
            self.addCleanup(running.kill)
            self.wait_for(lambda: self.recorded("claude"))
            running.send_signal(signal.SIGTERM)
            running.communicate(timeout=PATIENCE)
        self.assertEqual(running.returncode, 128 + signal.SIGTERM)
        self.assert_clean()


class TestReasons(CloudRoundCase):
    def test_the_upload_question_ends_the_start_and_holds_back_only_its_repository(self):
        done = self.start(self.lane("fix-a", "ASK Upload this repository to Anthropic?"), self.lane("fix-b", "two"), self.lane("fix-c", "three", repository="o/other"))
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stdout.splitlines(), ["lane feature/fix-c: https://claude.ai/code/session_start0001"])
        first, second = done.stderr.splitlines()
        self.assertIn("lane feature/fix-a: not started: GitHub is not connected to this Claude account, or the Claude GitHub App is not installed on o/r", first)
        self.assertEqual(second, "lane feature/fix-b: not started, o/r fails since lane feature/fix-a; run the round again once that is settled")
        self.assertFalse((self.folder / "logs" / "fix-b.log").exists())
        self.assertIn("\nfailed: GitHub is not connected", self.log("fix-a"))
        self.assertIn("checkGithubAppInstalled: <hidden> of <hidden> said no", self.log("fix-a"))
        self.assertNotIn(TOKEN, self.log("fix-a"))
        self.assertNotIn("theme loaded", self.log("fix-a"))
        self.assert_clean()

    def test_no_lane_starts_in_a_clone_that_brings_its_own_settings_folder(self):
        done = self.start(self.lane("fix-a", "one", base="linked"), self.lane("fix-b", "two", base="linked", repository="o/other"))
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        for repository in ("o/r", "o/other"):
            self.assertIn(f"{repository} linked keeps .claude as a file or a link, so its clone is not trusted", done.stderr)
        self.assertEqual(self.recorded("claude"), [])
        self.assert_clean()

    def test_a_settings_folder_made_in_a_clone_since_refuses_no_later_lane(self):
        self.claude = stub("cloud/makes-settings.sh", self.home / "bin" / "making")
        done = self.start(self.lane("fix-a", "one"), self.lane("fix-b", "two"))
        self.assertEqual((done.returncode, done.stderr, len(done.stdout.splitlines()), len(self.recorded("git"))), (0, "", 2, 1))
        self.assert_clean()

    def test_every_other_cause_is_named_too(self):
        cases = {
            "Claude does not trust the clone of o/r": (self.lane("trust", "ASK Trust this folder?"), PATIENCE),
            "o/r has no branch main on GitHub": (self.lane("branch", "ASK Branch main is not on GitHub"), PATIENCE),
            "o/r gone was not cloned: fatal: Remote branch gone": (self.lane("clone", "one", base="gone"), PATIENCE),
            "no session address within 1 s": (self.lane("silent", "SILENT"), 1),
            "claude ended without a session address: Error: not logged in <hidden>": (self.lane("ends", "ENDS not logged in"), PATIENCE),
            "claude ended without a session address, it printed nothing": (self.lane("mute", "ENDS"), PATIENCE),
        }
        for reason, (lane, seconds) in cases.items():
            with self.subTest(reason=reason):
                done = self.start_as("account-1", seconds, lane)
                self.assertEqual((done.returncode, done.stdout), (1, ""))
                self.assertIn(reason, done.stderr)
                self.assertNotIn(TOKEN, done.stderr)
                self.assertIn(f"failed: {reason}", self.log(lane["topic"]))
                self.assert_clean()


class TestGuards(CloudRoundCase):
    def test_each_guard_refuses_before_any_lane_starts(self):
        good = self.lane("good", "fine")
        cases = {
            "is not the pinned brief": lambda: self.lane("fix-b", "two", sha256=hashlib.sha256(b"other").hexdigest()),
            "over 6144": lambda: self.lane("fix-b", "x" * LIMIT),
            "two lanes share a topic": lambda: good,
            "leaks.py exit 1": lambda: self.lane("fix-b", f'TOKEN = "{TOKEN}Zq4"'),
            "'abc' is no sha256": lambda: self.lane("fix-b", "two", sha256="abc"),
            "'-x' is no topic": lambda: {**self.lane("fix-b", "two"), "topic": "-x"},
            "'a/b' is no topic": lambda: {**self.lane("fix-b", "two"), "topic": "a/b"},
            "'x.lock' is no topic": lambda: {**self.lane("fix-b", "two"), "topic": "x.lock"},
            "'--upload-pack=x' is no base": lambda: self.lane("fix-b", "two", base="--upload-pack=x"),
            "'o' is no repository": lambda: self.lane("fix-b", "two", repository="o"),
            "'all' is no effort": lambda: self.lane("fix-b", "two", effort="all"),
            "a lane holds exactly": lambda: {"topic": "fix-b"},
        }
        for message, bad in cases.items():
            with self.subTest(message=message):
                done = self.start(good, bad())
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertIn(message, done.stderr)
                self.assertFalse(self.calls.exists())

    def test_a_brief_silent_on_its_branch_or_that_reads_as_an_option_is_refused(self):
        lane = self.lane("fix-a", "one")
        brief = self.folder / "fix-a.txt"
        for message, text in {"has no line that begins: Branch feature/fix-a": "Push somewhere, not feature/fix-a.\n", "starts with -": "--resume\nBranch feature/fix-a\n"}.items():
            with self.subTest(message=message):
                brief.write_text(text, encoding="utf-8")
                done = self.start({**lane, "sha256": hashlib.sha256(brief.read_bytes()).hexdigest()})
                self.assertEqual((done.returncode, self.calls.exists()), (2, False))
                self.assertIn(message, done.stderr)

    def test_a_task_on_sonnet_starts_only_with_the_agent_on_opus_that_checked_it(self):
        texts = {"one": False, "Checked by: ": False, "Checked by: EOC": False, "Checked by: EOC on sonnet": False, "Checked by: on opus": False, "Checked by: EOC on sonnet, not on opus": False, "Checked by: EOC on opus\nChecked by: Ada on opus": False,
                 "> Checked by: EOC on opus": False, "Checked by: EOC on opus": True, "Checked by: Main 2.0 on claude-opus-5-6": True}
        for number, (text, starts) in enumerate(texts.items()):
            for model in ("sonnet", "claude-sonnet-5-6"):
                with self.subTest(text=text, model=model):
                    done = self.start(self.lane(f"task-{number}-{len(model)}", text, model=model))
                    self.assertEqual(done.returncode, 0 if starts else 2, done.stderr)
                    self.assertEqual("Checked by: <agent> on opus" in done.stderr, not starts)
        self.assertEqual(len(self.recorded("claude")), 4)
        self.assertTrue(all("Checked by: " in call["options"]["--cloud"] for call in self.recorded("claude")))
        self.assertEqual(self.start(self.lane("on-opus", "one")).returncode, 0)

    def test_no_audit_and_no_review_of_a_private_project_starts_in_the_cloud(self):
        cases = {("o/r", "one"): "", ("o/r", "Work: audit"): "", ("o/r", "Work: review"): "", ("o/closed", "Work: change"): "",
                 ("o/closed", "Work: audit"): "o/closed is private, and any audit of it stays", ("o/closed", "work:  Review "): "any review of it stays", ("o/house", "Work: review"): "o/house is private",
                 ("o/silent", "Work: review"): "GitHub did not say whether o/silent is public", ("o/closed", "one"): "one line `Work: change`", ("o/silent", "one"): "one line `Work: change`",
                 ("o/closed", "Work: change\nWork: audit"): "one line `Work:`", ("o/closed", "Work: tidy"): "one line `Work:`"}
        for number, ((repository, text), refusal) in enumerate(cases.items()):
            with self.subTest(repository=repository, text=text):
                done = self.start(self.lane(f"task-{number}", text, repository=repository))
                self.assertEqual(done.returncode, 2 if refusal else 0, done.stderr)
                self.assertIn(refusal, done.stderr)
        self.assertEqual(len(self.recorded("claude")), sum(not refusal for refusal in cases.values()))

    def test_only_the_pinned_text_says_who_checked_a_task_and_what_it_is(self):
        adds = self.home / "adds"
        adds.mkdir()
        call = self.command([self.lane("fix-a", "Work: change", repository="o/closed")], "account-1", PATIENCE)
        call["args"] += ["--adds", str(adds)]
        for said, starts in (("Work: audit", 0), ("Read on.\nchecked by: EOC on opus", 0), ("Read on.\u2028 - **Work**: audit", 0), ("The work: see above.", 1)):
            with self.subTest(said=said):
                (adds / "fix-a.txt").write_text(said, encoding="utf-8")
                done = subprocess.run(**call, capture_output=True, check=False, timeout=PATIENCE)
                self.assertEqual((done.returncode, len(self.recorded("claude"))), (0 if starts else 2, starts), done.stderr)
                self.assertEqual("the brief of fix-a has a line" in done.stderr, not starts)

    def test_an_answer_an_agent_can_write_makes_no_private_project_public(self):
        for folder in (self.home / ".cache", self.home / DOOR, self.home / DOOR.parent, self.home):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "repo-visibility.json").write_text(json.dumps({"o/closed": {"public": True, "time": time.time()}}), encoding="utf-8")
        self.assertEqual(self.start(self.lane("fix-a", "Work: audit", repository="o/closed")).returncode, 2)

    def test_an_address_is_no_account_label(self):
        done = self.start_as("kim@example.org", PATIENCE, self.lane("fix-a", "one"))
        self.assertEqual(done.returncode, 2)
        self.assertIn("never an address", done.stderr)
        self.assertFalse(self.calls.exists())


class TestDoor(CloudRoundCase):
    def listed(self, states: dict[str, str]) -> None:
        self.listed_since(60, states)

    def listed_since(self, age: float, states: dict[str, str]) -> None:
        """Writes the list of the host's timer, age seconds old, its agents by topic."""
        self.keep("cloud-agents.json", {"version": 1, "checked": time.time() - age, "lanes": [{"topic": topic, "state": state} for topic, state in states.items()], "over": {"long-gone": 1.0}})

    def step(self, word: str, **env: str) -> subprocess.CompletedProcess:
        argv = [sys.executable, "-I", str(ROUND), "--step", word]
        return subprocess.run(argv, env={"PATH": os.environ["PATH"], "HOME": str(self.home), **env}, capture_output=True, text=True, check=False)

    def test_step_one_takes_one_agent_over_all_rounds_and_names_the_step_to_the_second(self):
        self.listed({"old": "merged"})
        self.assertEqual(self.step("one").returncode, 0)
        first, second = self.lane("fix-a", "one"), self.lane("fix-b", "two")
        done = self.start(first, second)
        self.assertEqual((done.returncode, len(done.stdout.splitlines()), len(self.recorded("claude"))), (1, 1, 1))
        self.assertIn("lane feature/fix-b: not started: the opening is at step one, which allows 1, and 1 open already", done.stderr)
        self.assertFalse((self.folder / "logs" / "fix-b.log").exists())
        self.listed_since(-600, {"fix-a": "done"})
        self.assertEqual(self.start(first, second).returncode, 0)

    def test_step_five_refuses_the_sixth_and_all_the_twenty_sixth(self):
        states = {"a": "working", "b": "quiet", "c": "needs you", "d": "stopped", "e": "start failed", "f": "closed", "g": "done"}
        lanes = [self.lane("fix-a", "one"), self.lane("fix-b", "two")]
        self.listed(states)
        self.step("five")
        done = self.start(*lanes)
        self.assertEqual((done.returncode, len(self.recorded("claude"))), (1, 1))
        self.assertIn("step five, which allows 5, and 5 open already", done.stderr)
        self.step("all")
        limit = self.home / DOOR / "cloud-limit.json"
        for started, text in enumerate((None, "", "[]", '{"limit": 25}', '{"limit": 25, "places": NaN, "at": 1}', '{"limit": 25, "places": "x", "at": 1}', '{"limit": 25, "places": 25, "at": 1}'), 1):
            with self.subTest(limit=text):
                limit.unlink(missing_ok=True)
                if text is not None:
                    limit.write_text(text, encoding="utf-8")
                next_one = self.lane(f"fix-c{started}", "three")
                self.listed({f"n{number}": "working" for number in range(25 - started)})
                self.assertIn("and 25 open already", self.start(next_one).stderr)
                self.listed({f"n{number}": "working" for number in range(24 - started)})
                self.assertEqual(self.start(next_one).returncode, 0)

    def test_a_missing_or_broken_step_counts_as_one_and_an_unknown_number_of_agents_keeps_the_door_shut(self):
        lane = self.lane("fix-a", "one")
        step = self.home / DOOR / "cloud-step.json"
        for text in (None, "", "[]", '{"step": "none"}', '{"step": ["all"]}', '{"step": null}'):
            with self.subTest(text=text):
                step.unlink(missing_ok=True)
                if text is not None:
                    step.write_text(text, encoding="utf-8")
                self.listed({"a": "working"})
                self.assertIn("step one, which allows 1", self.start(lane).stderr)
                (self.home / DOOR / "cloud-agents.json").unlink()
                self.assertIn("does not say how many agents are open", self.start(lane).stderr)
        self.assertEqual(self.recorded("claude"), [])

    def test_a_start_that_failed_gives_its_place_back_and_one_the_list_does_not_know_yet_keeps_it(self):
        self.listed({})
        self.step("one")
        self.assertEqual(self.start(self.lane("fix-a", "ENDS")).returncode, 1)
        self.assertEqual(self.start(self.lane("fix-b", "two")).returncode, 0)
        self.listed_since(-60, {})
        self.assertIn("1 open already", self.start(self.lane("fix-c", "three")).stderr)
        self.listed_since(-600, {"fix-b": "merged"})
        self.assertEqual(self.start(self.lane("fix-c", "three")).returncode, 0)

    def test_a_lane_the_list_saw_while_it_started_keeps_its_place(self):
        self.listed({})
        self.step("one")
        self.assertEqual(self.start(self.lane("fix-a", "one")).returncode, 0)
        self.listed_since(-60, {"fix-a": "start failed"})
        self.assertIn("1 open already", self.start(self.lane("fix-b", "two")).stderr)
        self.listed_since(-600, {"fix-a": "start failed"})
        self.assertEqual(self.start(self.lane("fix-b", "two")).returncode, 0)

    def test_nothing_starts_while_the_stop_is_on_or_cannot_be_read(self):
        lane = self.lane("fix-a", "one")
        for rules, words in (({"stop": "on"}, "the emergency stop is on"), ({"stop": "partly"}, "the emergency stop is partly"), ({"error": "x"}, "does not say whether")):
            with self.subTest(rules=rules):
                self.keep("cloud-rules.json", rules)
                done = self.start(lane)
                self.assertEqual((done.returncode, done.stdout), (1, ""))
                self.assertIn(words, done.stderr)
        self.assertEqual(self.recorded("claude"), [])
        self.keep("cloud-rules.json", {"stop": "off"})
        self.assertEqual(self.start(lane).returncode, 0)

    def test_an_agent_cannot_change_the_step(self):
        self.step("one")
        for marker in ("CLAUDECODE", "SANDBOX_RUNTIME"):
            with self.subTest(marker=marker):
                done = self.step("all", **{marker: "1"})
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertIn("only a row of the operator", done.stderr)
        self.assertEqual(json.loads((self.home / DOOR / "cloud-step.json").read_text(encoding="utf-8"))["step"], "one")
        self.assertEqual(self.step("seven").returncode, 2)


if __name__ == "__main__":
    unittest.main()
