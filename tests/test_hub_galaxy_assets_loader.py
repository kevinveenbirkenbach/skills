from __future__ import annotations

import functools
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_support import HUB
from kvb_orchestrator import handler, harbour, vendorfiles

ASSETS = HUB / "templates" / "harbour" / "galaxy" / "assets"
LOADER = ASSETS / "loader.js"
PAGE_MODELS = ASSETS / "models.json"
MODELS = HUB / harbour.MODEL_FOLDER
PIN = HUB / "vendor" / "three" / "PIN.json"
FIGURE = (1.5, 1.9)
GROUND = 1e-3
BITMAP = {"premultiplyAlpha": "none", "colorSpaceConversion": "none"}
PROBE = r"""
import {createRequire} from "node:module";
import {readFileSync} from "node:fs";
import {resolveObjectURL} from "node:buffer";
import {join} from "node:path";
import {pathToFileURL} from "node:url";

const [vendor, loaderFile, folder, manifestFile] = process.argv.slice(1);
const decoded = [];
const options = new Set();
let blobFetches = 0;
globalThis.self = globalThis;
globalThis.fetch = async () => {
  blobFetches += 1;
  throw new TypeError("Failed to fetch");
};
globalThis.Image = class {
  set src(link) {
    this.link = link;
  }
  async decode() {
    const bytes = new Uint8Array(await resolveObjectURL(this.link).arrayBuffer());
    decoded.push(bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff ? "jpeg" : "other");
  }
};
globalThis.createImageBitmap = async (image, given) => {
  options.add(JSON.stringify(given));
  return {width: 1, height: 1, closed: false, close() { this.closed = true; }};
};
const served = (name) => import(pathToFileURL(join(vendor, name)).href);
const THREE = await served("three.module.js");
const Loader = createRequire(pathToFileURL(loaderFile).href)(loaderFile);
const manifest = JSON.parse(readFileSync(manifestFile, "utf8"));
const requested = [];
const bytes = (name) => {
  const data = readFileSync(join(folder, name));
  return data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength);
};
const disk = async (link) => {
  requested.push(link);
  return {ok: true, status: 200, arrayBuffer: async () => bytes(link.split("/").pop())};
};
const modules = () => Promise.all(Loader.MODULES.map((link) => served(link.replace(/^\/vendor\//, ""))));
const reason = (promise) => promise.then((object) => `resolved ${object.name}`, (error) => error.message);
const skinnedOf = (object) => {
  let found = null;
  object.traverse((node) => {
    found = node.isSkinnedMesh ? node : found;
  });
  return found;
};

function measure(object) {
  object.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(object, true);
  const found = {triangles: 0, meshes: [], skinned: 0, maps: 0, textures: new Set()};
  object.traverse((node) => {
    if (!node.isMesh) {
      return;
    }
    found.meshes.push(node.name);
    found.skinned += node.isSkinnedMesh ? 1 : 0;
    found.triangles += (node.geometry.index ? node.geometry.index.count : node.geometry.attributes.position.count) / 3;
    [node.material].flat().forEach((material) => {
      found.maps += material.map ? 1 : 0;
      Object.values(material).filter((value) => value && value.isTexture).forEach((texture) => found.textures.add(texture));
    });
  });
  return {...found, textures: found.textures.size, sources: new Set([...found.textures].map((texture) => texture.source)).size,
    animations: object.animations.map((clip) => clip.name), height: box.max.y - box.min.y, low: box.min.y, name: object.name, three: object instanceof THREE.Object3D};
}

const loader = Loader.create(manifest, modules, disk);
const models = {};
for (const name of loader.names()) {
  models[name] = measure(await loader.load(THREE, name));
}
const pictures = {jpeg: decoded.filter((kind) => kind === "jpeg").length, other: decoded.filter((kind) => kind !== "jpeg").length, blobFetches};

const figure = manifest.models.find((model) => model.class === "figure").name;
let count = requested.length;
const [first, second] = await Promise.all([loader.load(THREE, figure), loader.load(THREE, figure)]);
const [a, b] = [skinnedOf(first), skinnedOf(second)];
const clones = {distinct: first !== second, sharedGeometry: a.geometry === b.geometry, ownBones: a.skeleton.bones[0] !== b.skeleton.bones[0] && first.getObjectById(a.skeleton.bones[0].id) === a.skeleton.bones[0],
  fetches: requested.length - count};

count = requested.length;
const heavy = Loader.create({...manifest, models: manifest.models.map((model) => (model.name === figure ? {...model, triangles: manifest.budgets.figure + 1} : model))}, modules, disk);
let misses = 0;
const flaky = Loader.create(manifest, modules, async (link) => {
  misses += 1;
  return misses === 1 ? {ok: false, status: 404} : disk(link);
});
const refused = {unknown: await reason(loader.load(THREE, "no-such-model")), budget: await reason(heavy.load(THREE, figure)), fetches: requested.length - count,
  missing: await reason(flaky.load(THREE, figure)), retried: await reason(flaky.load(THREE, figure)), three: await reason(loader.load({Object3D: class Other {}}, figure))};

const kept = await loader.load(THREE, figure);
const bitmap = skinnedOf(kept).material.map?.image;
await loader.release(figure);
count = requested.length;
await loader.load(THREE, figure);
const released = {closed: bitmap?.closed, refetched: requested.length - count};

const {GLTFLoader} = await served("three-gltf-loader.js");
const before = blobFetches;
const bare = await new GLTFLoader().parseAsync(bytes(`${figure}.glb`), "");
let bareMaps = 0;
bare.scene.traverse((node) => {
  bareMaps += node.isMesh && node.material.map ? 1 : 0;
});

console.log(JSON.stringify({names: loader.names(), models, pictures, options: [...options].map((one) => JSON.parse(one)), first: requested.slice(0, Object.keys(models).length),
  clones, refused, released, figure, bare: {maps: bareMaps, blobFetches: blobFetches - before}, modules: Loader.MODULES, revision: THREE.REVISION}));
"""
IMPORTS = r"""
import {readdirSync} from "node:fs";
import {join} from "node:path";
import {pathToFileURL} from "node:url";

const [vendor] = process.argv.slice(1);
const found = {};
for (const name of readdirSync(vendor).filter((name) => name.endsWith(".js")).sort()) {
  found[name] = await import(pathToFileURL(join(vendor, name)).href).then((module) => Object.keys(module).length, (error) => error.code);
}
console.log(JSON.stringify(found));
"""


def flat_vendor(folder: Path) -> None:
    """Args:
        folder: an empty folder that receives every vendored three.js file
            under the name the hub serves it by at /vendor/ (VENDOR in
            vendorfiles.py), so relative imports resolve as in the browser;
            AssertionError naming make vendor when one is missing.
    """
    for name, (path, _) in vendorfiles.VENDOR.items():
        if path.startswith("three/"):
            if not (HUB / "vendor" / path).is_file():
                raise AssertionError(f"{HUB / 'vendor' / path}: missing, run make vendor")
            shutil.copy(HUB / "vendor" / path, folder / name)
    (folder / "package.json").write_text(json.dumps({"type": "module"}), encoding="utf-8")


@functools.cache
def probed() -> dict:
    """Returns:
        What PROBE reports after loading every model of the page manifest
        through HarbourGalaxyLoader with the vendored GLTFLoader in node: per
        model its triangles, meshes, clips and rest-pose box, and how the
        cache, the refusals and the release behaved.
    """
    with tempfile.TemporaryDirectory() as scratch:
        flat_vendor(Path(scratch))
        done = subprocess.run(["node", "--input-type=module", "-e", PROBE, scratch, str(LOADER), str(MODELS), str(PAGE_MODELS)],
                              capture_output=True, text=True, timeout=300, check=True)
    return json.loads(done.stdout.strip().splitlines()[-1])


def imported(folder: Path) -> dict:
    """Args:
        folder: a flat_vendor() folder.

    Returns:
        Per .js file of the folder the number of names its module exports
        once node imported it, or the code of the error the import failed
        with.
    """
    done = subprocess.run(["node", "--input-type=module", "-e", IMPORTS, str(folder)], capture_output=True, text=True, timeout=120, check=True)
    return json.loads(done.stdout.strip().splitlines()[-1])


def page_models() -> dict:
    return json.loads(PAGE_MODELS.read_text(encoding="utf-8"))


class TestFlatVendor(unittest.TestCase):
    def test_negative_control_a_three_file_make_vendor_has_not_fetched_fails_naming_it(self):
        missing = {"three-missing.js": ("three/addons/missing.js", vendorfiles.SCRIPT_TYPE)}
        with tempfile.TemporaryDirectory() as scratch, mock.patch.dict(vendorfiles.VENDOR, missing), self.assertRaisesRegex(AssertionError, "missing, run make vendor"):
            flat_vendor(Path(scratch))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestServedImports(unittest.TestCase):
    def test_every_served_three_file_imports_in_node_beside_the_others_under_its_served_name(self):
        served = sorted(name for name, (path, _) in vendorfiles.VENDOR.items() if path.startswith("three/"))
        with tempfile.TemporaryDirectory() as scratch:
            flat_vendor(Path(scratch))
            found = imported(Path(scratch))
        self.assertEqual(sorted(found), served)
        self.assertTrue(all(isinstance(count, int) and count > 0 for count in found.values()), found)

    def test_negative_control_the_upstream_gltf_loader_without_its_documented_rewrite_does_not_import(self):
        pin = json.loads(PIN.read_text(encoding="utf-8"))
        name, path = next((name, path) for name, (path, _) in vendorfiles.VENDOR.items() if path.endswith("/GLTFLoader.js"))
        with tempfile.TemporaryDirectory() as scratch:
            flat_vendor(Path(scratch))
            text = (Path(scratch) / name).read_text(encoding="utf-8")
            for upstream, rewritten in pin["files"][path.removeprefix("three/")]["rewrite"]:
                text = text.replace(rewritten, upstream)
            (Path(scratch) / name).write_text(text, encoding="utf-8")
            found = imported(Path(scratch))
        self.assertEqual(found[name], "ERR_MODULE_NOT_FOUND")
        self.assertTrue(all(isinstance(count, int) for other, count in found.items() if other != name), found)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestGalaxyLoader(unittest.TestCase):
    def test_every_model_of_the_manifest_loads_through_the_vendored_gltf_loader_with_its_listed_triangles(self):
        data = probed()
        listed = {model["name"]: model for model in page_models()["models"]}
        self.assertEqual(data["names"], list(listed))
        for name, model in listed.items():
            with self.subTest(model=name):
                loaded = data["models"][name]
                self.assertEqual((loaded["name"], loaded["three"]), (name, True))
                self.assertEqual(loaded["triangles"], model["triangles"])
                self.assertLessEqual(loaded["triangles"], page_models()["budgets"][model["class"]])

    def test_every_figure_stands_between_one_and_a_half_and_one_point_nine_units_sole_to_crown_with_its_listed_clips(self):
        listed = {model["name"]: model for model in json.loads((MODELS / harbour.MODELS).read_text(encoding="utf-8"))["models"]}
        figures = [model["name"] for model in page_models()["models"] if model["class"] == "figure"]
        self.assertTrue(figures)
        for name in figures:
            with self.subTest(model=name):
                loaded = probed()["models"][name]
                self.assertTrue(FIGURE[0] <= loaded["height"] <= FIGURE[1], loaded["height"])
                self.assertLess(abs(loaded["low"]), GROUND)
                self.assertEqual(loaded["skinned"], 1)
                self.assertEqual(sorted(loaded["animations"]), sorted(listed[name]["clips"]))

    def test_each_model_is_fetched_once_by_its_digest_url_and_every_load_is_its_own_object(self):
        data = probed()
        listed = page_models()["models"]
        self.assertEqual(data["first"], [f"/harbour/models/{model['digest']}/{model['name']}.glb" for model in listed])
        self.assertTrue(all(harbour.MODEL_ROUTE.fullmatch(url) for url in data["first"]))
        self.assertEqual(data["clones"], {"distinct": True, "sharedGeometry": True, "ownBones": True, "fetches": 0})

    def test_every_picture_is_decoded_through_an_image_element_and_no_blob_url_is_fetched(self):
        data = probed()
        sources = sum(loaded["sources"] for loaded in data["models"].values())
        self.assertEqual(data["pictures"], {"jpeg": sources, "other": 0, "blobFetches": 0})
        self.assertEqual(data["options"], [BITMAP])
        self.assertTrue(all(loaded["maps"] > 0 and loaded["sources"] > 0 for loaded in data["models"].values()))

    def test_negative_control_the_bare_gltf_loader_fetches_blob_urls_and_draws_untextured_where_fetch_refuses_them(self):
        bare = probed()["bare"]
        self.assertEqual(bare["maps"], 0)
        self.assertGreater(bare["blobFetches"], 0)

    def test_negative_control_an_unknown_name_an_overbuilt_model_a_missing_file_or_another_three_is_refused(self):
        refused = probed()["refused"]
        figure = probed()["figure"]
        budget = page_models()["budgets"]["figure"]
        self.assertEqual(refused["unknown"], "no model no-such-model")
        self.assertEqual(refused["budget"], f"model {figure}: {budget + 1} triangles pass the figure budget {budget}")
        self.assertEqual(refused["fetches"], 0)
        self.assertEqual(refused["missing"], f"model {figure}: 404")
        self.assertEqual(refused["retried"], f"resolved {figure}")
        self.assertEqual(refused["three"], f"model {figure}: parsed with another three.js than the page's")

    def test_release_frees_the_pictures_and_the_next_load_fetches_anew(self):
        self.assertEqual(probed()["released"], {"closed": True, "refetched": 1})

    def test_the_loader_imports_only_modules_the_hub_serves_from_vendor(self):
        self.assertTrue(probed()["modules"])
        for url in probed()["modules"]:
            with self.subTest(url=url):
                served = handler.VENDOR_ROUTE.fullmatch(url)
                self.assertIsNotNone(served)
                self.assertIn(served.group(1), vendorfiles.VENDOR)

    def test_the_three_the_page_imports_declares_the_revision_the_pin_names(self):
        pin = json.loads(PIN.read_text(encoding="utf-8"))
        self.assertEqual(probed()["revision"], pin["revision"])
        self.assertEqual(pin["version"].split(".")[1], pin["revision"])


if __name__ == "__main__":
    unittest.main()
