from __future__ import annotations

import copy
import hashlib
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
from kvb_orchestrator import exchange, harbour, vendorfiles

SPEC = importlib.util.spec_from_file_location("harbour_models_assets", REPO_ROOT / "scripts" / "harbour_models.py")
TOOL = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = TOOL
SPEC.loader.exec_module(TOOL)

THREE = HUB / "vendor" / "three"
VENDOR_FOLDER = "three/"
MODELS = HUB / harbour.MODEL_FOLDER
PAGE_MODELS = HUB / TOOL.PAGE
MESH = re.compile(r"body|lamp-\d+|signal-[a-z0-9-]+|face|plate|badge")
MISSING = "missing, run make vendor"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def manifest() -> dict:
    return json.loads((MODELS / harbour.MODELS).read_text(encoding="utf-8"))


def pin_breaks(folder: Path) -> list[str]:
    """Args:
        folder: a vendor/three folder holding PIN.json and the files it pins.

    Returns:
        What breaks the pin, "<file>: <check>" each: missing when make
        vendor has not fetched the file, sha256 when the file's bytes differ
        from the pin, rewrite when a pair's served text is not in the file
        exactly once, upstream when undoing the pairs does not give back the
        file of the verified npm tarball, unpinned for a file of the folder
        the pin does not list.
    """
    pin = json.loads((folder / "PIN.json").read_text(encoding="utf-8"))
    breaks = []
    for name, entry in pin["files"].items():
        if not (folder / name).is_file():
            breaks.append(f"{name}: {MISSING}")
            continue
        data = (folder / name).read_bytes()
        text = data.decode("utf-8")
        if sha256(data) != entry["sha256"]:
            breaks.append(f"{name}: sha256")
        for upstream, served in entry["rewrite"]:
            if text.count(served) != 1:
                breaks.append(f"{name}: rewrite")
            text = text.replace(served, upstream)
        if sha256(text.encode("utf-8")) != entry["upstream"]:
            breaks.append(f"{name}: upstream")
    present = {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()} - {"PIN.json"}
    return breaks + [f"{name}: unpinned" for name in sorted(present - set(pin["files"]))]


def fetched(path: Path) -> Path:
    """Returns:
        path; AssertionError naming make vendor when no file is there.
    """
    if not path.is_file():
        raise AssertionError(f"{path}: {MISSING}")
    return path


def served_three() -> dict[str, Path]:
    """Returns:
        Per name the hub serves under /vendor/, the vendored three.js file
        behind it.
    """
    return {name: fetched(HUB / "vendor" / path) for name, (path, _) in vendorfiles.VENDOR.items() if path.startswith(VENDOR_FOLDER)}


def stale(page: dict, data: dict) -> list[str]:
    """Returns:
        What the page manifest gets wrong against the manifest: "budgets"
        when its class budgets differ, else every model name whose entry is
        missing, extra or differs, else "order" when it lists the same
        entries in another order.
    """
    wanted = TOOL.page_manifest(data)
    if page["budgets"] != wanted["budgets"]:
        return ["budgets"]
    listed = {model["name"]: model for model in page["models"]}
    expected = {model["name"]: model for model in wanted["models"]}
    wrong = sorted(name for name in set(listed) | set(expected) if listed.get(name) != expected.get(name))
    return wrong or (["order"] if page["models"] != wanted["models"] else [])


def sizes(data: dict, folder: Path) -> list[str]:
    """Returns:
        The models whose file in folder is missing or holds another number
        of bytes than the manifest lists.
    """
    return [model["name"] for model in data["models"] if not (folder / model["file"]).is_file() or (folder / model["file"]).stat().st_size != model["bytes"]]


def mesh_breaks(name: str, meshes: list[str], listed: dict) -> list[str]:
    """Args:
        name: a model name.
        meshes: the mesh names of its GLB.
        listed: its manifest entry.

    Returns:
        What breaks the mesh names of 407 decision 5: a mesh named other
        than body, lamp-<n> or a run-time name (signal-*, face, plate,
        badge), or a manifest whose run-time meshes differ from the GLB's.
    """
    found = [f"{name}: {mesh}" for mesh in meshes if not MESH.fullmatch(mesh)]
    runtime = sorted(mesh for mesh in meshes if mesh in TOOL.RUNTIME or mesh.startswith(TOOL.SIGNAL))
    return found + ([f"{name}: runtime"] if runtime != listed["runtime"] else [])


def glb_meshes(name: str) -> list[str]:
    document, _ = TOOL.read_glb(MODELS / f"{name}.glb")
    return [mesh.get("name", "") for mesh in document.get("meshes", [])]


class TestThreePin(unittest.TestCase):
    def test_every_vendored_three_file_is_the_pinned_npm_file_up_to_its_documented_import_rewrite(self):
        self.assertEqual(pin_breaks(THREE), [])

    def test_negative_control_a_changed_byte_an_undocumented_edit_and_a_stray_file_are_each_found(self):
        name = "addons/loaders/GLTFLoader.js"
        with tempfile.TemporaryDirectory() as scratch:
            copied = Path(scratch) / "three"
            shutil.copytree(THREE, copied)
            data = bytearray(fetched(THREE / name).read_bytes())
            data[len(data) // 2] ^= 0x01
            (copied / name).write_bytes(bytes(data))
            self.assertEqual(pin_breaks(copied), [f"{name}: sha256", f"{name}: upstream"])
            edited = (THREE / name).read_bytes() + b"\nconsole.log('edited');\n"
            (copied / name).write_bytes(edited)
            pin = json.loads((copied / "PIN.json").read_text(encoding="utf-8"))
            pin["files"][name]["sha256"] = sha256(edited)
            (copied / "PIN.json").write_text(json.dumps(pin), encoding="utf-8")
            (copied / "addons" / "stray.js").write_text("export {};\n", encoding="utf-8")
            self.assertEqual(pin_breaks(copied), [f"{name}: upstream", "addons/stray.js: unpinned"])

    def test_negative_control_an_addon_make_vendor_has_not_fetched_is_found(self):
        name = "addons/utils/SkeletonUtils.js"
        with tempfile.TemporaryDirectory() as scratch:
            copied = Path(scratch) / "three"
            shutil.copytree(THREE, copied)
            fetched(copied / name).unlink()
            self.assertEqual(pin_breaks(copied), [f"{name}: {MISSING}"])


class TestVendorRoute(HubCase):
    def test_the_hub_serves_each_vendored_three_file_as_its_pinned_bytes_under_the_plain_csp(self):
        pin = json.loads((THREE / "PIN.json").read_text(encoding="utf-8"))
        for name, path in served_three().items():
            with self.subTest(name=name):
                status, headers, body = self.get(f"/vendor/{name}")
                self.assertEqual((status, headers["content-type"], headers["content-security-policy"]), (200, vendorfiles.SCRIPT_TYPE, exchange.PLAIN_CSP))
                self.assertEqual(sha256(body), pin["files"][path.relative_to(THREE).as_posix()]["sha256"])

    def test_negative_control_a_served_three_file_that_is_missing_fails_naming_make_vendor(self):
        with mock.patch.dict(vendorfiles.VENDOR, {"three-missing.js": ("three/addons/missing.js", vendorfiles.SCRIPT_TYPE)}), self.assertRaisesRegex(AssertionError, MISSING):
            served_three()

    def test_negative_control_the_upstream_names_the_folders_and_the_pin_are_not_served(self):
        for path in ("/vendor/GLTFLoader.js", "/vendor/three-gltf-loader", "/vendor/addons", "/vendor/PIN.json", "/vendor/three/addons/loaders/GLTFLoader.js"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[0], 404)


class TestPageManifest(unittest.TestCase):
    def test_the_page_manifest_is_the_projection_of_the_manifest_with_the_class_budgets(self):
        page = json.loads(PAGE_MODELS.read_text(encoding="utf-8"))
        self.assertEqual(stale(page, manifest()), [])

    def test_negative_control_a_stale_digest_a_dropped_model_a_swap_and_a_changed_budget_are_found(self):
        page = json.loads(PAGE_MODELS.read_text(encoding="utf-8"))
        changed = copy.deepcopy(page)
        changed["models"][0]["digest"] = "0" * harbour.DIGEST
        dropped = changed["models"].pop()
        self.assertEqual(stale(changed, manifest()), sorted([page["models"][0]["name"], dropped["name"]]))
        changed = copy.deepcopy(page)
        changed["models"][:2] = changed["models"][1::-1]
        self.assertEqual(stale(changed, manifest()), ["order"])
        changed = copy.deepcopy(page)
        changed["budgets"]["figure"] += 1
        self.assertEqual(stale(changed, manifest()), ["budgets"])

    def test_the_processing_writes_the_page_manifest_into_the_templates_beside_the_models(self):
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch) / harbour.MODEL_FOLDER
            folder.mkdir()
            first = manifest()["models"][0]["name"]
            shutil.copy(MODELS / f"{first}.glb", folder)
            jobs = json.loads(TOOL.JOBS.read_text(encoding="utf-8"))
            data = TOOL.manifest(folder, jobs)
            self.assertEqual((Path(scratch) / TOOL.PAGE).read_text(encoding="utf-8"), TOOL.page_text(TOOL.page_manifest(data)))
            self.assertEqual([model["name"] for model in data["models"]], [first])

    def test_the_page_manifest_takes_one_line_per_model_and_one_for_the_budgets(self):
        text = PAGE_MODELS.read_text(encoding="utf-8")
        page = json.loads(text)
        lines = len(TOOL.page_text(page).splitlines())
        self.assertEqual(TOOL.page_text(page), text)
        self.assertEqual(len(TOOL.page_text({**page, "models": page["models"][1:]}).splitlines()), lines - 1)
        self.assertEqual(len(TOOL.page_text({**page, "budgets": {}}).splitlines()), lines)
        self.assertEqual(json.loads(TOOL.page_text(page)), page)


class TestModelSizes(unittest.TestCase):
    def test_every_listed_file_holds_the_bytes_the_manifest_lists(self):
        self.assertEqual(sizes(manifest(), MODELS), [])

    def test_negative_control_a_grown_and_a_missing_file_are_found(self):
        data = manifest()
        first, last = data["models"][0], data["models"][-1]
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            for model in data["models"][:-1]:
                (folder / model["file"]).symlink_to(MODELS / model["file"])
            (folder / first["file"]).unlink()
            (folder / first["file"]).write_bytes((MODELS / first["file"]).read_bytes() + b"\0")
            self.assertEqual(sizes(data, folder), [first["name"], last["name"]])


class TestMeshNames(unittest.TestCase):
    def test_every_mesh_is_the_body_a_lamp_or_a_run_time_part_and_the_manifest_lists_the_run_time_parts(self):
        for model in manifest()["models"]:
            with self.subTest(model=model["name"]):
                self.assertEqual(mesh_breaks(model["name"], glb_meshes(model["name"]), model), [])

    def test_negative_control_a_stray_mesh_a_misnamed_lamp_and_an_unlisted_signal_are_found(self):
        model = next(one for one in manifest()["models"] if one["lamps"])
        meshes = [*glb_meshes(model["name"]), "Cube.001", "lamp_1", "signal-sail"]
        self.assertEqual(mesh_breaks(model["name"], meshes, model), [f"{model['name']}: Cube.001", f"{model['name']}: lamp_1", f"{model['name']}: runtime"])


class TestEveryModelRoute(HubCase):
    def test_every_listed_model_is_served_by_its_digest_and_refused_under_another(self):
        for model in manifest()["models"]:
            with self.subTest(model=model["name"]):
                status, _, body = self.get(f"/harbour/models/{model['digest']}/{model['name']}.glb")
                self.assertEqual((status, harbour.digest(body)), (200, model["digest"]))
                flipped = ("0" if model["digest"][0] != "0" else "1") + model["digest"][1:]
                self.assertEqual(self.get(f"/harbour/models/{flipped}/{model['name']}.glb")[0], 404)

    def test_negative_control_a_name_outside_the_manifest_is_refused_under_every_listed_digest(self):
        for model in manifest()["models"]:
            with self.subTest(model=model["name"]):
                self.assertEqual(self.get(f"/harbour/models/{model['digest']}/{model['name']}-far.glb")[0], 404)


if __name__ == "__main__":
    unittest.main()
