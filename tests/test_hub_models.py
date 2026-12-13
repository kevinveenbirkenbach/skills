from __future__ import annotations

import copy
import dataclasses
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from hub_case import HubCase
from hub_engines import write_engines
from hub_support import HUB, server
from kvb_orchestrator import modelmap, speechservice
from kvb_orchestrator.engines import Speech
from kvb_orchestrator.settings import Settings

MODELS_PY = HUB.parent / "skills" / "kvb-org-perform" / "scripts" / "models.py"
TABLE = json.dumps({
    "classes": {"lookup": {"tier": "balanced", "effort": "medium", "pin": None}, "judgement": {"tier": "deep", "effort": "high", "pin": None}},
    "adapters": {"claude-code": {"tiers": {"balanced": "sonnet", "deep": "inherit"}, "efforts": {"medium": "medium", "high": "inherit"}}},
})
PRICES = {"families": {"opus": {"input": 15, "output": 75}, "sonnet": {"input": 3, "output": 15}, "haiku": {"input": 1, "output": 5}}}
REVIEW = {"lines": 400, "harnesses": {"claude-code": {"models": ["opus"], "lenses": {"small": {"reviewer": "opus"}, "full": {"standards": "opus"}}}}}
MODELS = {
    "purposes": {
        "lookup": {"tier": "fast", "effort": "low"}, "mechanical-edit": {"tier": "fast", "effort": "low"}, "judgement": {"tier": "deep", "effort": "high"},
        "review-small": {"tier": "standard", "effort": "low"}, "review-full": {"tier": "deep", "effort": "high"}, "score-fill": {"tier": "fast", "effort": "low"},
        "language": {"tier": "deep", "effort": "low"}, "speech": {"tier": "local", "effort": "low"},
    },
    "tiers": {
        "claude-code": {"standard": "sonnet", "deep": "opus", "local": ""},
        "codex": {"fast": "", "standard": "", "deep": "", "local": ""},
        "litellm": {"fast": "", "standard": "", "deep": "ollama/qwen3", "local": ""},
    },
}


class TestPerformSource(unittest.TestCase):
    def test_the_matrix_classes_resolve_through_the_claude_code_adapter_with_inherit_as_default_and_a_missing_file_is_empty(self):
        matrix = Path(tempfile.mkdtemp()) / "matrix.json"
        matrix.write_text(TABLE, encoding="utf-8")
        self.assertEqual(modelmap.perform_source(matrix), {"lookup": {"model": "sonnet", "effort": "medium"}, "judgement": {"model": "default", "effort": "default"}})
        self.assertEqual(modelmap.perform_source(matrix.with_name("none.json")), {})

    def test_a_pinned_class_names_its_pin(self):
        matrix = Path(tempfile.mkdtemp()) / "matrix.json"
        data = json.loads(TABLE)
        data["classes"]["judgement"]["pin"] = "opus"
        matrix.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(modelmap.perform_source(matrix)["judgement"]["model"], "opus")


class TestDiscoveryOverFixtureSources(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.engines = write_engines(self.base)
        self.skills = self.base / "skills"
        (self.skills / modelmap.PERFORM_SKILL).parent.mkdir(parents=True)
        (self.skills / modelmap.PERFORM_SKILL).write_text(TABLE, encoding="utf-8")

    def discovered(self, language: str, engines: server.Engines) -> list[dict]:
        """Args:
            language: the model the hub's language model environment names.
            engines: the speech engines the hub runs.

        Returns:
            The discovered rows over the fixture's prices, models.json,
            kvb-org-route matrix, review lenses, language model and engines.
        """
        file = self.base / "settings.json"
        file.write_text(json.dumps({"models": MODELS, "review": REVIEW}), encoding="utf-8")
        found = modelmap.ModelMap()
        found.prices = lambda: PRICES
        found.scripts = SimpleNamespace(skills=self.skills)
        found.settings = Settings(file)
        found.model = server.Model(url="", model=language, key="")
        found.speech = Speech(engines, self.base / "tts")
        return found.discovered()

    def test_every_fixture_source_shows_its_model_and_deviates_only_where_models_json_resolves_another(self):
        self.assertEqual(by_purpose(self.discovered("qwen3", self.engines)), {
            "lookup": [("sonnet", "haiku low", True, True)],
            "judgement": [("default", "opus high", False, True)],
            "review-small": [("opus", "sonnet", True, True)],
            "review-full": [("opus", "opus", False, True)],
            "language": [("qwen3", "kvb-deep", True, False)],
            "speech": [("en_US-test-high", "", False, False), ("ggml-small-q8_0.bin", "", False, False)],
        })

    def test_a_hub_language_model_naming_the_gateway_alias_of_its_tier_does_not_deviate(self):
        self.assertEqual(by_purpose(self.discovered("kvb-deep", self.engines))["language"], [("kvb-deep", "kvb-deep", False, False)])

    def test_the_speech_rows_carry_the_local_engines_models_and_with_the_service_set_up_the_models_the_service_is_asked_for(self):
        local = [row["model"] for row in self.discovered("qwen3", self.engines) if row["purpose"] == "speech"]
        self.assertEqual(local, ["en_US-test-high", "ggml-small-q8_0.bin"])
        service = speechservice.Service(url="https://speech.example/v1", key="")
        asked = []
        formed = speechservice.form

        def form(fields: dict[str, str], name: str, wav: bytes) -> tuple[bytes, str]:
            asked.append(fields["model"])
            return formed(fields, name, wav)

        def post(_service: speechservice.Service, path: str, body: bytes, kind: str, limit: int) -> bytes:
            if kind == "application/json":
                asked.append(json.loads(body)["model"])
                return b"RIFF"
            return b'{"text": ""}'

        with mock.patch.object(speechservice, "form", form), mock.patch.object(speechservice.Service, "post", post):
            service.speak("v", "x")
            service.hear(b"RIFF")
        rows = [row for row in self.discovered("qwen3", dataclasses.replace(self.engines, service=service)) if row["purpose"] == "speech"]
        self.assertEqual([row["model"] for row in rows], asked)


def by_purpose(rows: list[dict]) -> dict[str, list[tuple[str, str, bool, bool]]]:
    """Returns:
        Per purpose its rows as (model, resolved, deviates, adoptable), sorted.
    """
    found: dict[str, list[tuple[str, str, bool, bool]]] = {}
    for row in rows:
        found.setdefault(row["purpose"], []).append((row["model"], row["resolved"], row["deviates"], row["adoptable"]))
    return {purpose: sorted(listed) for purpose, listed in found.items()}


class TestHubModels(HubCase):
    def models(self) -> dict:
        status, _, body = self.get("/api/models")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def save(self, models: object) -> int:
        current = self.snapshot()["settings"]
        return self.post_json("/api/settings", {**current, "models": models, "proof": None}, self.guard(self.host))[0]

    def test_the_hub_mirrors_at_start_and_the_api_shows_every_source_without_a_deviation(self):
        mirrored = json.loads((self.council / modelmap.MODELS).read_text(encoding="utf-8"))
        view = self.models()
        self.assertEqual(view["config"], modelmap.DEFAULTS)
        self.assertEqual(mirrored["resolved"], view["resolved"])
        sources = {(row["source"], row["purpose"]): row["deviates"] for row in view["discovered"]}
        self.assertLessEqual({(modelmap.PERFORM_LABEL, "lookup"), (modelmap.PERFORM_LABEL, "judgement"), ("review lenses small.reviewer", "review-small"), ("review lenses full.standards", "review-full")}, set(sources))
        self.assertEqual(sum(purpose == "speech" for _, purpose in sources), 2)
        self.assertFalse(any(sources.values()), sources)

    def test_a_saved_change_rewrites_the_file_the_cli_reads_and_shows_the_lens_as_a_deviation(self):
        changed = copy.deepcopy(modelmap.DEFAULTS)
        changed["purposes"]["review-small"] = {"tier": "standard", "effort": "medium"}
        changed["tiers"]["litellm"]["deep"] = "ollama/qwen3"
        self.assertEqual(self.save(changed), 200)
        file = self.council / modelmap.MODELS
        run = [sys.executable, "-I", str(MODELS_PY)]
        found = subprocess.run([*run, "resolve", "review-small", "--harness", "claude-code", "--file", str(file)], capture_output=True, text=True, check=False)
        self.assertEqual(found.stdout, "sonnet\tmedium\tstandard\n", found.stderr)
        litellm = subprocess.run([*run, "render", "litellm", "--file", str(file)], capture_output=True, text=True, check=False)
        self.assertEqual(json.loads(litellm.stdout)["model_list"], [{"model_name": "kvb-deep", "litellm_params": {"model": "ollama/qwen3"}}])
        [lens] = [row for row in self.models()["discovered"] if row["source"] == "review lenses small.reviewer"]
        self.assertEqual((lens["value"], lens["resolved"], lens["deviates"]), ("haiku", "sonnet", True))

    def test_a_bad_setting_is_refused_and_leaves_the_file_alone(self):
        file = self.council / modelmap.MODELS
        before = file.read_bytes()
        bad = copy.deepcopy(modelmap.DEFAULTS)
        bad["purposes"]["lookup"]["tier"] = "huge"
        self.assertEqual(self.save(bad), 400)
        self.assertEqual(file.read_bytes(), before)
        self.assertEqual(self.models()["config"], modelmap.DEFAULTS)


if __name__ == "__main__":
    unittest.main()
