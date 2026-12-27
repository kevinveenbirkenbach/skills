from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from stubs import stub

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "kvb-git-pr-merge" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import merge_round
import merge_routine
import routine_card

CORE = "infinito-nexus/core"
SKILLS = "kvb/skills"
HEAD = "a" * 40
NEXT = "b" * 40
DEPLOY = "ci / 0️⃣ Batch ⭐ / 🐳🌐🛣️🌀𓏛matrix#1"
OTHER = "ci / 1️⃣ Batch / 🐝🧅🛣️🏹𓏛Nextcloud#11"
UNIT = "ci / 🧪 Test unit"
ROLE_FILE = "roles/web-app-matrix/tasks/main.yml"
STAMP = "2026-12-22T21:00:00.1234567Z "
RAN = ["TASK [web-app-matrix : Start the server] ***", "Tuesday 22 December 2026 (0:00:01)", "changed: [localhost]"]
FAILED = ["TASK [web-app-nextcloud : Wait 60 seconds for health] ***", "fatal: [localhost]: FAILED! => ", "    msg: 'port 8080 refused'", "", "##[error]Process completed with exit code 2."]


def text(*lines: str) -> str:
    return "\n".join(f"{STAMP}{line}" for line in lines) + "\n"


def noted(number: int, name: str, conclusion: str | None, notes: int) -> dict:
    """A check run whose job has the same number; conclusion is None while it runs."""
    return {"id": number, "name": name, "status": "completed" if conclusion else "in_progress", "conclusion": conclusion, "url": f"https://github.com/{CORE}/actions/runs/5/job/{number}", "notes": notes, "node": f"N{number}"}


def ended(number: int, name: str, conclusion: str | None) -> dict:
    return noted(number, name, conclusion, 0)


def check(number: int, name: str) -> dict:
    return ended(number, name, "success")


def of_skills(made: dict) -> dict:
    return {**made, "url": made["url"].replace(CORE, SKILLS)}


def posted(login: str, body: str, kind: str) -> dict:
    return {"author": {"__typename": kind, "login": login}, "url": f"https://github.com/{CORE}/pull/7#discussion_r{abs(hash(body)) % 10**6}", "body": body, "createdAt": "2026-12-22T10:00:00Z"}


def said(login: str, body: str) -> dict:
    return posted(login, body, "Bot")


def thread(number: int, *posts: dict) -> dict:
    return {"id": f"T{number}", "isResolved": False, "comments": {"nodes": [{**posts[0], "url": f"https://github.com/{CORE}/pull/7#discussion_r{number}"}, *posts[1:]]}}


def coderabbit(level: str) -> dict:
    return said("coderabbitai", f'<!-- coderabbit-ai-generated:v1 -->\n\n**<picture><img src="https://x/{level}.svg" alt=""></picture> {level}** · **Quick win**\n\n**Close the file.**\n\nIt stays open.')


class RoutineCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.world = {"repos": {}, "refuses": {}}
        self.installed = self.base / "installed" / "merge_routine.py"
        self.installed.parent.mkdir()
        self.installed.touch()
        stub("cloud/routine.py", self.base / "bin" / "gh")
        for module, name, value in ((merge_round, "STEP", 0), (merge_round, "SETTLE", 0), (merge_routine, "INSTALLED", self.installed), (routine_card, "INSTALLED", self.installed)):
            patched = unittest.mock.patch.object(module, name, value)
            patched.start()
            self.addCleanup(patched.stop)

    def repo(self, name: str) -> dict:
        empty = {"pulls": {}, "files": {}, "checks": {}, "logs": {}, "notes": {}, "steps": {}, "alerts": {}, "contents": {}, "runs": [], "issues": [],
                 "trees": {f"roles/{role}": ["tasks/main.yml", "files/playwright/test-login.js"] for role in ("web-app-matrix", "web-app-mastodon")}}
        return self.world["repos"].setdefault(name, empty)

    def put(self, number: int, checks: list[dict], **changed: object) -> dict:
        return self.put_files(number, checks, (ROLE_FILE,), **changed)

    def put_files(self, number: int, checks: list[dict], files: tuple[str, ...], **changed: object) -> dict:
        return self.put_in((CORE, number), checks, files, **changed)

    def put_in(self, place: tuple[str, int], checks: list[dict], files: tuple[str, ...], **changed: object) -> dict:
        """Args:
            place: its repository and number.
            checks: the check runs of its head commit.
            files: its changed files.
            changed: fields that differ from an open pull request of a member whose checks hold it.
        """
        repo, number = place
        nodes = [{"__typename": "CheckRun", "name": item["name"], "status": item["status"].upper(), "conclusion": (item["conclusion"] or "").upper() or None, "detailsUrl": item["url"], "isRequired": item["conclusion"] != "skipped"} for item in checks]
        green = all(item["conclusion"] in ("success", "skipped") for item in checks)
        pull = {
            "title": f"fix: change {number}", "body": "", "author": {"__typename": "User", "login": "kevin"}, "authorAssociation": "MEMBER", "isCrossRepository": False, "reviewDecision": None, "baseRefName": "main", "baseRepository": {"defaultBranchRef": {"name": "main"}},
            "state": "OPEN", "isDraft": False, "headRefOid": HEAD, "additions": 40, "deletions": 3, "changedFiles": len(files), "mergeStateStatus": "CLEAN" if green else "BLOCKED", "baseRef": {"refUpdateRule": None},
            "latestOpinionatedReviews": {"nodes": []}, "threadTotal": {"totalCount": 0}, "commentTotal": {"totalCount": 0}, "reviewTotal": {"totalCount": 0},
            "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS" if green else "PENDING", "contexts": {"nodes": nodes}} if nodes else None}}]},
            "reviewThreads": {"nodes": []}, "comments": {"nodes": []}, "reviews": {"nodes": []}, **changed,
        }
        held = self.repo(repo)
        held["pulls"][str(number)], held["checks"][pull["headRefOid"]] = pull, checks
        held["files"][str(number)] = [{"path": path, "before": None, "moded": False} for path in files]
        return pull

    def proven(self, **changed: object) -> dict:
        return self.proven_at(7, **changed)

    def proven_at(self, number: int, **changed: object) -> dict:
        return self.proven_by(number, (), (ROLE_FILE,), **changed)

    def proven_beside(self, *more: dict, **changed: object) -> dict:
        return self.proven_by(7, more, (ROLE_FILE,), **changed)

    def proven_by(self, number: int, more: tuple[dict, ...], files: tuple[str, ...], **changed: object) -> dict:
        """A pull request whose role ran in job 11 while job 12 still runs."""
        self.repo(CORE)["logs"]["11"] = text(*RAN)
        return self.put_files(number, [check(11, DEPLOY), ended(12, UNIT, None), *more], files, **changed)

    def run_it(self, *argv: str) -> tuple[int, str, str]:
        store = self.base / "world.json"
        store.write_text(json.dumps(self.world), encoding="utf-8")
        env = {"PATH": f"{self.base / 'bin'}:{os.environ['PATH']}", "FAKE_WORLD": str(store), "FAKE_CALLS": str(self.base / "calls"), "AGENTS_COUNCIL_ROOT": str(self.base / "council")}
        out, err = io.StringIO(), io.StringIO()
        with unittest.mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = merge_routine.main(list(argv))
        self.world = json.loads(store.read_text(encoding="utf-8"))
        return code, out.getvalue(), err.getvalue()

    def calls(self) -> list[list[str]]:
        file = self.base / "calls"
        return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] if file.exists() else []

    def writes(self) -> list[list[str]]:
        return [call for call in self.calls() if call[0] != "api"]

    def verdict(self) -> dict:
        return self.verdict_in(CORE)

    def verdict_in(self, repo: str) -> dict:
        code, out, err = self.run_it("look", repo, "--json")
        self.assertEqual((code, err), (0, ""))
        return next(facts for facts in json.loads(out) if facts["number"] == 7)

    def kind(self) -> tuple[str, str]:
        facts = self.verdict()
        return facts["kind"], facts["reason"]


class TestProof(RoutineCase):
    def test_a_role_that_ran_in_a_passed_job_is_proven_with_link_and_line_while_others_run(self):
        self.proven()
        facts = self.verdict()
        self.assertEqual((facts["kind"], facts["running"], facts["risk"]), ("proven", 1, "medium"))
        self.assertEqual(facts["proofs"], [{"job": DEPLOY, "line": "TASK [web-app-matrix : Start the server] → changed: [localhost]", "named": False, "url": f"https://github.com/{CORE}/actions/runs/5/job/11"}])
        self.assertEqual(self.writes(), [])

    def test_a_passed_job_that_never_ran_the_role_is_no_proof(self):
        logs = {
            "another role": ["TASK [web-app-matrix-bridge : Start] ***", "changed: [localhost]"],
            "every task skipped": ["TASK [web-app-matrix : Start] ***", "skipping: [localhost]", "TASK [web-app-nextcloud : Start] ***", "changed: [localhost]"],
            "only the echoed command": ["##[group]Run ansible-playbook", *RAN, "##[endgroup]", "done"],
        }
        for name, lines in logs.items():
            with self.subTest(name=name):
                self.proven()
                self.repo(CORE)["logs"]["11"] = text(*lines)
                (self.base / "council" / "merge-routine" / "kept.json").unlink(missing_ok=True)
                self.assertEqual(self.kind(), ("wait", "unproven"))

    def test_a_job_named_after_another_role_is_not_even_read(self):
        self.repo(CORE)["logs"]["11"] = text(*RAN)
        self.put(7, [check(11, OTHER)], mergeStateStatus="BLOCKED")
        self.assertEqual(self.kind(), ("fix", "unproven"))
        self.assertFalse(any("jobs/11/logs" in word for call in self.calls() for word in call))

    def test_every_changed_file_outside_documentation_needs_its_proof(self):
        self.proven_by(7, (), (ROLE_FILE, "roles/web-app-matrix/README.md"))
        self.assertEqual(self.kind(), ("proven", ""))
        self.proven_by(7, (), (ROLE_FILE, "roles/web-app-mastodon/tasks/main.yml"))
        self.assertEqual(self.kind(), ("wait", "unproven"))

    def test_a_python_test_is_proven_by_its_own_name_and_not_when_it_was_skipped(self):
        file = "tests/unit/test_door.py"
        lines = {"tests/unit/test_door.py ..s..   [ 12%]": "proven", "[gw3] [ 12%] PASSED tests/unit/test_door.py::TestDoor::test_opens": "proven", "tests/unit/test_door.py ss   [ 12%]": "wait",
                 "tests/unit/test_door.py::TestDoor::test_opens SKIPPED": "wait", "9 passed in 3.1s": "wait"}
        for line, kind in lines.items():
            with self.subTest(line=line):
                self.repo(SKILLS)["logs"]["11"] = text(line)
                self.put_in((SKILLS, 7), [of_skills(check(11, UNIT)), of_skills(ended(12, OTHER, None))], (file,))
                (self.base / "council" / "merge-routine" / "kept.json").unlink(missing_ok=True)
                self.assertEqual(self.verdict_in(SKILLS)["kind"], kind)

    def test_a_playwright_spec_needs_the_check_mark_in_the_run_of_its_own_role(self):
        file = "roles/web-app-matrix/files/playwright/test-login.js"
        mine, foreign = "    - /tmp/test-e2e-playwright/web-app-matrix:/e2e", "    - /tmp/test-e2e-playwright/web-app-keycloak:/e2e"
        logs = {(mine, r"  stdout: \n  ✓   3 tests/test-login.js:80:1 › opens"): "proven", (mine, "  -   3 tests/test-login.js:80:1 › opens"): "wait",
                (mine, foreign, "  ✓   3 tests/test-login.js:80:1 › opens"): "wait", (mine, "  ✓   3 tests/test-logout.js:80:1 › opens"): "wait"}
        for lines, kind in logs.items():
            with self.subTest(lines=lines):
                self.repo(CORE)["logs"]["11"] = text(*lines)
                self.put_files(7, [check(11, DEPLOY), ended(12, UNIT, None)], (file,))
                (self.base / "council" / "merge-routine" / "kept.json").unlink(missing_ok=True)
                self.assertEqual(self.kind()[0], kind)

    def test_a_role_without_a_test_of_its_own_ran_silently_and_only_its_author_can_name_a_proof(self):
        for name, tree, body, kind in (("no test", ["tasks/main.yml", "files/python/server.py"], "", ("look", "untested")), ("its own test", ["files/test/test.sh"], "", ("proven", "")),
                                       ("a named proof", [], f"Proof: {DEPLOY} | changed: [localhost]", ("proven", ""))):
            with self.subTest(name=name):
                self.proven(body=body)
                self.repo(CORE)["trees"]["roles/web-app-matrix"] = tree
                self.assertEqual(self.kind(), kind)

    def test_a_role_no_run_deploys_is_named_as_such_and_one_a_run_was_asked_for_is_proven(self):
        for stage, kind in (("pre-alpha", ("fix", "idle")), ("planned", ("fix", "idle")), ("beta", ("fix", "unproven"))):
            with self.subTest(stage=stage):
                self.put(7, [check(11, UNIT)], mergeStateStatus="BLOCKED")
                self.repo(CORE)["contents"]["roles/web-app-matrix/meta/services.yml"] = f"---\nmatrix:\n  cpus: 1\n  lifecycle: {stage}\n"
                facts = self.verdict()
                self.assertEqual((facts["kind"], facts["reason"]), kind)
        self.repo(CORE)["contents"]["roles/web-app-matrix/meta/services.yml"] = "matrix:\n  lifecycle: pre-alpha\n"
        self.proven()
        self.assertEqual(self.kind(), ("proven", ""))

    def test_a_change_that_speaks_of_the_mode_needs_a_job_of_each_mode(self):
        swarm = check(13, "ci / 1️⃣ Batch / 🐝🧅🛣️🏹𓏛matrix#2")
        for name, moded, more, kind in (("compose alone", True, (), "wait"), ("both", True, (swarm,), "proven"), ("no word of the mode", False, (), "proven")):
            with self.subTest(name=name):
                self.proven_beside(*more)
                self.repo(CORE)["logs"]["13"] = text(*RAN)
                self.repo(CORE)["files"]["7"] = [{"path": ROLE_FILE, "before": None, "moded": moded}]
                facts = self.verdict()
                self.assertEqual(facts["kind"], kind)
                self.assertEqual("🐝" in facts["detail"], kind == "wait")

    def test_a_changed_image_needs_both_architectures(self):
        for name, jobs, kind in (("one", ("amd64",), "wait"), ("both", ("amd64", "arm64"), "proven")):
            with self.subTest(name=name):
                self.repo(CORE)["logs"].update({"11": text("🎉 All 5 image(s) built and pushed"), "12": text("🎉 All 5 image(s) built and pushed")})
                self.put_files(7, [*(check(11 + number, f"ci / build / 💿 Images {arch}") for number, arch in enumerate(jobs)), ended(14, UNIT, None)], ("Dockerfile",))
                self.repo(CORE)["files"]["7"][0]["moded"] = True
                self.assertEqual(self.kind()[0], kind)

    def test_a_test_of_the_core_is_proven_by_the_line_of_its_own_suite(self):
        for line, kind in (("✅  test-unit-python  (4m 23s)", "proven"), ("✅  test-unit-php  (2m 01s)", "wait"), ("❌  test-unit-python  (4m 23s)", "wait")):
            with self.subTest(line=line):
                self.repo(CORE)["logs"]["11"] = text(line)
                self.put_files(7, [check(11, UNIT), ended(12, OTHER, None)], ("tests/unit/python/test_door.py",))
                (self.base / "council" / "merge-routine" / "kept.json").unlink(missing_ok=True)
                self.assertEqual(self.kind()[0], kind)

    def test_documentation_alone_is_proven_by_its_lint_and_an_instruction_for_agents_is_none(self):
        for path, lint, kind in (("docs/a.md", "success", "proven"), ("docs/a.md", None, "wait"), ("skills/x/SKILL.md", "success", "wait")):
            with self.subTest(path=path, lint=lint):
                self.put_files(7, [ended(11, "ci / lint / 🧹 Lint", lint), ended(12, UNIT, None)], (path,))
                self.assertEqual(self.kind()[0], kind)

    def test_a_named_proof_counts_only_from_a_member_on_a_passed_job_whose_log_holds_it(self):
        good = f"Text\n\nProof: {UNIT} | 912 doors opened\n"
        cases = {
            "holds": (good, "success", {}, "proven"), "not in the log": (good.replace("912", "913"), "success", {}, "wait"), "red job": (good, "failure", {}, "look"),
            "another job": (good.replace(UNIT, "ci / 🧪 Test"), "success", {}, "wait"), "no text": (f"Proof: {UNIT} | ``", "success", {}, "wait"),
            "a bot quotes foreign text": (good, "success", {"author": {"__typename": "Bot", "login": "dependabot"}, "authorAssociation": "NONE"}, "wait"),
        }
        for name, (body, conclusion, changed, kind) in cases.items():
            with self.subTest(name=name):
                self.repo(CORE)["logs"]["11"] = text("912 doors opened")
                self.put_files(7, [ended(11, UNIT, conclusion), ended(12, OTHER, None)], ("utils/door.py",), body=body, **changed)
                (self.base / "council" / "merge-routine" / "kept.json").unlink(missing_ok=True)
                facts = self.verdict()
                self.assertEqual(facts["kind"], kind)
                self.assertEqual(facts["risk"], "high" if kind == "proven" else "")

    def test_a_new_push_takes_the_proof_away_until_a_job_of_the_new_commit_passes(self):
        self.proven()
        self.assertEqual(self.kind(), ("proven", ""))
        self.put(7, [ended(21, DEPLOY, None)], headRefOid=NEXT)
        self.assertEqual(self.kind(), ("wait", "unproven"))
        self.repo(CORE)["logs"]["21"] = text(*RAN)
        self.put(7, [check(21, DEPLOY), ended(22, UNIT, None)], headRefOid=NEXT)
        self.assertEqual(self.kind(), ("proven", ""))

    def test_a_log_is_downloaded_once_and_a_look_reads_only_so_many(self):
        self.proven()
        self.verdict()
        self.verdict()
        self.assertEqual(sum("jobs/11/logs" in word for call in self.calls() for word in call), 1)
        jobs = [check(100 + number, DEPLOY) for number in range(6)]
        self.repo(CORE)["logs"] = {str(job["id"]): text(*(RAN if job["id"] == 105 else ["nothing"])) for job in jobs}
        self.put(7, [*jobs, ended(12, UNIT, None)])
        self.assertEqual(self.kind(), ("wait", "unread"))
        self.assertEqual(self.kind(), ("proven", ""))


class TestFailures(RoutineCase):
    def test_a_lost_runner_neither_proves_nor_blocks(self):
        cases = {
            "lost": (noted(13, OTHER, "failure", 1), ["The hosted runner lost communication with the server."], 1, "proven", 1),
            "no step failed": (ended(13, OTHER, "failure"), [], 0, "proven", 1),
            "cancelled with others": (noted(13, OTHER, "cancelled", 1), ["The operation was canceled."], 0, "proven", 1),
            "ran too long": (noted(13, OTHER, "cancelled", 1), ["The job has exceeded the maximum execution time of 90m0s"], 0, "look", 0),
            "really failed": (noted(13, OTHER, "failure", 1), ["Process completed with exit code 2."], 1, "look", 0),
        }
        for name, (job, notes, steps, kind, stopped) in cases.items():
            with self.subTest(name=name):
                self.proven_beside(job)
                self.repo(CORE)["notes"]["13"], self.repo(CORE)["steps"]["13"] = notes, steps
                self.repo(CORE)["logs"]["13"] = text("nothing that names a place")
                (self.base / "council" / "merge-routine" / "kept.json").unlink(missing_ok=True)
                facts = self.verdict()
                self.assertEqual((facts["kind"], facts["stopped"]), (kind, stopped))

    def test_a_lost_runner_of_the_changed_role_proves_nothing(self):
        self.put(7, [noted(11, DEPLOY, "failure", 1)])
        self.repo(CORE)["notes"]["11"] = ["The runner has received a shutdown signal."]
        self.repo(CORE)["logs"]["11"] = text(*RAN)
        self.assertEqual(self.kind(), ("fix", "unproven"))

    def test_a_failure_elsewhere_lets_the_proof_stand(self):
        self.proven_beside(ended(13, OTHER, "failure"))
        self.repo(CORE)["logs"]["13"] = text(*FAILED)
        facts = self.verdict()
        self.assertEqual((facts["kind"], [red["cause"] for red in facts["red"]]), ("proven", ["other"]))
        self.assertEqual(facts["red"][0]["error"], "TASK [web-app-nextcloud : Wait 60 seconds for health] msg: 'port 8080 refused'")

    def test_a_failure_in_the_changed_code_keeps_it_off_the_card(self):
        logs = {
            "its role in the failed task": (OTHER, ["TASK [web-app-matrix : Join] ***", "fatal: [localhost]: FAILED! => "]),
            "its role in the message": (OTHER, ["TASK [test-e2e-playwright : Fail] ***", "fatal: [localhost]: FAILED! => ", "    msg: 'failed for roles: [web-app-matrix]'"]),
            "its file in a failed test": (UNIT, [f"FAILED tests/unit/test_names.py::T::test_x - AssertionError: ['{ROLE_FILE}'] != []"]),
            "its browser spec": (OTHER, ["  stdout: \\n  ✘   3 tests/test-login.js:9:1 › opens", *FAILED]),
            "its own job": ("ci / 1️⃣ Batch / 🐝𓏛matrix#0", FAILED),
        }
        for name, (job, lines) in logs.items():
            with self.subTest(name=name):
                self.proven_by(7, (ended(13, job, "failure"),), (ROLE_FILE, "roles/web-app-matrix/files/playwright/test-login.js"))
                self.repo(CORE)["logs"]["13"] = text(*lines)
                (self.base / "council" / "merge-routine" / "kept.json").unlink(missing_ok=True)
                self.assertEqual(self.kind(), ("fix", "own"))

    def test_the_first_failure_names_the_cause_not_the_task_that_passes_it_on(self):
        self.proven_beside(ended(13, OTHER, "failure"))
        self.repo(CORE)["logs"]["13"] = text("  ✘   3 tests/addons/bbb.spec.js:9:1 › opens", *FAILED[:3], "TASK [Fail the play] ***", "fatal: [localhost]: FAILED! => ", "    msg: The deploy failed")
        self.assertEqual(self.verdict()["red"][0]["error"], "TASK [web-app-nextcloud : Wait 60 seconds for health] msg: 'port 8080 refused' (tests/addons/bbb.spec.js)")

    def test_a_task_ansible_ignored_and_what_follows_the_failed_step_are_no_failure(self):
        self.proven_beside(ended(13, OTHER, "failure"))
        ignored = ["TASK [web-app-matrix : Probe] ***", "fatal: [localhost]: FAILED! => ", "    msg: 'no'", "...ignoring"]
        self.repo(CORE)["logs"]["13"] = text(*ignored, *FAILED, "TASK [web-app-matrix : Dump] ***", "fatal: [localhost]: FAILED! => ")
        self.assertEqual(self.kind(), ("proven", ""))

    def test_a_failure_nobody_can_place_goes_to_the_operator(self):
        for name, files, log in (("no place in the log", (ROLE_FILE,), text("it broke")), ("no log any more", (ROLE_FILE,), None), ("a part every job uses", (ROLE_FILE, "group_vars/all.yml"), text(*FAILED))):
            with self.subTest(name=name):
                self.proven_by(7, (ended(13, OTHER, "failure"),), files)
                self.repo(CORE)["logs"]["13"] = log
                (self.base / "council" / "merge-routine" / "kept.json").unlink(missing_ok=True)
                self.assertEqual(self.kind(), ("look", "unclear"))

    def test_a_job_that_only_sums_up_others_is_no_failure_of_its_own(self):
        summary = ended(14, "ci / 🏁 Finish pipeline", "failure")
        self.proven_beside(ended(13, OTHER, "failure"), summary)
        self.repo(CORE)["logs"].update({"13": text(*FAILED), "14": text("Pipeline failed: at least one upstream job failed.")})
        self.assertEqual(self.kind(), ("proven", ""))
        self.proven_beside(summary)
        self.assertEqual(self.kind(), ("look", "unclear"))


class TestOrder(RoutineCase):
    def test_every_check_green_is_ready_and_a_commit_whose_checks_were_all_skipped_is_not(self):
        self.put(7, [check(11, UNIT)])
        self.assertEqual(self.kind(), ("ready", ""))
        self.put(7, [ended(11, UNIT, "skipped")])
        self.assertEqual(self.kind(), ("fix", "unproven"))

    def test_a_fork_a_stranger_and_a_changed_workflow_or_rule_are_listed_even_when_all_is_green(self):
        cases = {
            "fork": ({"isCrossRepository": True}, (ROLE_FILE,)), "stranger": ({"authorAssociation": "CONTRIBUTOR"}, (ROLE_FILE,)), "guard": ({}, (ROLE_FILE, ".github/workflows/ci.yml")),
            "size": ({"commentTotal": {"totalCount": 101}}, (ROLE_FILE,)),
        }
        for reason, (changed, files) in cases.items():
            for conclusion in ("success", None):
                with self.subTest(reason=reason, conclusion=conclusion):
                    self.repo(CORE)["logs"]["11"] = text(*RAN)
                    self.put_files(7, [check(11, DEPLOY), ended(12, UNIT, conclusion)], files, **changed)
                    self.assertEqual(self.kind(), ("look", reason))
        self.put_files(7, [check(11, DEPLOY)], ("skills/kvb-git-pr-merge/proof-rules.json",))
        self.assertEqual(self.kind(), ("look", "guard"))
        self.proven()
        self.repo(CORE)["files"]["7"] = [{"path": ROLE_FILE, "before": ".github/workflows/ci.yml", "moded": False}]
        self.assertEqual(self.kind(), ("look", "guard"))

    def test_a_change_that_needs_more_proofs_than_a_look_can_search_for_goes_to_the_operator(self):
        for count, kind in ((61, ("look", "size")), (60, ("wait", "unproven"))):
            with self.subTest(count=count):
                self.proven_by(7, (), tuple(f"tests/test_{number}.py" for number in range(count)))
                self.assertEqual(self.kind(), kind)

    def test_an_app_installed_in_the_repository_is_no_stranger(self):
        self.proven(author={"__typename": "Bot", "login": "infinito-nexus-updater"}, authorAssociation="NONE")
        self.assertEqual(self.kind(), ("proven", ""))

    def test_a_state_only_github_or_a_reviewer_can_change_comes_before_the_proof(self):
        changes = {"nodes": [{"state": "CHANGES_REQUESTED"}]}
        cases = (("fix", "dirty", {"mergeStateStatus": "DIRTY"}), ("fix", "behind", {"mergeStateStatus": "BEHIND"}), ("wait", "unknown", {"mergeStateStatus": "UNKNOWN"}),
                 ("fix", "changes", {"reviewDecision": "CHANGES_REQUESTED"}), ("fix", "changes", {"latestOpinionatedReviews": changes}), ("look", "review", {"reviewDecision": "REVIEW_REQUIRED"}))
        for kind, reason, changed in cases:
            with self.subTest(changed=changed):
                self.proven(**changed)
                self.assertEqual(self.kind(), (kind, reason))

    def test_a_missing_review_is_asked_for_once_the_change_is_proven_and_never_ticked(self):
        self.proven(reviewDecision="REVIEW_REQUIRED")
        facts = self.verdict()
        self.assertEqual((facts["kind"], facts["reason"], len(facts["proofs"])), ("look", "review", 1))
        self.repo(CORE)["logs"]["11"] = text("nothing")
        (self.base / "council" / "merge-routine" / "kept.json").unlink()
        self.assertEqual(self.kind(), ("wait", "unproven"))

    def test_one_pull_request_github_does_not_answer_about_does_not_stop_the_look(self):
        self.proven_at(7)
        self.proven_at(8)
        del self.repo(CORE)["files"]["8"]
        code, out, err = self.run_it("look", CORE)
        self.assertEqual(code, 0)
        self.assertIn(f"{CORE}#7\tproven", out)
        self.assertIn(f"{CORE}#8\twait\tGitHub does not answer", out)
        self.assertIn(f"{CORE}#8", err)


class TestComments(RoutineCase):
    def test_an_open_major_comment_blocks_and_a_minor_one_does_not(self):
        cases = {
            "Critical": (coderabbit("Critical"), "fix"), "Major": (coderabbit("Major"), "fix"), "Minor": (coderabbit("Minor"), "proven"), "Trivial": (coderabbit("Trivial"), "proven"), "Info": (coderabbit("Info"), "proven"),
            "old Major": (said("coderabbitai", "_⚠️ Potential issue_ | _🟠 Major_\n\n**Close it.**"), "fix"), "old Minor": (said("coderabbitai", "_🟡 Minor_\n\n**Close it.** This is no 🟠 Major."), "proven"),
            "no weight": (said("coderabbitai", "Please close the file."), "fix"), "a tool without weights": (said("github-code-quality", "## Statement has no effect"), "fix"),
            "a tool with weights": (said("quality", "**Severity:** low\n\nClose it."), "proven"), "a tool with a bad one": (said("quality", "Severity: medium\n\nClose it."), "fix"),
            "a person": (posted("alice", "Severity: low\n\nPlease close it.", "User"), "fix"),
        }
        for name, (post, kind) in cases.items():
            with self.subTest(name=name):
                self.proven(reviewThreads={"nodes": [thread(1, post)]})
                facts = self.verdict()
                self.assertEqual(facts["kind"], kind)
                self.assertEqual(facts["minor"], 1 if kind == "proven" else 0)

    def test_a_comment_of_a_person_blocks_whatever_severity_it_names(self):
        for kind, expected in (("User", "fix"), ("Bot", "proven")):
            with self.subTest(kind=kind):
                self.proven(comments={"nodes": [posted("quality", "Severity: low\n\nClose it.", kind)]})
                self.assertEqual(self.kind()[0], expected)

    def test_a_minor_thread_a_person_joined_blocks_and_the_authors_answer_does_not(self):
        for login, kind in (("alice", "fix"), ("kevin", "proven")):
            with self.subTest(login=login):
                self.proven(reviewThreads={"nodes": [thread(1, coderabbit("Minor"), posted(login, "I see it too", "User"))]})
                self.assertEqual(self.kind()[0], kind)

    def test_code_scanning_weighs_what_its_alert_says(self):
        link = f"## CodeQL / Rule\n\n[Show more details](https://github.com/{CORE}/security/code-scanning/5)"
        for level, severity, kind in (("high", "warning", "fix"), (None, "error", "fix"), (None, "warning", "proven"), ("low", "error", "proven")):
            with self.subTest(level=level, severity=severity):
                self.proven(reviewThreads={"nodes": [thread(1, said("github-advanced-security", link))]})
                self.repo(CORE)["alerts"]["5"] = {"level": level, "severity": severity}
                self.assertEqual(self.kind()[0], kind)
        self.repo(CORE)["alerts"].clear()
        self.assertEqual(self.kind(), ("fix", "comment"))

    def test_a_review_body_weighs_what_it_adds_to_its_inline_findings(self):
        inline = '#### Inline Comments\n\n<img alt="Major" src="x"> · 1\n'
        cases = {"only inline": (f"## Review comments\n\n{inline}\n---\n\nmore", "proven"), "a minor finding beside": (f"#### Architecture Findings\n\n<!-- severity:minor -->\n\n{inline}", "proven"),
                 "a major finding beside": (f"#### Architecture Findings\n\n<!-- severity:major -->\n\n{inline}", "fix"), "nothing known": ("I looked at it.", "fix")}
        for name, (body, kind) in cases.items():
            with self.subTest(name=name):
                self.proven(reviews={"nodes": [{**said("coderabbitai", body), "submittedAt": "2026-12-22T10:00:00Z"}]})
                self.assertEqual(self.kind()[0], kind)

    def test_the_summary_of_a_review_tool_asks_nothing_and_a_stranger_cannot_fake_one(self):
        body = "<!-- This is an auto-generated comment: summarize by coderabbit.ai -->\n\n## Walkthrough"
        for login, kind in (("coderabbitai", "proven"), ("someapp", "fix")):
            with self.subTest(login=login):
                self.proven(comments={"nodes": [said(login, body)]})
                self.assertEqual(self.kind()[0], kind)


if __name__ == "__main__":
    unittest.main()
