"""Exercise requirement 159: review tiers by size, risk and destination, and the model table."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from review_support import SKILL, change, fixture, git, install, review, stored_stamp
from stubs import STUBS

sys.path.insert(0, str(SKILL / "scripts"))

import hub_support  # noqa: F401
import review_stamp
import review_tiers as tiers
from hub_case import HubCase
from kvb_orchestrator import handedits, reviewmodels, settings
from kvb_orchestrator.errors import ToolError

BLOCKING = ("critical", "high")
LIMIT = 400
CDN = "https://*.cdn.test"
STATION = {"name": "Station", "url": "https://station.radio.test/", "from": "00:00", "to": "24:00", "days": list(range(7)), "on": True, "via": []}


class TestTierChoice(unittest.TestCase):
    def test_size_risk_and_occasion_pick_the_tier(self):
        cases = [
            (LIMIT, ["src/app.py"], tiers.PUSH, tiers.SMALL),
            (LIMIT + 1, ["src/app.py"], tiers.PUSH, tiers.MEDIUM),
            (3, ["skills/kvb-org-organize/scripts/hooks.py"], tiers.PUSH, tiers.MEDIUM),
            (3, [".github/workflows/test.yml"], tiers.PUSH, tiers.MEDIUM),
            (3, [".claude/settings.json"], tiers.PUSH, tiers.MEDIUM),
            (3, ["orchestrator/client/signing.py"], tiers.PUSH, tiers.MEDIUM),
            (3, ["src/app.py"], tiers.MERGE, tiers.FULL),
            (3, ["src/app.py"], tiers.RELEASE, tiers.FULL),
        ]
        for lines, paths, occasion, tier in cases:
            with self.subTest(lines=lines, paths=paths, occasion=occasion):
                self.assertEqual(tiers.tier_of(lines, paths, occasion, LIMIT, None), tier)

    def test_the_operator_override_wins(self):
        self.assertEqual(tiers.tier_of(5_000, [".github/workflows/x.yml"], tiers.PUSH, LIMIT, tiers.SMALL), tiers.SMALL)
        self.assertEqual(tiers.tier_of(1, ["a.py"], tiers.PUSH, LIMIT, tiers.FULL), tiers.FULL)

    def test_effort_follows_the_occasion(self):
        self.assertEqual(tiers.EFFORT, {tiers.PUSH: "low", tiers.MERGE: "high", tiers.RELEASE: "max"})

    def test_harness_skills_by_tier(self):
        names = [tiers.CODE_REVIEW, tiers.SECURITY_REVIEW]
        self.assertEqual(tiers.harness_lenses(tiers.SMALL, names, ["hooks/x.sh"]), [])
        self.assertEqual(tiers.harness_lenses(tiers.MEDIUM, names, ["src/app.py"]), [tiers.CODE_REVIEW])
        self.assertEqual(tiers.harness_lenses(tiers.MEDIUM, names, ["hooks/x.sh"]), names)
        self.assertEqual(tiers.harness_lenses(tiers.FULL, names, ["src/app.py"]), names)

    def test_skeptics_below_full_only_for_critical_and_high(self):
        self.assertEqual(tiers.skeptic_roles("medium", tiers.SMALL, BLOCKING), ())
        self.assertEqual(tiers.skeptic_roles("high", tiers.SMALL, BLOCKING), ("lens", "blocker"))
        self.assertEqual(tiers.skeptic_roles("medium", tiers.FULL, BLOCKING), ("lens",))


class TestLevels(unittest.TestCase):
    def test_a_record_reaches_a_level_at_or_below_its_effort_and_model(self):
        order = ["haiku", "sonnet", "opus"]
        cases = [
            (tiers.level("sonnet", "high", tiers.FULL), tiers.level("haiku", "low", tiers.SMALL), True),
            (tiers.level("sonnet", "low", tiers.MEDIUM), tiers.level("sonnet", "high", tiers.FULL), False),
            (tiers.level("sonnet", "high", tiers.FULL), tiers.level("opus", "high", tiers.FULL), False),
            (tiers.level("other", "max", tiers.FULL), tiers.level("other", "max", tiers.FULL), True),
            (tiers.level("other", "max", tiers.FULL), tiers.level("haiku", "low", tiers.SMALL), False),
            (None, tiers.level("opus", "low", tiers.FULL), True),
            (None, tiers.level("haiku", "high", tiers.FULL), False),
            (tiers.level("haiku", "low", tiers.SMALL), None, True),
        ]
        for stored, required, reached in cases:
            with self.subTest(stored=stored, required=required):
                self.assertEqual(tiers.reaches(stored, required, order), reached)


class TestDestination(unittest.TestCase):
    def test_the_push_command_and_branch_name_the_occasion(self):
        cases = [
            ("git push --no-verify origin 1a2b:refs/heads/master", "feature/x", tiers.MERGE),
            ("git push origin master", "feature/x", tiers.MERGE),
            ("git push origin HEAD:refs/heads/feature/x", "master", tiers.PUSH),
            ("git push --follow-tags", "feature/x", tiers.RELEASE),
            ("git push origin v1.2.0:refs/tags/v1.2.0", "master", tiers.RELEASE),
            ("gipsn", "master", tiers.MERGE),
            ("gipsn", "feature/x", tiers.PUSH),
            ("", "master", tiers.MERGE),
        ]
        for command, branch, occasion in cases:
            with self.subTest(command=command, branch=branch):
                self.assertEqual(tiers.occasion_of(command, branch, "master"), occasion)

    def test_a_stamp_covers_only_the_occasions_its_tier_allows(self):
        cases = [
            ({"tier": tiers.SMALL, "occasion": tiers.PUSH}, tiers.PUSH, True),
            ({"tier": tiers.SMALL, "occasion": tiers.PUSH}, tiers.MERGE, False),
            ({"tier": tiers.FULL, "occasion": tiers.MERGE}, tiers.MERGE, True),
            ({"tier": tiers.FULL, "occasion": tiers.MERGE}, tiers.RELEASE, False),
            ({"tier": tiers.FULL, "occasion": tiers.RELEASE}, tiers.RELEASE, True),
            ({}, tiers.PUSH, True),
            ({}, tiers.MERGE, False),
        ]
        for entry, occasion, covered in cases:
            with self.subTest(entry=entry, occasion=occasion):
                self.assertEqual(tiers.covers(entry, occasion), covered)


class TestModelTable(unittest.TestCase):
    def test_without_settings_claude_code_runs_its_own_table_and_another_harness_its_default(self):
        found = tiers.table(Path("/nonexistent/settings.json"))
        for tier, picked in tiers.DEFAULTS["harnesses"][tiers.RUNTIME]["lenses"].items():
            self.assertEqual({lens: tiers.model(found, tiers.RUNTIME, tier, lens) for lens in picked}, picked)
        self.assertEqual(tiers.model(found, "codex", tiers.FULL, "standards"), tiers.DEFAULT_MODEL)
        self.assertEqual(tiers.limit_of(found), LIMIT)

    def test_a_hand_edit_overrides_one_lens_and_keeps_the_rest(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text(json.dumps({"review": {"lines": 250, "harnesses": {"codex": {"models": ["codex-model"], "lenses": {"full": {"standards": "codex-model"}}}}}}), encoding="utf-8")
            found = tiers.table(path)
        self.assertEqual(tiers.model(found, "codex", tiers.FULL, "standards"), "codex-model")
        self.assertEqual(tiers.model(found, tiers.RUNTIME, tiers.FULL, "standards"), tiers.DEFAULTS["harnesses"][tiers.RUNTIME]["lenses"][tiers.FULL]["standards"])
        self.assertEqual(tiers.limit_of(found), 250)


class TestHubSetting(unittest.TestCase):
    def test_the_hub_and_the_skill_share_one_default_table(self):
        self.assertEqual(reviewmodels.DEFAULTS, tiers.DEFAULTS)
        self.assertEqual(reviewmodels.review_setting(reviewmodels.DEFAULTS), reviewmodels.DEFAULTS)

    def test_a_lens_model_outside_its_harness_list_is_refused(self):
        bad = {"lines": 400, "harnesses": {"codex": {"models": ["a"], "lenses": {"full": {"standards": "b"}}}}}
        with self.assertRaises(ToolError):
            reviewmodels.review_setting(bad)
        with self.assertRaises(ToolError):
            reviewmodels.review_setting({**reviewmodels.DEFAULTS, "lines": 0})

    def test_a_queued_lens_list_saved_by_requirement_257_is_dropped(self):
        self.assertNotIn("queued", tiers.DEFAULTS)
        self.assertEqual(reviewmodels.review_setting({**reviewmodels.DEFAULTS, "queued": ["security"]}), reviewmodels.DEFAULTS)

    def test_a_stored_file_with_a_queued_list_keeps_every_other_saved_setting(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text(json.dumps({"undo": 7, "review": {**reviewmodels.DEFAULTS, "queued": ["security"]}}), encoding="utf-8")
            held = settings.Settings(path).get()
        self.assertEqual((held["undo"], held["review"]), (7, reviewmodels.DEFAULTS))

    def test_negative_control_the_table_without_queued_is_kept(self):
        self.assertEqual(reviewmodels.review_setting({"lines": 400, "harnesses": {}}), {"lines": 400, "harnesses": {}})

    def test_a_new_harness_with_its_own_models_is_kept(self):
        given = {"lines": 300, "harnesses": {"aider": {"models": ["m1", "m2"], "lenses": {"small": {"reviewer": "m1"}}}}}
        self.assertEqual(reviewmodels.review_setting(given), given)


class TestReviewCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.env = install(self.root, False)
        self.repo = fixture(self.root)
        self.target = f"range {git(self.repo, 'rev-parse', '@{u}').strip()}..HEAD"

    def plan(self, *extra: str) -> dict:
        done = review(self.root, self.env, "plan", "--repo", str(self.repo), "--target", self.target, *extra)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_small_push_runs_one_haiku_reviewer_at_low_effort_and_no_harness(self):
        found = self.plan("--harness", "code-review", "--harness", "security-review")
        judges = {item["lens"]: (item["model"], item["effort"]) for item in found["lenses"] if not item["script"]}
        self.assertEqual((found["tier"], found["effort"]), (tiers.SMALL, "low"))
        self.assertEqual(judges, {"reviewer": ("haiku", "low")})

    def test_a_hook_change_runs_medium_with_security_review(self):
        change(self.repo, {"hooks/pre-push.sh": (STUBS / "exit" / "0.sh").read_text(encoding="utf-8")}, "hook")
        found = self.plan("--harness", "code-review", "--harness", "security-review")
        names = [item["lens"] for item in found["lenses"]]
        self.assertEqual(found["tier"], tiers.MEDIUM)
        self.assertIn("harness:security-review", names)
        self.assertIn("standards", names)

    def test_a_merge_is_full_at_high_effort_and_a_release_at_max(self):
        self.assertEqual((self.plan("--occasion", "merge")["tier"], self.plan("--occasion", "merge")["effort"]), (tiers.FULL, "high"))
        self.assertEqual(self.plan("--occasion", "release")["effort"], "max")

    def test_the_push_hook_refuses_a_small_stamp_for_a_push_to_master(self):
        tree = git(self.repo, "rev-parse", "HEAD^{tree}").strip()
        row = f"operator.py add --dir {self.repo} --command 'git push origin HEAD:refs/heads/master' --check manual"
        for tier, occasion, refused in ((tiers.SMALL, tiers.PUSH, True), (tiers.FULL, tiers.MERGE, False)):
            with self.subTest(tier=tier, occasion=occasion), mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": self.env["AGENTS_COUNCIL_ROOT"]}):
                stored_stamp(self.root, tree, {"verdict": review_stamp.CLEAN, "tier": tier, "occasion": occasion, "commits": [tree], "lenses": {"quality": "1"}})
                [(directory, pushed)] = review_stamp.pushed_rows(row)
                reason = review_stamp.refusal(directory, pushed)
                self.assertEqual(reason is not None, refused, reason)

    def test_the_push_hook_checks_the_stamp_of_the_tree_an_approval_push_row_names(self):
        head, named, sha = git(self.repo, "rev-parse", "HEAD^{tree}", "origin/master^{tree}", "origin/master").split()
        pushed = f"python3 ~/.local/share/kvb-orchestrator/client/approval.py push --worktree {self.repo} --sha {sha} --tree {named} --url git@example.invalid:o/r.git --branch feature/x --expected {'b' * 40}"
        row = f"operator.py add --dir {self.repo} --check manual --command '{pushed}'"
        with mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": self.env["AGENTS_COUNCIL_ROOT"]}):
            clean = {"verdict": review_stamp.CLEAN, "tier": tiers.FULL, "occasion": tiers.PUSH, "lenses": {"quality": "1"}}
            stored_stamp(self.root, head, {**clean, "commits": [head]})
            self.assertEqual(review_stamp.pushed_rows(row), [(str(self.repo), pushed)])
            before = review_stamp.refusal(str(self.repo), pushed)
            stored_stamp(self.root, named, {**clean, "commits": [named]})
            after = review_stamp.refusal(str(self.repo), pushed)
        self.assertEqual((before, after), (f"no clean review for tree {named}", None))

    def test_the_pre_bash_hook_refuses_approval_push_commit_an_agent_runs_itself_and_tree_commit_even_in_a_row(self):
        client = "~/.local/share/kvb-orchestrator/client/approval.py"
        cases = {
            f"python3 {client} push --worktree /w --sha {'a' * 40} --tree {'b' * 40} --url u --branch b --expected {'c' * 40}": "push",
            f"cd /w && python3 {client} commit --port 1 --review {'d' * 16} --gate pass": "commit",
            f"bash -c 'python3 {client} tree-commit --dir /w --tree t --parent p --branch b --message m'": "tree-commit",
            f"operator.py add --dir /w --check manual --command 'python3 {client} push --worktree /w'": None,
            f"operator.py add --dir /w --check manual --command='python3 {client} commit --review x'": None,
            f"operator.py add --dir /w --check manual --command 'python3 {client} tree-commit --dir /w --tree t --parent p --branch main --message eA=='": "tree-commit",
            f"operator.py add --dir /w --check manual --command='python3 {client} tree-commit --dir /w'": "tree-commit",
            f"python3 {client} request --port 1 --title t": None,
        }
        self.assertEqual({command: review_stamp.direct_step(command) for command in cases}, cases)
        script = self.root / "skills" / "kvb-code-review" / "scripts" / "review_hook.py"
        event = json.dumps({"tool_name": "Bash", "tool_input": {"command": next(iter(cases))}})
        done = subprocess.run(["/usr/bin/python3", "-I", str(script)], input=event, env=self.env, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual((done.returncode, "never runs approval.py push itself" in done.stderr), (2, True), done.stderr)

    def test_the_table_file_sets_the_model_the_codex_brief_names(self):
        table = self.root / "home" / ".local" / "state" / "kvb-orchestrator" / "settings.json"
        table.parent.mkdir(parents=True)
        table.write_text(json.dumps({"review": {"harnesses": {"codex": {"models": ["codex-model"], "lenses": {"full": {"standards": "codex-model"}}}}}}), encoding="utf-8")
        done = review(self.root, self.env, "brief", "--repo", str(self.repo), "--target", self.target, "--lens", "standards", "--tier", "full", "--runtime", "codex")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("model: codex-model; effort: low", done.stdout)


class TestHubTableToBrief(HubCase):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = install(self.root, False)
        self.repo = fixture(self.root)
        self.target = f"range {git(self.repo, 'rev-parse', '@{u}').strip()}..HEAD"
        shared = self.root / "home" / ".local" / "state" / "kvb-orchestrator"
        shared.parent.mkdir(parents=True)
        shared.symlink_to(self.state, target_is_directory=True)
        self.file = self.state / "settings.json"

    def with_codex(self, model: str) -> dict:
        current = self.snapshot()["settings"]
        harnesses = {**current["review"]["harnesses"], "codex": {"models": [model], "lenses": {"full": {"standards": model}}}}
        return {**current, "review": {**current["review"], "harnesses": harnesses}}

    def brief(self) -> str:
        done = review(self.root, self.env, "brief", "--repo", str(self.repo), "--target", self.target, "--lens", "standards", "--tier", "full", "--runtime", "codex")
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_a_hub_save_reaches_the_codex_brief_through_the_table_file(self):
        self.assertNotIn("model: gpt-5-codex;", self.brief())
        status, _, body = self.post_json("/api/settings", {**self.with_codex("gpt-5-codex"), "proof": None}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8"))["review"]["harnesses"]["codex"]["lenses"], {"full": {"standards": "gpt-5-codex"}})
        self.assertIn("model: gpt-5-codex; effort: low", self.brief())

    def test_a_hand_edit_landing_right_after_a_hub_save_is_adopted_and_not_taken_for_the_save(self):
        written = handedits.write_atomic
        foreign = json.dumps(self.with_codex("o3"))

        def save_then_edit(path: Path, data: bytes) -> None:
            written(path, data)
            path.write_text(foreign, encoding="utf-8")

        with mock.patch.object(handedits, "write_atomic", save_then_edit):
            status, _, body = self.post_json("/api/settings", {**self.with_codex("o4-mini"), "proof": None}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        self.assertEqual(self.snapshot()["settings"]["review"]["harnesses"]["codex"]["models"], ["o3"])

    def test_a_hand_edit_of_the_table_file_shows_in_the_hub_and_reaches_the_brief(self):
        self.file.write_text(json.dumps(self.with_codex("o4-mini")), encoding="utf-8")
        shown = self.snapshot()["settings"]["review"]["harnesses"]["codex"]
        self.assertEqual(shown, {"models": ["o4-mini"], "lenses": {"full": {"standards": "o4-mini"}}})
        self.assertIn("model: o4-mini; effort: low", self.brief())
        self.file.write_text(json.dumps(self.with_codex("o3")), encoding="utf-8")
        self.assertEqual(self.snapshot()["settings"]["review"]["harnesses"]["codex"]["models"], ["o3"])

    def test_a_hand_edited_table_with_a_key_it_does_not_know_is_never_adopted_and_the_next_valid_one_is(self):
        before = self.snapshot()["settings"]["review"]
        edited = self.with_codex("o4-mini")
        self.file.write_text(json.dumps({**edited, "review": {**edited["review"], "token": "sk-hand-edited"}}), encoding="utf-8")
        shown = self.snapshot()["settings"]
        self.assertEqual(shown["review"], before)
        self.assertNotIn("sk-hand-edited", json.dumps(shown))
        self.file.write_text(json.dumps(edited), encoding="utf-8")
        self.assertEqual(self.snapshot()["settings"]["review"]["harnesses"]["codex"]["models"], ["o4-mini"])

    def test_a_hand_edited_table_still_holding_a_queued_list_is_adopted_without_it(self):
        edited = self.with_codex("o4-mini")
        self.file.write_text(json.dumps({**edited, "review": {**edited["review"], "queued": ["security"]}}), encoding="utf-8")
        shown = self.snapshot()["settings"]["review"]
        self.assertEqual((shown["harnesses"]["codex"]["models"], "queued" in shown), (["o4-mini"], False))

    def test_a_save_built_on_a_view_older_than_a_hand_edit_is_refused_and_one_on_a_fresh_view_passes(self):
        shown = self.snapshot()["settings"]
        self.file.write_text(json.dumps(self.with_codex("o4-mini")), encoding="utf-8")
        edited = self.file.read_bytes()
        flipped = {"bubbles": not shown["bubbles"]}
        for route, extra in (("/api/settings/sign", {}), ("/api/settings", {"proof": None})):
            with self.subTest(route=route):
                status, _, body = self.post_json(route, {**shown, **flipped, **extra, "base": shown}, self.guard(self.host))
                self.assertEqual(status, 409, body)
                self.assertEqual(self.file.read_bytes(), edited)
        fresh = self.snapshot()["settings"]
        status, _, body = self.post_json("/api/settings", {**fresh, **flipped, "proof": None, "base": fresh}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        stored = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertEqual((stored["bubbles"], stored["review"]["harnesses"]["codex"]["models"]), (flipped["bubbles"], ["o4-mini"]))

    def test_a_save_refused_with_409_spends_its_proof_so_a_fresh_base_cannot_reuse_it_while_an_unspent_proof_passes(self):
        signer = self.pin()

        def muted(view: dict) -> tuple[dict, dict]:
            changed = {**view, "popups": {**view["popups"], "resources": {"on": False, "until": 0}}}
            status, _, body = self.post_json("/api/settings/sign", {**changed, "base": view}, self.guard(self.host))
            self.assertEqual(status, 200, body)
            return changed, signer.proof(json.loads(body)["payload"], self.origin)

        shown = self.snapshot()["settings"]
        _, spent = muted(shown)
        self.file.write_text(json.dumps(self.with_codex("o4-mini")), encoding="utf-8")
        edited = self.file.read_bytes()
        fresh = self.snapshot()["settings"]
        changed, unspent = muted(fresh)
        for base, proof, status in ((shown, spent, 409), (fresh, spent, 400), (fresh, unspent, 200)):
            with self.subTest(base=base is fresh, proof=proof is unspent):
                answer = self.post_json("/api/settings", {**changed, "base": base, "proof": proof}, self.guard(self.host))
                self.assertEqual(answer[0], status, answer[2])
                self.assertEqual(self.file.read_bytes() == edited, status != 200)

    def test_a_409_spends_what_its_proof_lists_also_when_another_save_already_made_that_change(self):
        signer = self.pin()

        def popups(view: dict, resources: bool) -> dict:
            return {**view, "popups": {**view["popups"], "resources": {"on": resources, "until": 0}}, "base": view}

        def proof(view: dict, resources: bool) -> dict:
            status, _, body = self.post_json("/api/settings/sign", popups(view, resources), self.guard(self.host))
            self.assertEqual(status, 200, body)
            return signer.proof(json.loads(body)["payload"], self.origin)

        def save(view: dict, resources: bool, signed: dict) -> int:
            return self.post_json("/api/settings", {**popups(view, resources), "proof": signed}, self.guard(self.host))[0]

        shown = self.snapshot()["settings"]
        first = proof(shown, False)
        self.assertEqual(save(shown, False, proof(shown, False)), 200)
        self.assertEqual(save(shown, False, first), 409)
        restored = self.snapshot()["settings"]
        self.assertEqual(save(restored, True, proof(restored, True)), 200)
        fresh = self.snapshot()["settings"]
        self.assertEqual((save(fresh, False, first), save(fresh, False, proof(fresh, False))), (400, 200))

    def test_a_save_or_sign_request_without_a_base_is_refused_and_one_with_it_passes(self):
        shown = self.snapshot()["settings"]
        headers = {**self.guard(self.host), "Content-Type": "application/json"}
        for route, extra in (("/api/settings/sign", {}), ("/api/settings", {"proof": None})):
            with self.subTest(route=route):
                body = {**shown, "bubbles": not shown["bubbles"], **extra}
                self.assertEqual(self.call("POST", route, json.dumps(body).encode(), headers)[0], 400)
                self.assertEqual(self.snapshot()["settings"]["bubbles"], shown["bubbles"])
                self.assertEqual(self.call("POST", route, json.dumps({**body, "base": shown}).encode(), headers)[0], 200)

    def station(self) -> None:
        held = self.httpd.hub.settings.get()
        self.httpd.hub.settings.put({**held, "streams": [STATION]}, held)

    def moved(self, field: str, value: object) -> None:
        held = self.httpd.hub.settings.get()
        self.httpd.hub.settings.put({**held, "streams": [{**held["streams"][0], field: value}]}, held)

    def flipped(self, shown: dict) -> tuple[int, dict, bytes]:
        return self.post_json("/api/settings", {**shown, "bubbles": not shown["bubbles"], "proof": None, "base": shown}, self.guard(self.host))

    def test_a_via_the_hub_resolves_in_the_background_gives_no_409_while_another_stream_field_does(self):
        self.station()
        for field, value, status in (("via", [CDN], 200), ("name", "Renamed", 409)):
            with self.subTest(field=field):
                shown = self.snapshot()["settings"]
                self.moved(field, value)
                answer = self.flipped(shown)
                self.assertEqual(answer[0], status, answer[2])

    def test_a_via_written_while_a_save_resolves_lets_the_save_land_while_another_stream_field_refuses_it(self):
        self.station()
        hub = type(self.httpd.hub)
        resolved = hub.resolved
        for field, value, status in (("via", [CDN], 200), ("name", "Renamed", 409)):
            with self.subTest(field=field):

                def resolving(view: object, settings: dict, saved: dict, field: str = field, value: object = value) -> tuple[dict, list[str]]:
                    self.moved(field, value)
                    return resolved(view, settings, saved)

                shown = self.snapshot()["settings"]
                with mock.patch.object(hub, "resolved", resolving):
                    answer = self.flipped(shown)
                self.assertEqual(answer[0], status, answer[2])

    def test_put_refuses_a_save_judged_against_settings_whose_foreground_moved_but_not_one_whose_via_moved(self):
        self.station()
        for field, value, landed in (("via", [CDN], True), ("name", "Renamed", False)):
            with self.subTest(field=field):
                judged = self.httpd.hub.settings.get()
                self.moved(field, value)
                try:
                    self.httpd.hub.settings.put({**judged, "bubbles": not judged["bubbles"]}, judged)
                    self.assertTrue(landed)
                except ToolError:
                    self.assertFalse(landed)


class TestHandEditMark(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "settings.json"

    def edit(self, lines: int, mtime_ns: int) -> None:
        self.file.write_text(json.dumps({"review": {**reviewmodels.DEFAULTS, "lines": lines}}), encoding="utf-8")
        os.utime(self.file, ns=(mtime_ns, mtime_ns))

    def test_the_file_is_hashed_again_only_after_its_stat_moved_and_then_its_table_is_adopted(self):
        self.edit(101, 1_000_000_000)
        held = settings.Settings(self.file)
        with mock.patch.object(handedits, "RACY_NS", 0), mock.patch.object(handedits, "digest", side_effect=handedits.digest) as hashed:
            held.get()
            held.get()
            self.assertEqual(hashed.call_count, 1)
            self.edit(2020, 2_000_000_000)
            self.assertEqual(held.get()["review"]["lines"], 2020)
            held.get()
            self.assertEqual(hashed.call_count, 2)

    def test_a_same_size_edit_in_the_same_clock_tick_as_the_last_look_is_adopted(self):
        now = time.time_ns()
        self.edit(101, now)
        held = settings.Settings(self.file)
        self.assertEqual(held.get()["review"]["lines"], 101)
        self.edit(202, now)
        self.assertEqual(held.get()["review"]["lines"], 202)

    def test_a_same_size_edit_that_restored_the_modification_time_is_told_by_its_change_time(self):
        with mock.patch.object(handedits, "RACY_NS", 0):
            self.edit(101, 1_000_000_000)
            held = settings.Settings(self.file)
            self.assertEqual(held.get()["review"]["lines"], 101)
            time.sleep(0.05)
            self.edit(202, 1_000_000_000)
            self.assertEqual(held.get()["review"]["lines"], 202)


if __name__ == "__main__":
    unittest.main()
