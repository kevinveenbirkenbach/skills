from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import signing
from kvb_orchestrator import modelmap, routing
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[1]
MATRIX = REPO_ROOT / "skills" / "kvb-org-route" / "matrix.json"
ROUTE_PY = REPO_ROOT / "skills" / "kvb-org-route" / "scripts" / "route.py"
MODELS_PY = REPO_ROOT / "skills" / "kvb-org-perform" / "scripts" / "models.py"
FORMER_PURPOSES = ("lookup", "mechanical-edit", "judgement", "review-small", "review-full", "score-fill", "language", "speech")
MODEL_LINE = re.compile(r"(?:model: |-c model=)(\S+)")
UNSET = "unset"


def with_routing(**changes: object) -> dict:
    found = copy.deepcopy(routing.DEFAULTS)
    for key, value in changes.items():
        found[key] = value
    return found


def with_class(name: str, **cell: object) -> dict:
    found = copy.deepcopy(routing.DEFAULTS)
    found["general"]["classes"][name] = cell
    return found


def runs(task_class: str, tier: str, count: int, outcome: str) -> list[dict]:
    return [{"kind": "run", "session": "s1", "description": f"{task_class}-{tier}-{index}", "task": f"{task_class}-{tier}-{index}", "task_class": task_class, "tier": tier,
             "minutes": 10 if tier == "deep" else 1, "tokens": 100000 if tier == "deep" else 1000, "outcome": outcome} for index in range(count)]


class TestRoutingSetting(unittest.TestCase):
    def test_the_defaults_are_valid_and_match_the_shipped_matrix(self):
        matrix = json.loads(MATRIX.read_text(encoding="utf-8"))
        self.assertEqual(routing.routing_setting(routing.DEFAULTS), routing.DEFAULTS)
        self.assertEqual((list(routing.TIERS), list(routing.EFFORTS), sorted(routing.HARNESSES)), (matrix["tiers"], matrix["efforts"], sorted(matrix["adapters"])))
        general = routing.DEFAULTS["general"]
        self.assertEqual(({key: value / 100 for key, value in general["point"].items()}, general["mode"], general["lanes"]), (matrix["point"], matrix["mode"], matrix["lanes"]))
        cells = routing.class_cells(matrix, routing.routing_setting(routing.DEFAULTS)["general"]["classes"])
        shared = ("tier", "effort", "agent")
        self.assertEqual({name: {key: cells[name][key] for key in shared} for name in matrix["classes"]}, {name: {key: cell[key] for key in shared} for name, cell in matrix["classes"].items()})

    def test_the_matrix_classes_and_the_former_purposes_merge_into_one_list_of_work_classes(self):
        matrix = json.loads(MATRIX.read_text(encoding="utf-8"))
        cells = routing.class_cells(matrix, {})
        purposes = routing.work_purposes(cells)
        self.assertEqual(list(cells), [*matrix["classes"], *routing.INTERNAL])
        self.assertLessEqual(set(FORMER_PURPOSES), set(purposes))
        self.assertEqual((purposes["review-small"], purposes["review-full"]), (("review-lens", cells["review-lens"]["small"]), ("review-lens", cells["review-lens"])))
        self.assertEqual({name: (cells[name]["agent"], cells[name]["pin"]) for name in routing.INTERNAL}, dict.fromkeys(routing.INTERNAL, (routing.LOCAL, None)))
        moved = routing.class_cells(matrix, {"verify": {"tier": "balanced"}, "speech": {"effort": "high"}, "review-lens": {"small": {"tier": "deep"}}})
        self.assertEqual((moved["verify"]["tier"], moved["verify"]["effort"], moved["speech"]["effort"], moved["review-lens"]["small"]["tier"], moved["review-lens"]["tier"]),
                         ("balanced", matrix["classes"]["verify"]["effort"], "high", "deep", matrix["classes"]["review-lens"]["tier"]))

    def test_a_key_outside_its_vocabulary_or_a_hub_class_key_beyond_tier_and_effort_is_refused_naming_it(self):
        cases = [(("lookup", "agent", "remote"), "classes.lookup.agent"), (("lookup", "job", "cloud"), "classes.lookup.job"), (("judgement", "tier", "local"), "classes.judgement.tier"),
                 (("speech", "agent", "local"), "classes.speech (speech runs in the hub)"), (("score-fill", "pin", None), "classes.score-fill"), (("language", "job", "auto"), "classes.language"),
                 (("review-lens", "small", {"tier": "local"}), "classes.review-lens.small.tier"), (("lookup", "colour", "red"), "classes.lookup")]
        for (name, key, value), named in cases:
            with self.subTest(name=name, key=key), self.assertRaises(ToolError) as refused:
                routing.routing_setting(with_class(name, **{key: value}))
            self.assertIn(named, str(refused.exception))
        for name, cell in (("lookup", {"agent": "auto"}), ("judgement", {"agent": "local"}), ("verify", {"job": "vm"}), ("language", {"tier": "local"}), ("review-lens", {"small": {"effort": "high"}})):
            with self.subTest(kept=name):
                self.assertEqual(routing.routing_setting(with_class(name, **cell))["general"]["classes"], {name: cell})
        for name, cell in (("lookup", {}), ("review-lens", {"small": {}}), ("speech", {})):
            with self.subTest(dropped=name):
                self.assertEqual(routing.routing_setting(with_class(name, **cell))["general"]["classes"], {})

    def test_saved_models_purposes_are_dropped_on_load_and_never_reach_the_signed_routing(self):
        saved = with_class("judgement", tier="balanced")
        purposes = {"lookup": {"tier": "standard", "effort": "medium"}, "judgement": {"tier": "fast", "effort": "low"}, "review-small": {"tier": "deep", "effort": "high"}}
        stored = {"models": {"purposes": purposes, "tiers": copy.deepcopy(modelmap.DEFAULTS["tiers"])}, "routing": saved}
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "settings.json"
            file.write_text(json.dumps(stored), encoding="utf-8")
            loaded = Settings(file).get()
        self.assertEqual((loaded["routing"], loaded["models"]), (saved, modelmap.DEFAULTS))
        self.assertEqual(routing.purposes_dropped(stored), {**stored, "models": modelmap.DEFAULTS})
        self.assertEqual(routing.purposes_dropped({"models": []}), {"models": []})

    def test_a_model_the_hub_filled_in_before_the_one_table_no_longer_hides_the_matrix_and_a_chosen_one_stays(self):
        tiers = {"claude-code": {"standard": "opus", "deep": "fable", "local": ""}, "codex": {"fast": "gpt-6.3-astra", "standard": "gpt-next", "deep": "gpt-6.3-astra", "local": ""}, "litellm": {"fast": "", "standard": "", "deep": "", "local": ""}}
        wanted = {**tiers, "claude-code": {"standard": "", "deep": "fable", "local": ""}, "codex": {"fast": "", "standard": "gpt-next", "deep": "", "local": ""}}
        older = {**tiers, "claude-code": {"standard": "sonnet", "deep": "sonnet", "local": ""}}
        oldest = {**wanted, "claude-code": {"standard": "", "deep": "sonnet", "local": ""}}
        for saved, review, kept in ((tiers, {"lines": 400, "harnesses": {}}, wanted), (tiers, {"lines": 400}, tiers), (older, {"lines": 400, "harnesses": {}}, oldest)):
            with self.subTest(review=review, saved=saved), tempfile.TemporaryDirectory() as folder:
                file = Path(folder) / "settings.json"
                file.write_text(json.dumps({"models": {"tiers": saved}, "review": review}), encoding="utf-8")
                self.assertEqual(Settings(file).get()["models"]["tiers"], kept)

    def test_the_weights_are_whole_percent_and_always_sum_to_100(self):
        for point in ({"quality": 50, "speed": 20, "tokens": 31}, {"quality": 0.5, "speed": 0.2, "tokens": 0.3}, {"quality": 101, "speed": 0, "tokens": -1}, {"quality": True, "speed": 49, "tokens": 50}, {"quality": 100}):
            with self.subTest(point=point), self.assertRaises(ToolError):
                routing.routing_setting(with_routing(general={**routing.DEFAULTS["general"], "point": point}))
        corner = with_routing(general={**routing.DEFAULTS["general"], "point": {"quality": 0, "speed": 0, "tokens": 100}})
        self.assertEqual(routing.routing_setting(corner)["general"]["point"]["tokens"], 100)

    def test_a_pin_to_a_harness_without_adapter_is_refused_with_the_reason(self):
        with self.assertRaises(ToolError) as refused:
            routing.routing_setting(with_class("lookup", pin="vim:gpt-5"))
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
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.log = self.kept / "subagent-model.jsonl"
        patch = mock.patch.dict(os.environ, {"HOME": home.name})
        patch.start()
        self.addCleanup(patch.stop)
        for name in ("SUBAGENT_MODEL_LOG", "XDG_STATE_HOME"):
            os.environ.pop(name, None)

    def view(self) -> dict:
        status, _, body = self.get("/api/routing")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def changed(self, setting: dict, **others: object) -> dict:
        return {**self.snapshot()["settings"], "routing": setting, **others}

    def signed_save(self, setting: dict, **others: object) -> tuple[int, bytes]:
        payload = self.changed(setting, **others)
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

    def route_model(self, name: str, harness: str, *extra: str) -> str:
        """Returns:
            The model route.py resolve sets for name on harness with extra
            arguments such as --red; inherit when it sets none by its
            adapter, UNSET when it sets none for want of a model.
        """
        lines = self.resolve(name, "--harness", harness, *extra)
        model = next((match.group(1) for line in lines if (match := MODEL_LINE.fullmatch(line))), None)
        return model or (UNSET if "(no hub model)" in lines[-1] else "inherit")

    def models_model(self, purpose: str, harness: str, *extra: str) -> str:
        """Returns:
            The model models.py resolve returns from the hub's models.json
            with extra arguments such as --red, UNSET where it exits 2 for
            want of a model, its refusal for any other exit.
        """
        done = subprocess.run([sys.executable, "-I", str(MODELS_PY), "resolve", purpose, "--harness", harness, "--json", "--file", str(self.council / "models.json"), *extra],
                              capture_output=True, text=True, check=False)
        if done.returncode == 0:
            return json.loads(done.stdout)["model"]
        return UNSET if done.returncode == 2 and f"no {harness} model set" in done.stderr else done.stderr.strip()

    def agreement(self) -> dict:
        """Returns:
            Per matrix class, adapter harness and --red for a checked class
            the model route.py resolve sets and the one models.py resolve
            reads from the hub's models.json.
        """
        matrix = json.loads(MATRIX.read_text(encoding="utf-8"))
        purpose = {name: "review-full" if name == "review-lens" else name for name in matrix["classes"]}
        reds = {name: [(), ("--red",)] if cell["checked"] else [()] for name, cell in matrix["classes"].items()}
        return {(name, harness, red): (self.route_model(name, harness, *red), self.models_model(purpose[name], harness, *red))
                for name in matrix["classes"] for harness in matrix["adapters"] for red in reds[name]}

    def test_a_routing_setting_saved_through_the_hub_is_what_route_py_and_models_py_resolve_alike_for_every_class_and_harness(self):
        self.signer = self.pin()
        setting = copy.deepcopy(routing.DEFAULTS)
        setting["general"]["classes"] = {"lookup": {"tier": "balanced", "effort": "medium"}, "verify": {"tier": "balanced", "agent": "local"}, "review-lens": {"small": {"tier": "deep", "effort": "high"}},
                                         "language": {"tier": "deep"}}
        models = {"tiers": {"claude-code": {"standard": "sonnet", "deep": "opus", "local": ""}, "codex": {"fast": "gpt-mini", "standard": "gpt-5", "deep": "", "local": ""},
                            "litellm": {"fast": "ollama/llama3", "standard": "", "deep": "ollama/qwen3", "local": ""}}}
        status, body = self.signed_save(setting, models=models)
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads((self.council / routing.ROUTING).read_text(encoding="utf-8")), setting)
        found = self.agreement()
        self.assertFalse({key: pair for key, pair in found.items() if pair[0] != pair[1]})
        self.assertNotEqual(found[("spec-fix", "claude-code", ())], found[("spec-fix", "claude-code", ("--red",))])
        self.assertEqual({found[("lookup", "claude-code", ())][0], found[("verify", "codex", ())][0], found[("judgement", "claude-code", ())][0], found[("judgement", "codex", ())][0], found[("verify", "hermes", ())][0]},
                         {"sonnet", "gpt-5", "opus", json.loads(MATRIX.read_text(encoding="utf-8"))["adapters"]["codex"]["tiers"]["deep"], UNSET})
        clean = self.council.parent / "work" / "a.py"
        clean.parent.mkdir()
        clean.write_text("import os\n", encoding="utf-8")
        self.assertTrue(self.resolve("verify", "--harness", "claude-code", "--files", str(clean))[-1].endswith("where local: rule class:verify"))
        self.assertTrue(self.resolve("judgement", "--harness", "claude-code", "--files", str(clean))[-1].endswith("where local: rule branch"))
        self.assertEqual((self.models_model("review-small", "claude-code"), self.models_model("language", "claude-code"), self.models_model("language", "hermes")), ("opus", "opus", "kvb-deep"))
        status, _, body = self.get("/api/models")
        self.assertEqual(json.loads(body)["resolved"], json.loads((self.council / "models.json").read_text(encoding="utf-8"))["resolved"])

    def test_what_is_set_for_packages_reaches_the_mirror_and_an_entry_that_means_nothing_is_refused_by_its_place(self):
        self.signer = self.pin()
        cloud = routing.DEFAULTS["cloud"]
        for packages, words in (({"general": {"answers": 4}}, "routing.cloud.packages.general.answers must be"), ({"orders": {"walle-tv": {"store": "github"}}}, "routing.cloud.packages.orders.walle-tv.store is no setting"), ("all", "routing.cloud.packages is an object")):
            with self.subTest(packages=packages):
                status, _, body = self.post_json("/api/settings", {**self.changed(with_routing(cloud={**cloud, "packages": packages})), "proof": None}, self.guard(self.host))
                self.assertEqual(status, 400)
                self.assertIn(words, body.decode("utf-8"))
        packages = {"general": {"keep_days": 9}, "repositories": {"o/r": {}}, "orders": {}}
        self.assertEqual(self.signed_save(with_routing(cloud={**cloud, "packages": packages}))[0], 200)
        self.assertEqual(json.loads((self.council / routing.ROUTING).read_text(encoding="utf-8"))["cloud"]["packages"], packages)
        self.assertEqual(self.signed_save(with_routing(cloud=cloud))[0], 200)
        self.assertNotIn("packages", json.loads((self.council / routing.ROUTING).read_text(encoding="utf-8"))["cloud"])

    def test_a_spawn_log_in_the_hubs_durable_root_moves_route_py_and_the_hubs_models_alike_whatever_the_hubs_home(self):
        empty = self.agreement()
        rows = runs("judgement", "deep", 20, "ok") + runs("judgement", "fast", 20, "ok") + runs("lookup", "fast", 20, "rework")
        self.log.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        self.httpd.hub.mirror_models()
        found = self.agreement()
        self.assertFalse({key: pair for key, pair in found.items() if pair[0] != pair[1]})
        self.assertTrue(all(found[(name, "claude-code", ())] != empty[(name, "claude-code", ())] for name in ("judgement", "lookup")), (found, empty))
        self.assertEqual(len(self.httpd.hub.spawn_lines()), len(rows))

    def test_a_fresh_hub_leaves_every_class_to_the_matrix_so_a_downgrade_reaches_route_py(self):
        matrix = json.loads(MATRIX.read_text(encoding="utf-8"))
        self.assertEqual(json.loads((self.council / routing.ROUTING).read_text(encoding="utf-8"))["general"]["classes"], {})
        matrix["classes"]["verify"]["tier"] = "balanced"
        downgraded = self.council.parent / "matrix.json"
        downgraded.write_text(json.dumps(matrix), encoding="utf-8")
        tiers = json.loads((self.council / "models.json").read_text(encoding="utf-8"))["tiers"]["claude-code"]
        self.assertEqual(tiers[matrix["hub_tiers"]["balanced"]], "")
        self.assertEqual(self.route_model("verify", "claude-code", "--matrix", str(downgraded)), matrix["adapters"]["claude-code"]["tiers"]["balanced"])

    def test_a_tier_no_work_class_uses_reaches_route_py_from_the_tier_table_the_models_page_edits(self):
        self.signer = self.pin()
        setting = copy.deepcopy(routing.DEFAULTS)
        setting["general"]["classes"] = {**{name: {"tier": "deep"} for name in ("review-lens", "review-standards", "review-skeptic")}, "spec-fix": {"tier": "fast"}, "language": {"tier": "fast"}}
        setting["packages"] = {"t1": {"tier": "balanced"}}
        models = copy.deepcopy(modelmap.DEFAULTS)
        models["tiers"]["claude-code"]["standard"] = "sonnet-next"
        models["tiers"]["codex"]["standard"] = "gpt-5"
        status, body = self.signed_save(setting, models=models)
        self.assertEqual(status, 200, body)
        resolved = json.loads((self.council / "models.json").read_text(encoding="utf-8"))["resolved"]
        self.assertNotIn("standard", {harnesses["claude-code"]["tier"] for harnesses in resolved.values()})
        self.assertEqual((self.route_model("judgement", "claude-code", "--package", "t1"), self.route_model("judgement", "codex", "--package", "t1")), ("sonnet-next", "gpt-5"))

    def test_the_view_shows_the_matrix_with_live_numbers_and_the_mirror_holds_the_defaults(self):
        rows = [{"kind": "run", "session": "s1", "description": f"d{index}", "task": f"d{index}", "task_class": "lookup", "tier": "fast", "minutes": 2, "tokens": 100 if index else "unknown",
                 "outcome": "ok" if index < 3 else "rework"} for index in range(4)]
        self.log.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        view = self.view()
        self.assertEqual(view["setting"], routing.DEFAULTS)
        self.assertEqual(set(view["matrix"]["classes"]), set(json.loads(MATRIX.read_text(encoding="utf-8"))["classes"]))
        self.assertEqual(list(view["defaults"]), [*view["matrix"]["classes"], *routing.INTERNAL])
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
        classes = with_class("lookup", tier="balanced", effort="medium")["general"]["classes"]
        setting = with_routing(
            general={"point": {"quality": 20, "speed": 30, "tokens": 50}, "mode": "parallel", "lanes": 3, "classes": classes},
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
        self.assertIn("where: local", self.resolve("judgement", "--harness", "claude-code", "--files", str(clean), "--package", "t1"))
        setting = with_routing(cloud={"start": "operator-row", "repos": [], "confirmed": {}, "secrets": [*routing.SECRET_RULES, "**/main.py"]})
        status, body = self.signed_save(setting)
        self.assertEqual(status, 200, body)
        self.assertIn("where: local", self.resolve("judgement", "--harness", "claude-code", "--files", str(clean), "--package", "t2"))
        audit = self.view()["audit"]
        self.assertEqual([(line["task"], line["where"], line["rule"]) for line in audit], [("t1", "local", "branch"), ("t2", "local", "**/main.py")])

    def test_a_recorded_cloud_session_reaches_the_state_for_the_avatar(self):
        env = {"AGENTS_COUNCIL_ROOT": str(self.council), "HOME": str(self.council.parent)}
        done = subprocess.run([sys.executable, "-I", str(ROUTE_PY), "session", "t1", "--harness", "claude-code", "--agent", "Scout", "--url", "https://claude.ai/code/session_01abc"],
                              capture_output=True, text=True, env=env, check=False)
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
