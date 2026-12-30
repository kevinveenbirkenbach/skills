from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import AbstractContextManager
from pathlib import Path

from hub_support import HUB
from kvb_orchestrator import modelmap, routing
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.skill_scripts import script_module

MODELS_PY = HUB.parent / "skills" / "kvb-org-perform" / "scripts" / "models.py"
MATRIX = json.loads((HUB.parent / "skills" / "kvb-org-route" / "matrix.json").read_text(encoding="utf-8"))
ROUTE = script_module(HUB.parent / "skills" / routing.ROUTE_SCRIPT)
NO_CODEX = {"fast": "", "standard": "", "deep": ""}
PRICES = {"families": {"big": {"input": 4, "output": 20}, "tiny": {"input": 0.1, "output": 0.5}, "mid": {"input": 2, "output": 10}}}


def config(**tiers: dict) -> dict:
    found = copy.deepcopy(modelmap.DEFAULTS)
    for owner, mapping in tiers.items():
        found["tiers"][owner.replace("_", "-")].update(mapping)
    return found


def setting(**cells: dict) -> dict:
    found = copy.deepcopy(routing.DEFAULTS)
    found["general"]["classes"] = {name.replace("_", "-"): cell for name, cell in cells.items()}
    return found


def resolve(data: dict, routing: dict, route: object) -> dict:
    return modelmap.resolved(modelmap.filled(modelmap.tier_table(data, PRICES), MATRIX), routing, MATRIX, route, modelmap.no_runs)


def mirrored(data: dict, route: object) -> dict:
    table = resolve(data, setting(), route)
    return {"resolved": table, "tiers": modelmap.tier_table(data, PRICES), "litellm": modelmap.litellm_aliases(data), "codex": modelmap.codex_profiles(table, ROUTE.EFFECTIVE.INHERIT)}


def without_codex() -> AbstractContextManager:
    """Returns:
        A patch under which the matrix names no codex model either.
    """
    tiers = MATRIX["adapters"]["codex"]["tiers"]
    return unittest.mock.patch.dict(tiers, dict.fromkeys(tiers, ""))


def failed_lookups(task_class: str) -> list[dict]:
    """Returns:
        Twenty failed lookup tasks on fast, which move lookup to the top
        tier; no task of another class.
    """
    return [{"tier": "fast", "minutes": 1.0, "tokens": 1000, "ok": False}] * 20 if task_class == "lookup" else []


class TestResolver(unittest.TestCase):
    def test_fast_is_the_cheapest_family_and_the_other_tiers_come_from_the_map(self):
        self.assertEqual(modelmap.cheapest(PRICES), "tiny")
        with without_codex():
            table = resolve(config(codex=NO_CODEX, claude_code={"deep": "big"}), setting(), None)
        self.assertEqual(table["lookup"]["claude-code"], {"tier": "fast", "effort": "low", "model": "tiny"})
        self.assertEqual(table["judgement"]["claude-code"]["model"], "big")
        self.assertEqual(table["judgement"]["codex"]["model"], "")

    def test_a_tier_the_hub_leaves_empty_follows_one_edit_of_the_matrix_and_one_it_sets_does_not(self):
        tiers = MATRIX["adapters"]["claude-code"]["tiers"]
        for route in (ROUTE, None):
            for edited in ("mid", "big"):
                with self.subTest(router=route is not None, edited=edited), unittest.mock.patch.dict(tiers, {"balanced": edited, "deep": edited}):
                    table = resolve(config(claude_code={"deep": "own"}), setting(), route)
                    self.assertEqual((table["review-standards"]["claude-code"]["model"], table["review-blocker"]["claude-code"]["model"]), (edited, "own"))
        self.assertEqual(modelmap.filled(modelmap.tier_table(config(), PRICES), {}), modelmap.tier_table(config(), PRICES))

    def test_gateway_harnesses_use_the_alias_only_once_litellm_maps_the_tier(self):
        self.assertEqual(resolve(config(), setting(), None)["judgement"]["hermes"]["model"], "")
        table = resolve(config(litellm={"deep": "ollama/qwen3"}), setting(), None)
        self.assertEqual({harness: table["judgement"][harness]["model"] for harness in modelmap.VIA_GATEWAY}, dict.fromkeys(modelmap.VIA_GATEWAY, "kvb-deep"))

    def test_each_purpose_follows_its_work_class_and_review_lens_gives_its_small_and_full_review(self):
        table = resolve(config(claude_code={"standard": "sonnet"}), setting(lookup={"tier": "balanced", "effort": "medium"}, review_lens={"small": {"tier": "deep", "effort": "high"}}), None)
        self.assertEqual(list(table), list(routing.work_purposes(routing.class_cells(MATRIX, {}))))
        self.assertEqual((table["lookup"]["codex"]["tier"], table["lookup"]["codex"]["effort"]), (MATRIX["hub_tiers"]["balanced"], "medium"))
        self.assertEqual({purpose: table[purpose]["claude-code"] for purpose in ("review-small", "review-full")},
                         {"review-small": {"tier": "deep", "effort": "high", "model": "opus"}, "review-full": {"tier": "standard", "effort": "medium", "model": "sonnet"}})

    def test_an_agent_class_takes_the_adapters_inherit_a_tier_without_model_stays_unset_and_a_hub_class_takes_the_tier_table_alone(self):
        with unittest.mock.patch.dict(MATRIX["adapters"]["claude-code"]["tiers"], {"deep": ROUTE.EFFECTIVE.INHERIT}), without_codex():
            table = resolve(config(claude_code={"standard": "", "deep": "opus"}, codex=NO_CODEX), setting(language={"tier": "deep"}, verify={"tier": "balanced"}), ROUTE)
        self.assertEqual((table["judgement"]["claude-code"]["model"], table["language"]["claude-code"]["model"]), (ROUTE.EFFECTIVE.INHERIT, "opus"))
        self.assertEqual((table["verify"]["claude-code"]["model"], table["review-full"]["claude-code"]["model"]), (MATRIX["adapters"]["claude-code"]["tiers"]["balanced"],) * 2)
        self.assertEqual((table["judgement"]["codex"]["model"], table["judgement"]["n8n"]["model"]), ("", ""))

    def test_a_checked_class_resolves_on_its_start_tier_with_its_own_tier_as_red_on_every_harness(self):
        table = resolve(config(), setting(), ROUTE)
        checked = [name for name, cell in MATRIX["classes"].items() if cell["checked"]]
        self.assertEqual({purpose for purpose, harnesses in table.items() if any("red" in entry for entry in harnesses.values())}, set(checked))
        for name in checked:
            start = ROUTE.EFFECTIVE.start_tier(MATRIX["tiers"], MATRIX["classes"][name]["tier"], True, False)
            with self.subTest(name=name):
                self.assertEqual({entry["tier"] for entry in table[name].values()}, {MATRIX["hub_tiers"][start]})
                self.assertEqual({entry["red"]["tier"] for entry in table[name].values()}, {MATRIX["hub_tiers"][MATRIX["classes"][name]["tier"]]})

    def test_only_a_checked_class_carries_red_even_where_the_evidence_moves_an_unchecked_one(self):
        table = modelmap.resolved(modelmap.tier_table(config(), PRICES), setting(), MATRIX, ROUTE, failed_lookups)
        self.assertEqual(table["lookup"]["claude-code"]["tier"], MATRIX["hub_tiers"][MATRIX["tiers"][-1]])
        checked = {name for name, cell in MATRIX["classes"].items() if cell["checked"]}
        self.assertEqual({purpose for purpose, harnesses in table.items() if any("red" in entry for entry in harnesses.values())}, checked)

    def test_a_pin_sets_the_model_of_its_own_harness_only_and_every_other_harness_keeps_its_routed_model(self):
        data = config(codex={"fast": "gpt-mini"})
        claude = resolve(data, setting(lookup={"pin": "claude-code:opus"}), ROUTE)
        self.assertEqual((claude["lookup"]["claude-code"]["model"], claude["lookup"]["codex"]["model"]), ("opus", "gpt-mini"))
        self.assertIn('[profiles.kvb-lookup]\nmodel = "gpt-mini"', modelmap.codex_profiles(claude, ROUTE.EFFECTIVE.INHERIT))
        codex = resolve(data, setting(lookup={"pin": "codex:gpt-5"}), ROUTE)
        self.assertEqual((codex["lookup"]["codex"]["model"], codex["lookup"]["claude-code"]["model"]), ("gpt-5", "tiny"))

    def test_the_tier_table_holds_every_tier_of_every_harness_even_one_no_class_uses(self):
        data = config(codex={"standard": "gpt-5"}, litellm={"local": "ollama/llama3"})
        table = modelmap.tier_table(data, PRICES)
        self.assertEqual({harness: set(models) for harness, models in table.items()}, {harness: set(modelmap.TIERS) for harness in modelmap.HARNESSES})
        self.assertEqual((table["codex"]["standard"], table["hermes"]["local"], table["claude-code"]["fast"]), ("gpt-5", "kvb-local", "tiny"))
        resolved = resolve(data, setting(review_lens={"tier": "deep"}, review_standards={"tier": "deep"}, review_skeptic={"tier": "deep"}, spec_fix={"tier": "fast"}, language={"tier": "fast"}), ROUTE)
        self.assertNotIn("standard", {entry["tier"] for harnesses in resolved.values() for entry in harnesses.values()})

    def test_the_setting_accepts_the_defaults_and_refuses_each_bad_shape(self):
        self.assertEqual(modelmap.model_setting(modelmap.DEFAULTS), modelmap.DEFAULTS)
        with self.assertRaises(ToolError) as moved:
            modelmap.model_setting({**config(), "purposes": {"lookup": {"tier": "fast", "effort": "low"}}})
        self.assertIn("Rules › Routing", str(moved.exception))
        for raw in ([], {"purposes": {}}, {}, config(codex={"fast": "a b"}), config(codex={"turbo": "x"}), config(claude_code={"fast": "haiku"})):
            with self.subTest(raw=str(raw)[:80]), self.assertRaises(ToolError):
                modelmap.model_setting(raw)


class TestModelsCli(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.file = self.folder / "models.json"
        with without_codex():
            table = mirrored(config(codex={**NO_CODEX, "deep": "gpt-5"}, litellm={"fast": "ollama/llama3"}), None)
        self.file.write_text(json.dumps(table), encoding="utf-8")

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(MODELS_PY), *args, "--file", str(self.file)], capture_output=True, text=True, check=False)

    def test_resolve_prints_model_effort_and_tier(self):
        found = self.run_cli("resolve", "lookup", "--harness", "claude-code")
        self.assertEqual((found.returncode, found.stdout), (0, "tiny\tlow\tfast\n"))
        self.assertEqual(json.loads(self.run_cli("resolve", "judgement", "--harness", "codex", "--json").stdout), {"tier": "deep", "effort": "high", "model": "gpt-5"})

    def test_red_resolves_the_escalation_of_a_checked_class_and_any_other_purpose_as_it_is(self):
        self.file.write_text(json.dumps(mirrored(config(), ROUTE)), encoding="utf-8")
        start, red = (self.run_cli("resolve", "spec-fix", "--harness", "claude-code", *extra) for extra in ((), ("--red",)))
        self.assertEqual((start.returncode, red.returncode), (0, 0), start.stderr + red.stderr)
        self.assertNotEqual(start.stdout, red.stdout)
        self.assertEqual(red.stdout.split("\t")[2].strip(), MATRIX["hub_tiers"][MATRIX["classes"]["spec-fix"]["tier"]])
        self.assertEqual(self.run_cli("resolve", "lookup", "--harness", "claude-code", "--red").stdout, self.run_cli("resolve", "lookup", "--harness", "claude-code").stdout)

    def test_unknown_purpose_harness_unset_model_and_missing_file_exit_2(self):
        for args in (("resolve", "poetry", "--harness", "claude-code"), ("resolve", "lookup", "--harness", "vim"), ("resolve", "lookup", "--harness", "codex")):
            with self.subTest(args=args):
                found = self.run_cli(*args)
                self.assertEqual((found.returncode, found.stdout), (2, ""), found.stderr)
        with without_codex():
            self.file.write_text(json.dumps(mirrored(config(codex=NO_CODEX), ROUTE)), encoding="utf-8")
        for harness in ("codex", "hermes", "openclaw"):
            with self.subTest(routed=harness):
                found = self.run_cli("resolve", "judgement", "--harness", harness)
                self.assertEqual((found.returncode, found.stdout), (2, ""), found.stderr)
                self.assertIn(f"no {harness} model set for tier deep", found.stderr)
        self.file.unlink()
        self.assertEqual(self.run_cli("resolve", "lookup", "--harness", "claude-code").returncode, 2)

    def test_render_follows_the_file(self):
        self.assertIn('[profiles.kvb-judgement]\nmodel = "gpt-5"\nmodel_reasoning_effort = "high"', self.run_cli("render", "codex").stdout)
        self.assertEqual(json.loads(self.run_cli("render", "litellm").stdout), {"model_list": [{"model_name": "kvb-fast", "litellm_params": {"model": "ollama/llama3"}}]})
        with without_codex():
            self.file.write_text(json.dumps(mirrored(config(codex=NO_CODEX, litellm={"standard": "ollama/qwen3"}), ROUTE)), encoding="utf-8")
        self.assertEqual(self.run_cli("render", "codex").stdout, "\n")
        self.assertEqual(json.loads(self.run_cli("render", "litellm").stdout)["model_list"][0]["model_name"], "kvb-standard")


if __name__ == "__main__":
    unittest.main()
