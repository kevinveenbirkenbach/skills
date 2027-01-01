from __future__ import annotations

import copy
import functools
import importlib.util
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, REPO_ROOT
from kvb_orchestrator import bundles, harbour
from test_hub_sso import SUBJECT, SsoCase

SPEC = importlib.util.spec_from_file_location("harbour_models", REPO_ROOT / "scripts" / "harbour" / "models.py")
TOOL = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = TOOL
SPEC.loader.exec_module(TOOL)

FOLDER = HUB / harbour.MODEL_FOLDER
MANIFEST = FOLDER / harbour.MODELS
PLAN = REPO_ROOT / "docs" / "requirements" / "407-galaxy-asset-plan.md"
STYLE = REPO_ROOT / "docs" / "harbour-art" / "STYLE.md"
GROUND = 1e-3
CENTRE = 0.05
FIGURE = (1.5, 1.9)
ROWS = {"building": 2, "citadel": 3, "interior": 4, "machine": 5, "town": 6, "kit": 8, "figure": 9, "ship": 11, "station": 12}
HERO_CUTTER = "ship-hero-cutter"


def manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


@functools.cache
def measured(name: str) -> dict:
    return TOOL.measure(FOLDER / f"{name}.glb")


def planned() -> dict[int, int]:
    """Returns:
        Per row of the 407 credit table, how many models it plans.
    """
    return {int(row): int(count) for row, count in re.findall(r"^\| (\d+) \| [^|]+\| (\d+) (?:models|figures) \|", PLAN.read_text(encoding="utf-8"), re.MULTILINE)}


def row_of(name: str) -> int:
    kind = name.split("-", 1)[0]
    return 7 if kind == "town" and name.endswith(("-site", "-damaged")) else ROWS[kind]


def luminance(colour: list[float]) -> float:
    return 0.2126 * colour[0] + 0.7152 * colour[1] + 0.0722 * colour[2]


def lamp_luminance() -> float:
    """Returns:
        The linear luminance of the brightest lamp colour of the style
        guide's palette.
    """
    found = re.findall(r"^\| Lamp [^|]+\| `#([0-9A-F]{6})` \|", STYLE.read_text(encoding="utf-8"), re.MULTILINE)
    channels = [[int(code[index:index + 2], 16) / 255 for index in (0, 2, 4)] for code in found]
    return max(luminance([value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in colour]) for colour in channels)


def files(data: dict, folder: Path) -> dict[str, list[str]]:
    """Returns:
        {unlisted, missing, changed}: GLBs of the folder the manifest does
        not list, listed ones the folder lacks, and those whose bytes no
        longer carry the listed digest.
    """
    present = {path.stem: TOOL.digest(path) for path in folder.glob("*.glb")}
    listed = {model["name"]: model["digest"] for model in data["models"]}
    return {"unlisted": sorted(set(present) - set(listed)), "missing": sorted(set(listed) - set(present)),
            "changed": sorted(name for name in set(present) & set(listed) if present[name] != listed[name])}


def placement(model: dict, box: dict) -> list[str]:
    """Args:
        model: a manifest entry.
        box: its measure() result.

    Returns:
        What breaks the class rules: a building, interior, machine or
        station not standing at height 0 centred on the origin, a figure
        outside FIGURE, more triangles than the class budget, or a size,
        triangle count or lamp count other than the manifest's.
    """
    problems = []
    low, high = box["low"], box["high"]
    if model["class"] in TOOL.GROUNDED and (abs(low[1]) > GROUND or abs(low[0] + high[0]) / 2 > CENTRE or abs(low[2] + high[2]) / 2 > CENTRE):
        problems.append("ground")
    if model["class"] == "figure" and not FIGURE[0] <= high[1] - low[1] <= FIGURE[1]:
        problems.append("height")
    if box["triangles"] > TOOL.BUDGETS[model["class"]]:
        problems.append("budget")
    if box["triangles"] != model["triangles"] or [round(value, 3) for value in box["size"]] != model["size"]:
        problems.append("measure")
    if model["lamps"] != sum(1 for mesh in box["meshes"] if mesh.startswith(TOOL.LAMP)):
        problems.append("lamps")
    return problems


def glare(box: dict, limit: float) -> list[str]:
    """Returns:
        The materials outside lamp meshes that glow, or whose plain colour
        is brighter than limit.
    """
    return [material["name"] for material in box["materials"] if not all(mesh.startswith(TOOL.LAMP) for mesh in material["meshes"]) and
            (max(material["emissive"]) > 0 or (not material["textured"] and luminance(material["base"]) > limit))]


class TestModelManifest(unittest.TestCase):
    def test_every_model_of_the_job_file_is_listed_and_each_row_has_its_planned_count(self):
        names = {model["name"] for model in manifest()["models"]}
        self.assertEqual(names, set(TOOL.sources(json.loads(TOOL.JOBS.read_text(encoding="utf-8")))))
        counts: dict[int, int] = {}
        for name in names - {HERO_CUTTER}:
            counts[row_of(name)] = counts.get(row_of(name), 0) + 1
        plan = planned()
        self.assertEqual(counts, {row: plan[row] for row in counts})
        self.assertEqual(set(counts), {2, 3, 4, 5, 6, 7, 8, 9, 11, 12})

    def test_every_entry_names_class_digest_triangles_size_and_its_source_jobs(self):
        made = TOOL.sources(json.loads(TOOL.JOBS.read_text(encoding="utf-8")))
        for model in manifest()["models"]:
            with self.subTest(model=model["name"]):
                self.assertTrue(re.fullmatch(harbour.NAME, model["name"]))
                self.assertIn(model["class"], TOOL.BUDGETS)
                self.assertEqual(len(model["digest"]), harbour.DIGEST)
                self.assertEqual(len(model["size"]), 3)
                self.assertGreater(model["triangles"], 0)
                self.assertEqual(model["jobs"], made[model["name"]]["jobs"])

    def test_every_listed_file_exists_with_its_digest_and_none_is_unlisted(self):
        self.assertEqual(files(manifest(), FOLDER), {"unlisted": [], "missing": [], "changed": []})

    def test_negative_control_a_dropped_a_stray_and_a_changed_model_are_each_found(self):
        names = sorted(model["name"] for model in manifest()["models"])
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            for name in (names[0], names[-1]):
                shutil.copy(FOLDER / f"{name}.glb", folder)
            (folder / "stray.glb").write_bytes(b"glTF")
            with (folder / f"{names[-1]}.glb").open("ab") as handle:
                handle.write(b"\0")
            found = files(manifest(), folder)
        self.assertEqual(found["unlisted"], ["stray"])
        self.assertEqual(found["changed"], [names[-1]])
        self.assertEqual(len(found["missing"]), len(names) - 2)

    def test_each_of_the_six_town_buildings_exists_finished_under_construction_and_damaged(self):
        listed = {model["name"]: model.get("state") for model in manifest()["models"]}
        for building, names in TOOL.town_names().items():
            with self.subTest(building=building):
                self.assertEqual({name: listed.get(name) for name in names}, dict(zip(names, TOOL.STATES, strict=True)))


class TestModelFiles(unittest.TestCase):
    def test_every_model_stands_measured_and_inside_its_class_budget(self):
        for model in manifest()["models"]:
            with self.subTest(model=model["name"]):
                self.assertEqual(placement(model, measured(model["name"])), [])

    def test_negative_control_a_lifted_an_offset_a_tall_and_an_overbuilt_model_are_found(self):
        models = {model["class"]: model for model in manifest()["models"]}
        building = models["building"]
        lifted = copy.deepcopy(measured(building["name"]))
        lifted["low"][1] += 0.5
        lifted["low"][0] += 0.2
        self.assertIn("ground", placement(building, lifted))
        figure = models["figure"]
        tall = copy.deepcopy(measured(figure["name"]))
        tall["high"][1] = tall["low"][1] + 2.0
        self.assertEqual(placement(figure, tall), ["height"])
        heavy = copy.deepcopy(measured(building["name"]))
        heavy["triangles"] = TOOL.BUDGETS["building"] + 1
        self.assertEqual(placement(building, heavy), ["budget", "measure"])

    def test_a_model_with_lamps_has_lamp_meshes_and_nothing_else_glows_or_outshines_the_lamps(self):
        limit = lamp_luminance()
        self.assertTrue(any(model["lamps"] for model in manifest()["models"]))
        for model in manifest()["models"]:
            with self.subTest(model=model["name"]):
                self.assertEqual(glare(measured(model["name"]), limit), [])

    def test_negative_control_a_glowing_body_or_a_bright_plain_material_is_found(self):
        box = copy.deepcopy(measured(next(model["name"] for model in manifest()["models"] if model["lamps"])))
        body = next(material for material in box["materials"] if not any(mesh.startswith(TOOL.LAMP) for mesh in material["meshes"]))
        body["emissive"] = [0.5, 0.5, 0.5]
        box["materials"].append({"name": "white", "meshes": ["body"], "emissive": [0.0, 0.0, 0.0], "base": [1.0, 1.0, 1.0, 1.0], "textured": False})
        self.assertEqual(glare(box, lamp_luminance()), [body["name"], "white"])

    def test_every_figure_carries_the_ten_clips_by_name_on_one_skeleton(self):
        figures = [model for model in manifest()["models"] if model["class"] == "figure"]
        self.assertEqual(len(figures), 6)
        for model in figures:
            with self.subTest(model=model["name"]):
                self.assertEqual(measured(model["name"])["animations"], list(TOOL.CLIPS))
                self.assertEqual(model["clips"], list(TOOL.CLIPS))

    def test_negative_control_joints_that_disagree_on_the_rest_pose_are_refused(self):
        document = {"nodes": [{"translation": [0, 0, 0]}, {"translation": [0, 1, 0]}], "scenes": [{"nodes": [0, 1]}]}
        with self.assertRaises(ValueError):
            TOOL.bind(document, b"", {"joints": [0, 1]}, TOOL.worlds(document))


def model_url(hashed: str, name: str) -> str:
    return f"/harbour/models/{hashed}/{name}.glb"


def first() -> dict:
    return manifest()["models"][0]


class TestModelRoute(HubCase):
    def test_a_listed_model_comes_from_the_hubs_own_files_immutable(self):
        model = first()
        status, headers, body = self.get(model_url(model["digest"], model["name"]))
        self.assertEqual(status, 200, body)
        self.assertEqual(headers["content-type"], harbour.GLB)
        self.assertEqual(headers["cache-control"], bundles.CACHE)
        self.assertEqual(harbour.digest(body), model["digest"])
        self.assertEqual(body, (FOLDER / model["file"]).read_bytes())

    def test_negative_control_another_digest_an_unlisted_name_a_path_or_another_type_is_404(self):
        model = first()
        hashed = model["digest"]
        flipped = ("0" if hashed[0] != "0" else "1") + hashed[1:]
        for path in (model_url(flipped, model["name"]), model_url(hashed, "no-such-model"), model_url(hashed, "../templates/app"), f"/harbour/models/{hashed}/{model['name']}.gltf"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[0], 404)

    def test_a_listed_model_missing_or_changed_on_disk_is_404_and_breaks_nothing_else(self):
        model = first()
        with tempfile.TemporaryDirectory() as scratch, mock.patch.object(harbour, "model_folder", lambda templates: Path(scratch)):
            shutil.copy(MANIFEST, Path(scratch) / harbour.MODELS)
            self.assertEqual(self.get(model_url(model["digest"], model["name"]))[0], 404)
            (Path(scratch) / model["file"]).write_bytes((FOLDER / model["file"]).read_bytes() + b"\0")
            self.assertEqual(self.get(model_url(model["digest"], model["name"]))[0], 404)
            self.assertEqual(self.get("/api/state")[0], 200)


class TestModelGate(SsoCase):
    def test_models_hold_no_data_so_they_answer_without_a_session_while_the_api_stays_shut(self):
        self.configure()
        self.principal("Kevin", "internal", ["operator"], SUBJECT)
        model = first()
        self.assertEqual(self.read(model_url(model["digest"], model["name"]), None), 200)
        self.assertEqual(self.read(model_url("0" * harbour.DIGEST, model["name"]), None), 404)
        self.assertEqual(self.read("/api/state", None), 401)


if __name__ == "__main__":
    unittest.main()
