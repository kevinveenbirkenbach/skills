from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import signing
from kvb_orchestrator import routing
from kvb_orchestrator.errors import ToolError

REPO_ROOT = Path(__file__).resolve().parents[1]
MATRIX = REPO_ROOT / "skills" / "kvb-org-route" / "matrix.json"
ROUTE_PY = REPO_ROOT / "skills" / "kvb-org-route" / "scripts" / "route.py"


def with_routing(**changes: object) -> dict:
    found = copy.deepcopy(routing.DEFAULTS)
    for key, value in changes.items():
        found[key] = value
    return found


class TestRoutingSetting(unittest.TestCase):
    def test_the_defaults_are_valid_and_match_the_shipped_matrix(self):
        matrix = json.loads(MATRIX.read_text(encoding="utf-8"))
        self.assertEqual(routing.routing_setting(routing.DEFAULTS), routing.DEFAULTS)
        self.assertEqual((list(routing.TIERS), list(routing.EFFORTS), sorted(routing.HARNESSES)), (matrix["tiers"], matrix["efforts"], sorted(matrix["adapters"])))
        general = routing.DEFAULTS["general"]
        self.assertEqual(({key: value / 100 for key, value in general["point"].items()}, general["mode"], general["lanes"]), (matrix["point"], matrix["mode"], matrix["lanes"]))

    def test_the_weights_are_whole_percent_and_always_sum_to_100(self):
        for point in ({"quality": 50, "speed": 20, "tokens": 31}, {"quality": 0.5, "speed": 0.2, "tokens": 0.3}, {"quality": 101, "speed": 0, "tokens": -1}, {"quality": True, "speed": 49, "tokens": 50}, {"quality": 100}):
            with self.subTest(point=point), self.assertRaises(ToolError):
                routing.routing_setting(with_routing(general={**routing.DEFAULTS["general"], "point": point}))
        corner = with_routing(general={**routing.DEFAULTS["general"], "point": {"quality": 0, "speed": 0, "tokens": 100}})
        self.assertEqual(routing.routing_setting(corner)["general"]["point"]["tokens"], 100)

    def test_a_pin_to_a_harness_without_adapter_is_refused_with_the_reason(self):
        classes = {"lookup": {"tier": "fast", "effort": "low", "pin": "vim:gpt-5"}}
        with self.assertRaises(ToolError) as refused:
            routing.routing_setting(with_routing(general={**routing.DEFAULTS["general"], "classes": classes}))
        self.assertIn("'vim' has no adapter; pin one of claude-code, codex, hermes, openclaw", str(refused.exception))
        for bad in ({"agents": {"Stage": {"pins": {"lookup": "nope"}}}}, {"packages": {"t1": {"pin": "emacs:x"}}}):
            with self.subTest(bad=bad), self.assertRaises(ToolError):
                routing.routing_setting(with_routing(**bad))
        kept = routing.routing_setting(with_routing(packages={"t1": {"pin": "codex:gpt-5"}}))
        self.assertEqual(kept["packages"], {"t1": {"pin": "codex:gpt-5"}})

    def test_profiles_and_packages_keep_only_what_they_set_and_drop_empty_ones(self):
        found = routing.routing_setting(with_routing(agents={"Stage": {"mode": "parallel", "tiers": ["deep", "fast"]}, "Idle": {}}, packages={"t1": {"pin": None}, "job-7": {"tier": "deep", "lanes": 2}}))
        self.assertEqual((found["agents"], found["packages"]), ({"Stage": {"mode": "parallel", "tiers": ["fast", "deep"]}}, {"job-7": {"tier": "deep", "lanes": 2}}))
        for bad in ({"agents": {"Stage": {"effort": "high"}}}, {"packages": {"t1": {"point": {"quality": 100, "speed": 0, "tokens": 0}}}}, {"agents": {"Stage": {"tiers": []}}}, {"packages": {"t1": {"lanes": 17}}}):
            with self.subTest(bad=bad), self.assertRaises(ToolError):
                routing.routing_setting(with_routing(**bad))


class TestHubRouting(HubCase):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "subagent-model.jsonl"
        patch = mock.patch.dict(os.environ, {"SUBAGENT_MODEL_LOG": str(self.log)})
        patch.start()
        self.addCleanup(patch.stop)

    def view(self) -> dict:
        status, _, body = self.get("/api/routing")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def changed(self, setting: dict) -> dict:
        return {**self.snapshot()["settings"], "routing": setting}

    def signed_save(self, setting: dict) -> tuple[int, bytes]:
        payload = self.changed(setting)
        status, _, body = self.post_json("/api/settings/sign", payload, self.guard(self.host))
        self.assertEqual(status, 200, body)
        request = json.loads(body)["payload"]
        self.assertEqual(request["items"], [signing.item_hash(signing.routing_item(setting))])
        status, _, body = self.post_json("/api/settings", {**payload, "proof": self.signer.proof(request, self.origin)}, self.guard(self.host))
        return status, body

    def resolve(self, *args: str) -> list[str]:
        env = {"AGENTS_COUNCIL_ROOT": str(self.council), "SUBAGENT_MODEL_LOG": str(self.log), "HOME": str(self.council.parent)}
        done = subprocess.run([sys.executable, "-I", str(ROUTE_PY), "resolve", *args], capture_output=True, text=True, env=env, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.splitlines()

    def test_the_view_shows_the_matrix_with_live_numbers_and_the_mirror_holds_the_defaults(self):
        rows = [{"kind": "run", "session": "s1", "description": f"d{index}", "task": f"d{index}", "task_class": "lookup", "tier": "fast", "minutes": 2, "tokens": 100 if index else "unknown",
                 "outcome": "ok" if index < 3 else "rework"} for index in range(4)]
        self.log.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        view = self.view()
        self.assertEqual(view["setting"], routing.DEFAULTS)
        self.assertEqual(set(view["matrix"]["classes"]), set(json.loads(MATRIX.read_text(encoding="utf-8"))["classes"]))
        self.assertEqual(view["live"]["lookup"], {"runs": 4, "ok": 0.75, "minutes": 2.0, "tokens": 100.0})
        self.assertIsNone(view["live"]["judgement"])
        self.assertEqual(json.loads((self.council / routing.ROUTING).read_text(encoding="utf-8")), routing.DEFAULTS)

    def test_an_unsigned_routing_change_is_refused_and_leaves_the_mirror_alone(self):
        before = (self.council / routing.ROUTING).read_bytes()
        setting = with_routing(general={**routing.DEFAULTS["general"], "mode": "parallel"})
        status, _, body = self.post_json("/api/settings", {**self.changed(setting), "proof": None}, self.guard(self.host))
        self.assertEqual((status, body), (400, b"not signed: no signature\n"))
        self.assertEqual((self.council / routing.ROUTING).read_bytes(), before)

    def test_a_signed_save_at_each_level_reaches_route_py_with_its_source_level(self):
        self.signer = self.pin()
        setting = with_routing(
            general={"point": {"quality": 20, "speed": 30, "tokens": 50}, "mode": "parallel", "lanes": 3, "classes": {"lookup": {"tier": "balanced", "effort": "medium", "pin": None}}},
            agents={"Stage": {"mode": "serial", "point": {"quality": 100, "speed": 0, "tokens": 0}}},
            packages={"t1": {"tier": "deep", "lanes": 2, "mode": "parallel"}},
        )
        status, body = self.signed_save(setting)
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads((self.council / routing.ROUTING).read_text(encoding="utf-8")), setting)
        general = next(line for line in self.resolve("lookup", "--harness", "claude-code") if line.startswith("effective: "))
        self.assertIn("point q=0.2 s=0.3 t=0.5 (general), mode parallel (general), lanes 3 (general)", general)
        self.assertIn("tier balanced (general), effort medium (general)", general)
        agent = next(line for line in self.resolve("lookup", "--harness", "claude-code", "--agent", "Stage") if line.startswith("effective: "))
        self.assertIn("point q=1.0 s=0.0 t=0.0 (agent), mode serial (agent)", agent)
        package = next(line for line in self.resolve("lookup", "--harness", "claude-code", "--agent", "Stage", "--package", "t1") if line.startswith("effective: "))
        self.assertIn("mode parallel (package), lanes 2 (package)", package)
        self.assertIn("tier deep (package)", package)
        view = self.view()
        self.assertEqual(view["effective"]["agents"]["Stage"]["mode"], ["serial", "agent"])
        self.assertEqual(view["effective"]["packages"]["t1"]["lanes"], [2, "package"])

    def test_a_secret_rule_edited_in_rules_routing_changes_the_next_decision_and_the_audit_shows_both(self):
        self.signer = self.pin()
        work = self.council.parent / "work"
        work.mkdir()
        clean = work / "main.py"
        clean.write_text("import os\n\nTOKEN = os.environ['TOKEN']\n", encoding="utf-8")
        self.assertIn("where: cloud", self.resolve("lookup", "--harness", "claude-code", "--files", str(clean), "--package", "t1"))
        setting = with_routing(cloud={"start": "agent", "secrets": [*routing.SECRET_RULES, "**/main.py"]})
        status, body = self.signed_save(setting)
        self.assertEqual(status, 200, body)
        self.assertIn("where: local", self.resolve("lookup", "--harness", "claude-code", "--files", str(clean), "--package", "t2"))
        audit = self.view()["audit"]
        self.assertEqual([(line["task"], line["where"], line["rule"]) for line in audit], [("t1", "cloud", "default"), ("t2", "local", "**/main.py")])

    def test_a_recorded_cloud_session_reaches_the_state_for_the_avatar(self):
        env = {"AGENTS_COUNCIL_ROOT": str(self.council), "HOME": str(self.council.parent)}
        done = subprocess.run([sys.executable, "-I", str(ROUTE_PY), "session", "t1", "--agent", "Scout", "--url", "https://claude.ai/code/session_01abc"], capture_output=True, text=True, env=env, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.snapshot()["cloud"], {"Scout": "https://claude.ai/code/session_01abc"})

    def test_a_refused_pin_names_why_and_saves_nothing(self):
        setting = with_routing(packages={"t1": {"pin": "vim:x"}})
        status, _, body = self.post_json("/api/settings/sign", self.changed(setting), self.guard(self.host))
        self.assertEqual(status, 400)
        self.assertIn(b"has no adapter", body)
        self.assertEqual(self.view()["setting"], routing.DEFAULTS)


if __name__ == "__main__":
    unittest.main()
