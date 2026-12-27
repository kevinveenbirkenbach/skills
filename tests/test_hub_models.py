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
from kvb_orchestrator import modelmap, routing, speechservice
from kvb_orchestrator.engines import Speech
from kvb_orchestrator.settings import Settings

MODELS_PY = HUB.parent / "skills" / "kvb-org-perform" / "scripts" / "models.py"
TABLE = json.dumps({
    "tiers": ["fast", "balanced", "deep"], "hub_tiers": {"fast": "fast", "balanced": "standard", "deep": "deep"},
    "classes": {"lookup": {"tier": "balanced", "effort": "medium", "pin": None, "agent": "local"}, "judgement": {"tier": "deep", "effort": "high", "pin": None, "agent": "cloud"}},
    "adapters": {"claude-code": {"tiers": {"balanced": "sonnet", "deep": "inherit"}, "efforts": {"medium": "medium", "high": "inherit"}}},
})
STALE_ROUTE = "from types import SimpleNamespace\n\nEFFECTIVE = SimpleNamespace(INHERIT='inherit')\n"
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
        "litellm": {"fast": "", "standard": "ollama/qwen3", "deep": "", "local": ""},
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

    def hub(self, language: str, engines: server.Engines) -> modelmap.ModelMap:
        """Args:
            language: the model the hub's language model environment names.
            engines: the speech engines the hub runs.

        Returns:
            A model map over the fixture's prices, models setting, kvb-org-route
            matrix, review lenses, language model and engines.
        """
        file = self.base / "settings.json"
        file.write_text(json.dumps({"models": MODELS, "review": REVIEW}), encoding="utf-8")
        found = modelmap.ModelMap()
        found.prices = lambda: PRICES
        found.scripts = SimpleNamespace(skills=self.skills)
        found.settings = Settings(file)
        found.council = self.base / "council"
        found.model = server.Model(url="", model=language, key="")
        found.speech = Speech(engines, self.base / "tts")
        return found

    def test_every_fixture_source_shows_its_model_and_deviates_only_where_models_json_resolves_another(self):
        self.assertEqual(by_purpose(self.hub("qwen3", self.engines).discovered()), {
            "lookup": [("sonnet", "sonnet medium", False)],
            "judgement": [("default", "opus high", False)],
            "language": [("qwen3", "kvb-standard", True)],
            "speech": [("en_US-test-high", "", False), ("ggml-small-q8_0.bin", "", False)],
        })

    def test_the_saved_purposes_are_dropped_on_load_and_every_class_follows_the_matrix(self):
        self.hub("qwen3", self.engines).discovered()
        held = Settings(self.base / "settings.json").get()
        self.assertEqual((held["models"], held["routing"]["general"]["classes"]), ({"tiers": MODELS["tiers"]}, {}))

    def test_skills_installed_before_the_work_classes_leave_the_tier_table_and_a_note_instead_of_failing(self):
        installed = json.loads(TABLE)
        for cell in installed["classes"].values():
            del cell["agent"]
            cell["where"] = "cloud"
        (self.skills / modelmap.PERFORM_SKILL).write_text(json.dumps(installed), encoding="utf-8")
        script = self.skills / routing.ROUTE_SCRIPT
        script.parent.mkdir(parents=True)
        script.write_text(STALE_ROUTE, encoding="utf-8")
        found = self.hub("qwen3", self.engines)
        found.mirror_models()
        view = found.models_view()
        self.assertEqual((view["note"], view["resolved"]["judgement"]["claude-code"]["model"]), (modelmap.STALE_ROUTER, MODELS["tiers"]["claude-code"]["deep"]))
        self.assertEqual(json.loads((found.council / modelmap.MODELS).read_text(encoding="utf-8"))["resolved"], view["resolved"])

    def test_a_hub_language_model_naming_the_gateway_alias_of_its_tier_does_not_deviate(self):
        self.assertEqual(by_purpose(self.hub("kvb-standard", self.engines).discovered())["language"], [("kvb-standard", "kvb-standard", False)])

    def test_the_speech_rows_carry_the_local_engines_models_and_with_the_service_set_up_the_models_the_service_is_asked_for(self):
        local = [row["model"] for row in self.hub("qwen3", self.engines).discovered() if row["purpose"] == "speech"]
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
        rows = [row for row in self.hub("qwen3", dataclasses.replace(self.engines, service=service)).discovered() if row["purpose"] == "speech"]
        self.assertEqual([row["model"] for row in rows], asked)


def by_purpose(rows: list[dict]) -> dict[str, list[tuple[str, str, bool]]]:
    """Returns:
        Per purpose its rows as (model, resolved, deviates), sorted.
    """
    found: dict[str, list[tuple[str, str, bool]]] = {}
    for row in rows:
        found.setdefault(row["purpose"], []).append((row["model"], row["resolved"], row["deviates"]))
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
        self.assertEqual(view["note"], "")
        for harness in ("hermes", "openclaw"):
            with self.subTest(unset=harness):
                done = subprocess.run([sys.executable, "-I", str(MODELS_PY), "resolve", "judgement", "--harness", harness, "--file", str(self.council / modelmap.MODELS)], capture_output=True, text=True, check=False)
                self.assertEqual((done.returncode, done.stdout), (2, ""), done.stderr)

    def test_a_saved_tier_table_rewrites_the_file_the_cli_reads_and_shows_the_lens_as_a_deviation(self):
        changed = copy.deepcopy(modelmap.DEFAULTS)
        changed["tiers"]["claude-code"]["standard"] = "sonnet-next"
        changed["tiers"]["litellm"]["deep"] = "ollama/qwen3"
        self.assertEqual(self.save(changed), 200)
        file = self.council / modelmap.MODELS
        run = [sys.executable, "-I", str(MODELS_PY)]
        found = subprocess.run([*run, "resolve", "review-full", "--harness", "claude-code", "--file", str(file)], capture_output=True, text=True, check=False)
        self.assertEqual(found.stdout, "sonnet-next\tmedium\tstandard\n", found.stderr)
        litellm = subprocess.run([*run, "render", "litellm", "--file", str(file)], capture_output=True, text=True, check=False)
        self.assertEqual(json.loads(litellm.stdout)["model_list"], [{"model_name": "kvb-deep", "litellm_params": {"model": "ollama/qwen3"}}])
        [lens] = [row for row in self.models()["discovered"] if row["source"] == "review lenses full.standards"]
        self.assertEqual((lens["value"], lens["resolved"], lens["deviates"]), (modelmap.DEFAULTS["tiers"]["claude-code"]["standard"], "sonnet-next", True))

    def test_a_models_setting_still_naming_purposes_or_a_bad_tier_table_is_refused_and_leaves_the_file_alone(self):
        file = self.council / modelmap.MODELS
        before = file.read_bytes()
        bad = copy.deepcopy(modelmap.DEFAULTS)
        bad["tiers"]["codex"]["fast"] = "a b"
        for models in ({**copy.deepcopy(modelmap.DEFAULTS), "purposes": {"lookup": {"tier": "standard", "effort": "low"}}}, bad):
            with self.subTest(models=sorted(models)):
                self.assertEqual(self.save(models), 400)
        self.assertEqual(file.read_bytes(), before)
        self.assertEqual(self.models()["config"], modelmap.DEFAULTS)


if __name__ == "__main__":
    unittest.main()
