from __future__ import annotations

import fcntl
import io
import json
import re
import sys
import tempfile
import threading
import unittest
import unittest.mock
from contextlib import redirect_stdout
from pathlib import Path
from subprocess import CompletedProcess

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "kvb-org-parallel" / "scripts"))

import cloud_rules
import rulesets

OWNER, NUMBER, CLOUD = "boss", 7, "robots"
ONLY = [{"actor_id": NUMBER, "actor_type": "User", "bypass_mode": "exempt"}]


def place(private: bool, *acts: tuple[str, str, str]) -> dict:
    """Args:
        private: whether only members see it.
        acts: branch, account and kind of each change of the last three months.
    """
    return {"private": private, "acts": list(acts), "sets": {}, "member": "read", "checks": [], "own": [], "invited": [], "why": "", "twist": {}, "hidden": False, "expired": False}


class GitHub:
    """Stand in for gh: repositories with their rule sets in memory; every request that writes is noted."""

    def __init__(self, **places: dict) -> None:
        self.places = {f"o/{name}": found for name, found in places.items()}
        self.users = {CLOUD}
        self.writes: list[tuple[str, str]] = []

    def __call__(self, argv: list[str], **kwargs) -> CompletedProcess:
        method, path = argv[argv.index("--method") + 1], argv[argv.index("--method") + 2]
        body = json.loads(kwargs["input"]) if "--input" in argv else None
        if method != "GET":
            self.writes.append((method, path))
        code, answer = self.answer(method, path, body)
        if code:
            return CompletedProcess(argv, 1, json.dumps({"message": answer}), f"gh: {answer}\n")
        return CompletedProcess(argv, 0, json.dumps([answer] if "--slurp" in argv else answer), "")

    def answer(self, method: str, path: str, body: dict | None) -> tuple[int, object]:
        if path.startswith("users/"):
            return (0, {}) if path.removeprefix("users/") in self.users else (1, "Not Found (HTTP 404)")
        name, rest = re.fullmatch(r"repos/(o/\w+)/?(.*)", path).groups()
        found = self.places[name]
        if found["why"]:
            return 1, found["why"]
        if rest.startswith("rulesets"):
            return self.rules(found, method, rest, body)
        if rest.startswith(("collaborators", "invitations")):
            return 0, self.people(found, method, rest)
        return 0, self.facts(found, rest)

    def people(self, found: dict, method: str, rest: str) -> object:
        if rest.startswith("invitations"):
            return [{"invitee": {"login": login}, "expired": found["expired"]} for login in found["invited"]]
        if method == "PUT":
            found["invited"].append(rest.split("/")[1])
        return {"permission": "write" if found["member"] == "maintain" else found["member"], "role_name": found["member"]}

    def facts(self, found: dict, rest: str) -> object:
        if rest == "branches/main":
            return {"protection": {"required_status_checks": {"enforcement_level": "everyone", "checks": found["checks"]}} if found["checks"] else {}}
        if rest.startswith("rules/branches/main"):
            return found["own"]
        if rest.startswith("activity"):
            wanted = re.search(r"activity_type=(\w+)", rest)[1]
            return [{"actor": {"login": who}, "activity_type": kind, "ref": ref} for ref, who, kind in found["acts"] if kind == wanted]
        return {"default_branch": "main", "private": found["private"]}

    def rules(self, found: dict, method: str, rest: str, body: dict | None) -> tuple[int, object]:
        number = re.match(r"rulesets/(\d+)", rest)
        if method == "GET" and not number:
            return 0, [{"id": key, "name": value["name"]} for key, value in found["sets"].items()]
        key = int(number[1]) if number else len(found["sets"]) + 1
        if method != "GET":
            found["sets"][key] = {**body, **found["twist"]}
        shown = {"id": key, **found["sets"][key]}
        if found["hidden"]:
            shown.pop("bypass_actors")
        return 0, shown

    def held(self, name: str, title: str) -> dict:
        return next(value for value in self.places[f"o/{name}"]["sets"].values() if value["name"] == title)


MERGED = ("refs/heads/main", OWNER, "pr_merge")


class RulesTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.github = GitHub(first=place(False, MERGED, ("refs/heads/main", OWNER, "push")), second=place(True, MERGED))
        self.listed({"first": True, "second": True}, {})

    def listed(self, names: dict[str, bool], guards: dict[str, dict]) -> None:
        rows = [{"name": f"o/{name}", "lock": True, "invite": invite, "bots": ["merger[bot]"] if name in guards else [], "robots": [], "tags": [], "guard": guards.get(name)} for name, invite in names.items()]
        rows.append({"name": "o/elsewhere", "lock": False, "invite": False, "bots": [], "robots": [], "tags": []})
        (self.root / "list.json").write_text(json.dumps({"v": 1, "operator": {"login": OWNER, "id": NUMBER}, "cloud_login": CLOUD, "repositories": rows}), encoding="utf-8")

    def run_word(self, *words: str) -> tuple[int, str]:
        said = io.StringIO()
        with unittest.mock.patch.object(cloud_rules, "LISTED", self.root / "list.json"), unittest.mock.patch.object(cloud_rules, "ONE_WORD", self.root / "one"), unittest.mock.patch.object(cloud_rules.subprocess, "run", self.github), unittest.mock.patch.object(sys, "argv", ["cloud_rules.py", *words]), redirect_stdout(said):
            code = cloud_rules.main()
        return code, said.getvalue()

    def plan(self) -> dict:
        code, said = self.run_word("plan", "--json")
        self.assertEqual(code, 0)
        (self.root / "plan.json").write_text(said, encoding="utf-8")
        return json.loads(said)

    def apply(self, *more: str) -> tuple[int, str]:
        return self.run_word("apply", "--plan-file", str(self.root / "plan.json"), *more)

    def rows(self) -> dict[str, dict]:
        return {row["name"].removeprefix("o/"): row for row in json.loads(self.run_word("check", "--json")[1])["repositories"]}

    def kinds(self, name: str) -> set[str]:
        return {rule["type"] for rule in self.github.held(name, cloud_rules.MAIN)["rules"]}

    def test_plan_writes_nothing(self) -> None:
        self.plan()
        self.run_word("plan")
        self.assertEqual(self.github.writes, [])

    def test_plan_names_who_pushed_who_merged_the_rules_that_stand_and_the_one_to_be_set(self) -> None:
        self.github.places["o/first"]["acts"].append(("refs/heads/main", CLOUD, "pr_merge"))
        self.github.places["o/first"]["sets"][1] = {"name": "mine", "enforcement": "active"}
        code, said = self.run_word("plan")
        self.assertEqual(code, 0)
        first, second = said.splitlines()
        for part in ("o/first | lock: ", "pull_request", "deletion", "non_fast_forward", f"pushed ['{OWNER}']", f"merged ['{OWNER}', '{CLOUD}']", "stands already []", "other rules ['mine']"):
            self.assertIn(part, first)
        self.assertIn(f"pushed [] | merged ['{OWNER}']", second)
        self.plan()
        self.apply()
        first = self.run_word("plan")[1].splitlines()[0]
        self.assertIn(f"stands already {list(cloud_rules.OURS)}", first)
        self.assertIn("other rules ['mine']", first)

    def test_only_the_operator_is_excepted_and_nobody_else_can_merge(self) -> None:
        self.plan()
        self.assertEqual(self.apply()[0], 0)
        for title in cloud_rules.OURS:
            past = "pull_request" if title == cloud_rules.MAIN else "exempt"
            self.assertEqual(self.github.held("first", title)["bypass_actors"], [{**ONLY[0], "bypass_mode": past}])
        self.assertLessEqual({"creation", "update", "pull_request", "deletion", "non_fast_forward"}, self.kinds("first"))
        self.assertEqual(self.github.held("first", cloud_rules.STOP)["enforcement"], "disabled")

    def test_nobody_overwrites_a_branch_or_moves_a_version_and_the_robots_keep_theirs(self) -> None:
        self.github.places["o/first"]["acts"] += [("refs/heads/feature/x", "anna", "force_push"), ("refs/heads/dependabot/x", "dependabot[bot]", "force_push")]
        self.assertEqual(self.plan()["repositories"][0]["rewrote"], ["anna"])
        self.apply()
        keep, tags = self.github.held("first", cloud_rules.KEEP), self.github.held("first", cloud_rules.TAGS)
        self.assertEqual(({rule["type"] for rule in keep["rules"]}, keep["target"], keep["conditions"]["ref_name"]["include"]), ({"deletion", "non_fast_forward"}, "branch", ["~ALL"]))
        self.assertTrue(all(any(left_out.startswith(robot) for left_out in keep["conditions"]["ref_name"]["exclude"]) for robot in rulesets.ROBOTS))
        self.assertEqual(({rule["type"] for rule in tags["rules"]}, tags["target"], tags["conditions"]["ref_name"]), ({"creation", "update", "deletion"}, "tag", {"include": ["~ALL"], "exclude": []}))

    def test_what_the_robots_of_one_repository_move_stays_free_there_alone(self) -> None:
        plain = {"bots": [], "robots": [], "tags": []}
        own = {"bots": ["merger[bot]"], "robots": ["refs/heads/bot/"], "tags": ["refs/tags/stable"]}
        keep, tags = ([rule(entry, NUMBER) for entry in (plain, own)] for rule in (cloud_rules.kept, cloud_rules.tagged))
        self.assertEqual(keep[1]["conditions"]["ref_name"]["exclude"], [*keep[0]["conditions"]["ref_name"]["exclude"], "refs/heads/bot/**/*"])
        self.assertEqual([one["conditions"]["ref_name"]["exclude"] for one in tags], [[], ["refs/tags/stable"]])
        self.assertEqual([{rule["type"] for rule in one["rules"]} for one in keep], [{"deletion", "non_fast_forward"}, {"non_fast_forward"}])

    def test_a_freed_tag_is_no_news_and_any_other_moved_one_is(self) -> None:
        self.github.places["o/first"]["acts"] += [("refs/tags/stable", "github-actions[bot]", "branch_deletion"), ("refs/tags/stable-2", "anna", "force_push")]
        held = json.loads((self.root / "list.json").read_text(encoding="utf-8"))
        for tags, moved in ((["refs/tags/stable"], ["anna"]), (["refs/tags/stable*"], [])):
            with self.subTest(tags=tags):
                held["repositories"][0]["tags"] = tags
                (self.root / "list.json").write_text(json.dumps(held), encoding="utf-8")
                self.assertEqual(self.plan()["repositories"][0]["rewrote"], moved)

    def test_a_name_is_free_as_github_reads_it(self) -> None:
        entry = {"robots": ["refs/heads/bot/", "refs/heads/lock-robot"], "tags": ["refs/tags/v*"]}
        for ref, free in (("refs/heads/bot/x/y", True), ("refs/heads/lock-robot", True), ("refs/heads/lock-robot-2", False), ("refs/tags/v1.2", True), ("refs/tags/v1/x", False), ("refs/tags/stable", False)):
            with self.subTest(ref=ref):
                self.assertEqual(cloud_rules.spared(entry, ref), free)

    def test_check_names_each_rule_that_is_gone(self) -> None:
        for title in (cloud_rules.KEEP, cloud_rules.TAGS):
            with self.subTest(title):
                self.setUp()
                self.plan()
                self.apply()
                sets = self.github.places["o/first"]["sets"]
                sets.pop(next(key for key, value in sets.items() if value["name"] == title))
                self.assertEqual((self.rows()["first"]["main"], title in self.rows()["first"]["note"]), ("weaker", True))

    def test_a_named_bot_merges_on_where_its_guard_stands(self) -> None:
        check, owner = {"kind": "check", "context": "merge-approved", "app": 9}, {"kind": "code-owner"}
        review = {"require_code_owner_review": True, "required_approving_review_count": 1, "dismiss_stale_reviews_on_push": True}
        cases = {
            "the check of the app": (check, {"checks": [{"context": "merge-approved", "app_id": 9}]}, "locked"),
            "a check anybody can give": (check, {"checks": [{"context": "merge-approved", "app_id": None}]}, "weaker"),
            "no check": (check, {}, "weaker"),
            "the approval of a code owner": (owner, {"own": [{"type": "pull_request", "parameters": review}]}, "locked"),
            "an approval of anybody": (owner, {"own": [{"type": "pull_request", "parameters": {**review, "require_code_owner_review": False}}]}, "weaker"),
            "an approval that outlives a push": (owner, {"own": [{"type": "pull_request", "parameters": {**review, "dismiss_stale_reviews_on_push": False}}]}, "weaker"),
        }
        for why, (guard, stands, wanted) in cases.items():
            with self.subTest(why):
                self.setUp()
                second = self.github.places["o/second"]
                second["acts"].append(("refs/heads/main", "merger[bot]", "pr_merge"))
                self.listed({"first": True, "second": True}, {"second": guard})
                second.update(stands)
                self.plan()
                code, _ = self.apply("--invite", "all")
                self.assertEqual((code, second["invited"]), (0, [CLOUD]) if wanted == "locked" else (1, []))
                if wanted == "locked":
                    self.assertNotIn("update", self.kinds("second"))
                    self.assertIn("update", self.kinds("first"))
                    self.assertEqual(self.rows()["second"]["main"], "locked")
                    second.update({"checks": [], "own": []})
                    self.assertEqual(self.rows()["second"]["main"], "weaker")

    def test_whoever_the_lock_would_stop_leaves_the_repository_out(self) -> None:
        stopped = {"a bot nobody named merges": ("refs/heads/main", "merger[bot]", "pr_merge"), "a bot pushes to a release branch": ("refs/heads/release/gone", "updater[bot]", "push"), "a bot opens release branches": ("refs/heads/release/b1", "updater[bot]", "branch_creation"), "somebody overwrites main": ("refs/heads/main", "anna", "force_push")}
        for why, act in stopped.items():
            with self.subTest(why):
                self.setUp()
                self.github.places["o/second"]["acts"].append(act)
                self.plan()
                code, said = self.apply("--invite", "all")
                self.assertEqual((code, self.github.places["o/second"]["sets"], self.github.places["o/second"]["invited"]), (1, {}, []))
                self.assertIn(f"NOT o/second: {act[1]}", said)

    def test_what_the_cloud_user_did_does_not_leave_a_repository_open(self) -> None:
        self.github.places["o/first"]["acts"].append(("refs/heads/main", CLOUD, "pr_merge"))
        self.plan()
        self.assertEqual(self.apply()[0], 0)
        self.assertIn("update", self.kinds("first"))

    def test_a_second_apply_writes_nothing(self) -> None:
        self.plan()
        self.apply("--invite", "all")
        self.github.writes.clear()
        self.assertEqual(self.apply("--invite", "all")[0], 0)
        self.assertEqual(self.github.writes, [])

    def test_an_invitation_that_ran_out_is_sent_again(self) -> None:
        self.plan()
        self.apply("--invite", "all")
        self.github.places["o/first"]["expired"] = True
        self.apply("--invite", "all")
        self.assertEqual((self.github.places["o/first"]["invited"], self.github.places["o/second"]["invited"]), ([CLOUD, CLOUD], [CLOUD]))

    def test_a_rule_of_another_name_stays(self) -> None:
        other = {"name": "mine", "enforcement": "active"}
        self.github.places["o/first"]["sets"][1] = other
        self.plan()
        self.apply()
        self.assertEqual(self.github.places["o/first"]["sets"][1], other)
        self.assertNotIn("repos/o/first/rulesets/1", [path for _, path in self.github.writes])



    def test_what_changed_since_the_plan_is_not_set(self) -> None:
        self.plan()
        self.github.places["o/second"]["acts"].append(("refs/heads/main", "merger[bot]", "pr_merge"))
        code, said = self.apply()
        self.assertEqual((code, self.github.places["o/second"]["sets"]), (1, {}))
        self.assertIn("OK o/first", said)

    def test_a_lock_that_reads_back_weaker_invites_nobody(self) -> None:
        weaker = {"another exception": {"bypass_actors": [*ONLY, {"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}]}, "switched off": {"enforcement": "disabled"}, "a rule lost": {"rules": [{"type": "deletion"}]}}
        for why, twist in weaker.items():
            with self.subTest(why):
                self.setUp()
                self.github.places["o/second"]["twist"] = twist
                self.plan()
                self.assertEqual(self.apply("--invite", "all")[0], 1)
                self.assertEqual((self.github.places["o/first"]["invited"], self.github.places["o/second"]["invited"]), ([CLOUD], []))

    def test_the_exception_must_be_seen_after_setting_it(self) -> None:
        self.github.places["o/second"]["hidden"] = True
        self.plan()
        self.assertEqual(self.apply("--invite", "all")[0], 1)
        self.assertEqual(self.github.places["o/second"]["invited"], [])

    def test_the_first_repository_proves_the_way(self) -> None:
        self.github.places["o/first"]["twist"] = {"enforcement": "disabled"}
        self.plan()
        self.assertEqual(self.apply("--invite", "all")[0], 1)
        self.assertEqual(self.github.places["o/second"]["sets"], {})

    def test_invitations_follow_the_scope_and_the_list(self) -> None:
        self.github.places["o/third"] = place(False, MERGED)
        self.listed({"first": True, "second": True, "third": False}, {})
        self.plan()
        self.apply("--invite", "public")
        self.assertEqual([self.github.places[f"o/{name}"]["invited"] for name in ("first", "second", "third")], [[CLOUD], [], []])

    def test_nothing_starts_while_the_cloud_user_does_not_exist(self) -> None:
        self.plan()
        self.github.users.clear()
        with self.assertRaises(cloud_rules.Refused):
            self.apply("--invite", "all")
        self.assertEqual(self.github.writes, [])

    def test_stop_and_go_switch_every_repository(self) -> None:
        self.plan()
        self.apply()
        self.assertEqual(self.run_word("stop")[0], 0)
        self.assertEqual({self.github.held(name, cloud_rules.STOP)["enforcement"] for name in ("first", "second")}, {"active"})
        self.assertEqual(json.loads(self.run_word("check", "--json")[1])["stop"], "on")
        self.github.writes.clear()
        self.run_word("stop")
        self.assertEqual(self.github.writes, [])
        self.assertEqual(self.run_word("go")[0], 0)
        self.assertEqual(json.loads(self.run_word("check", "--json")[1])["stop"], "off")

    def test_stop_goes_on_past_a_silent_repository(self) -> None:
        self.plan()
        self.apply()
        self.github.places["o/first"]["why"] = "Bad Gateway (HTTP 502)"
        code, said = self.run_word("stop")
        self.assertEqual((code, self.github.held("second", cloud_rules.STOP)["enforcement"]), (1, "active"))
        self.assertIn("o/first: gh: Bad Gateway", said)
        self.assertEqual(json.loads(self.run_word("check", "--json")[1])["stop"], "partly")

    def test_stop_works_where_the_lock_was_never_set(self) -> None:
        self.assertEqual(self.run_word("stop")[0], 0)
        self.assertEqual(self.github.held("first", cloud_rules.STOP)["enforcement"], "active")

    def test_a_new_apply_does_not_end_a_stop(self) -> None:
        self.plan()
        self.apply()
        self.run_word("stop")
        self.apply()
        self.assertEqual(self.github.held("first", cloud_rules.STOP)["enforcement"], "active")

    def test_check_names_what_is_open(self) -> None:
        self.plan()
        self.apply("--only", "o/first")
        self.assertEqual({name: row["main"] for name, row in self.rows().items()}, {"first": "locked", "second": "open"})
        self.assertEqual(self.run_word("check")[0], 1)
        held = self.github.held("first", cloud_rules.MAIN)
        whole = dict(held)
        weaker = {"others may merge": {"rules": held["rules"][:-1]}, "release branches lost": {"conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}}, "for tags": {"target": "tag"}, "no conditions": {"conditions": None}, "one branch left out": {"conditions": {"ref_name": {**held["conditions"]["ref_name"], "exclude": ["refs/heads/main"]}}}}
        for why, change in weaker.items():
            with self.subTest(why):
                held.update({**whole, **change})
                self.assertEqual(self.rows()["first"]["main"], "weaker")

    def test_check_does_not_vouch_for_an_exception_it_cannot_see(self) -> None:
        self.plan()
        self.apply()
        self.github.places["o/first"]["hidden"] = True
        self.assertEqual((self.rows()["first"]["main"], self.rows()["first"]["note"]), ("unknown", cloud_rules.HIDDEN))

    def test_check_names_a_missing_rule_also_where_it_cannot_see_an_exception(self) -> None:
        self.plan()
        self.apply()
        self.github.places["o/first"]["hidden"] = True
        sets = self.github.places["o/first"]["sets"]
        sets.pop(next(number for number, found in sets.items() if found["name"] == cloud_rules.TAGS))
        row = self.rows()["first"]
        self.assertEqual(row["main"], "weaker")
        self.assertIn(cloud_rules.TAGS, row["note"])

    def test_check_says_nothing_about_the_stop_while_github_is_silent(self) -> None:
        self.plan()
        self.apply()
        self.github.places["o/second"]["why"] = "Bad Gateway (HTTP 502)"
        with self.assertRaises(cloud_rules.Refused):
            self.run_word("check", "--json")

    def test_a_cloud_user_who_could_change_the_rule_is_named(self) -> None:
        for role in ("admin", "maintain"):
            with self.subTest(role):
                self.setUp()
                self.github.places["o/second"]["member"] = role
                self.plan()
                code, said = self.apply("--invite", "all")
                self.assertEqual(code, 1)
                self.assertRegex(said, f"NOT o/second: .*{role}")

    def test_a_repository_that_is_not_in_the_plan_is_refused(self) -> None:
        self.plan()
        with self.assertRaises(cloud_rules.Refused):
            self.apply("--only", "o/frist")

    def test_one_word_waits_for_the_other(self) -> None:
        with (self.root / "one").open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            stop = threading.Thread(target=self.run_word, args=("stop",))
            stop.start()
            stop.join(0.3)
            self.assertEqual((stop.is_alive(), self.github.writes), (True, []))
        stop.join(10)
        self.assertEqual(self.github.held("first", cloud_rules.STOP)["enforcement"], "active")


if __name__ == "__main__":
    unittest.main()
