from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB
from kvb_orchestrator import modelmap
from kvb_orchestrator.errors import ToolError

MODELS_PY = HUB.parent / "skills" / "kvb-org-perform" / "scripts" / "models.py"
PRICES = {"families": {"big": {"input": 4, "output": 20}, "tiny": {"input": 0.1, "output": 0.5}, "mid": {"input": 2, "output": 10}}}


def config(**tiers: dict) -> dict:
    found = copy.deepcopy(modelmap.DEFAULTS)
    for owner, mapping in tiers.items():
        found["tiers"][owner.replace("_", "-")].update(mapping)
    return found


def mirrored(data: dict) -> dict:
    table = modelmap.resolved(data, PRICES)
    return {"resolved": table, "litellm": modelmap.litellm_aliases(data), "codex": modelmap.codex_profiles(table)}


class TestResolver(unittest.TestCase):
    def test_fast_is_the_cheapest_family_and_the_other_tiers_come_from_the_map(self):
        self.assertEqual(modelmap.cheapest(PRICES), "tiny")
        table = modelmap.resolved(config(), PRICES)
        self.assertEqual(table["lookup"]["claude-code"], {"tier": "fast", "effort": "low", "model": "tiny"})
        self.assertEqual(table["judgement"]["claude-code"]["model"], modelmap.DEFAULTS["tiers"]["claude-code"]["deep"])
        self.assertEqual(table["judgement"]["codex"]["model"], "")

    def test_gateway_harnesses_use_the_alias_only_once_litellm_maps_the_tier(self):
        self.assertEqual(modelmap.resolved(config(), PRICES)["judgement"]["hermes"]["model"], "")
        table = modelmap.resolved(config(litellm={"deep": "ollama/qwen3"}), PRICES)
        self.assertEqual({harness: table["judgement"][harness]["model"] for harness in modelmap.VIA_GATEWAY}, dict.fromkeys(modelmap.VIA_GATEWAY, "kvb-deep"))

    def test_the_setting_accepts_the_defaults_and_refuses_each_bad_shape(self):
        self.assertEqual(modelmap.model_setting(modelmap.DEFAULTS), modelmap.DEFAULTS)
        missing = config()
        del missing["purposes"]["speech"]
        bad_tier = config()
        bad_tier["purposes"]["lookup"]["tier"] = "huge"
        bad_effort = config()
        bad_effort["purposes"]["lookup"]["effort"] = "extreme"
        for raw in ([], {"purposes": {}}, missing, bad_tier, bad_effort, config(codex={"fast": "a b"}), config(codex={"turbo": "x"}), config(claude_code={"fast": "haiku"})):
            with self.subTest(raw=str(raw)[:80]), self.assertRaises(ToolError):
                modelmap.model_setting(raw)


class TestModelsCli(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.file = self.folder / "models.json"
        self.file.write_text(json.dumps(mirrored(config(codex={"deep": "gpt-5"}, litellm={"fast": "ollama/llama3"}))), encoding="utf-8")

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(MODELS_PY), *args, "--file", str(self.file)], capture_output=True, text=True, check=False)

    def test_resolve_prints_model_effort_and_tier(self):
        found = self.run_cli("resolve", "lookup", "--harness", "claude-code")
        self.assertEqual((found.returncode, found.stdout), (0, "tiny\tlow\tfast\n"))
        self.assertEqual(json.loads(self.run_cli("resolve", "judgement", "--harness", "codex", "--json").stdout), {"tier": "deep", "effort": "high", "model": "gpt-5"})

    def test_unknown_purpose_harness_unset_model_and_missing_file_exit_2(self):
        for args in (("resolve", "poetry", "--harness", "claude-code"), ("resolve", "lookup", "--harness", "vim"), ("resolve", "lookup", "--harness", "codex")):
            with self.subTest(args=args):
                found = self.run_cli(*args)
                self.assertEqual((found.returncode, found.stdout), (2, ""), found.stderr)
        self.file.unlink()
        self.assertEqual(self.run_cli("resolve", "lookup", "--harness", "claude-code").returncode, 2)

    def test_render_follows_the_file(self):
        self.assertIn('[profiles.kvb-judgement]\nmodel = "gpt-5"\nmodel_reasoning_effort = "high"', self.run_cli("render", "codex").stdout)
        self.assertEqual(json.loads(self.run_cli("render", "litellm").stdout), {"model_list": [{"model_name": "kvb-fast", "litellm_params": {"model": "ollama/llama3"}}]})
        self.file.write_text(json.dumps(mirrored(config(litellm={"standard": "ollama/qwen3"}))), encoding="utf-8")
        self.assertEqual(self.run_cli("render", "codex").stdout, "\n")
        self.assertEqual(json.loads(self.run_cli("render", "litellm").stdout)["model_list"][0]["model_name"], "kvb-standard")


if __name__ == "__main__":
    unittest.main()
