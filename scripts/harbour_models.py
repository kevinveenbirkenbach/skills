from __future__ import annotations

import argparse
import json
import struct
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "orchestrator"))

from kvb_orchestrator import harbour

RECORD = REPO / "docs" / "harbour-art"
JOBS = RECORD / "models-jobs.json"
ASSETS = RECORD / "assets.json"
FOLDER = REPO / "orchestrator" / harbour.MODEL_FOLDER
PAGE = Path("templates") / "harbour" / "galaxy" / "assets" / "models.json"
PAGE_KEYS = ("name", "class", "digest", "triangles")
BLENDER_SCRIPT = Path(__file__).resolve().with_name("harbour_models_blender.py")
GALAXY = "galaxy"
BUDGETS = {"building": 20000, "interior": 30000, "station": 25000, "figure": 15000, "ship": 12000, "machine": 8000, "kit": 3000}
CLASSES = {"building": "building", "citadel": "building", "town": "building", "interior": "interior", "machine": "machine", "kit": "kit", "figure": "figure", "ship": "ship", "station": "station"}
GROUNDED = ("building", "interior", "machine", "station")
LIGHTLESS = ("figure", "kit")
CLIPS = ("idle", "walk", "sit", "work", "wave", "carry", "hammer", "talk", "cheer", "sleep")
TOWN = ("readme-tower", "ci-lighthouse", "requirement-library", "issue-market", "release-harbour", "workshop")
STATES = {"finished": "", "site": "-site", "damaged": "-damaged"}
PAINT_RED = ("building-customs-gate",)
LAMP = "lamp-"
RUNTIME = ("face", "plate", "badge")
SIGNAL = "signal-"
FIGURE_METRES = 1.7
ISLAND_FIGURE = 1.4
INTERIOR_METRES = 8.0
BATCH = 8
SIZES = {
    "citadel-island-base": ("length", 80.0), "citadel-slipways": ("length", 24.0), "citadel-key-stand": ("height", 2.2), "citadel-stairwell": ("height", 5.0),
    "machine-furnace": ("height", 3.5), "machine-water-tank": ("height", 4.0), "machine-pressure-gauge": ("height", 1.8), "machine-dynamo": ("height", 2.5),
    "machine-silo": ("height", 8.0), "machine-thermometer": ("height", 3.0), "machine-container-machine": ("height", 3.5),
    "town-readme-tower": ("height", 16.0), "town-ci-lighthouse": ("height", 16.0), "town-requirement-library": ("height", 10.0), "town-issue-market": ("height", 7.0),
    "town-release-harbour": ("height", 9.0), "town-workshop": ("height", 7.0), "town-branch-bridge": ("length", 20.0), "town-moon-workshop": ("height", 8.0),
    "town-commit-house": ("height", 8.0), "town-district-house-small": ("height", 6.0), "town-district-house-medium": ("height", 8.0), "town-district-house-tall": ("height", 12.0),
    "kit-easel": ("height", 1.8), "kit-pegs-sign": ("height", 1.4), "kit-scaffold": ("height", 5.0), "kit-part-blocks": ("height", 1.2),
    "ship-solar-sailer": ("length", 20.0), "ship-queue-hull": ("length", 16.0), "ship-release-ship": ("length", 22.0), "ship-sail-flag-kit": ("height", 8.0),
    "ship-deploy": ("length", 18.0), "ship-guest": ("length", 14.0), "ship-hero-cutter": ("length", 9.0),
    "station-server": ("height", 10.0), "station-cluster": ("height", 12.0), "station-storage": ("height", 10.0), "station-small-node": ("height", 6.0),
    "figure-apprentice": ("height", 1.55),
}
GLB_MAGIC = b"glTF"
JSON_CHUNK = b"JSON"
BIN_CHUNK = b"BIN\0"
FLOAT = 5126
Matrix = list[list[float]]
IDENTITY = [[1.0 if row == column else 0.0 for column in range(4)] for row in range(4)]


def class_of(name: str) -> str:
    """Args:
        name: a model name, its first word the kind of model.

    Returns:
        Its triangle-budget class of 408 decision 4.
    """
    return CLASSES[name.split("-", 1)[0]]


def town_names() -> dict[str, list[str]]:
    """Returns:
        The six town buildings, each with its model name per state of 407
        row 7: finished, construction site and damaged.
    """
    return {building: [f"town-{building}{suffix}" for suffix in STATES.values()] for building in TOWN}


def sources(jobs: dict) -> dict[str, dict]:
    """Args:
        jobs: models-jobs.json, the job file of 407.

    Returns:
        Per model name {jobs, file, clips}: every job id the model was made
        from in ledger order, the GLB of a model, and per clip the rigged GLB
        of a figure; paths relative to the art working folder.
    """
    found: dict[str, dict] = {}
    for batch in jobs["batches"]:
        for item in batch["items"].values():
            if "model" not in item:
                continue
            entry = found.setdefault(item["model"], {"jobs": [], "file": None, "clips": {}})
            if item["job"] not in entry["jobs"]:
                entry["jobs"].append(item["job"])
            path = f"{GALAXY}/{item['file']}"
            if "clip" in item:
                entry["clips"][item["clip"]] = path
            elif path.endswith(".glb") and not item["model"].startswith("figure-"):
                entry["file"] = path
    for name, reused in jobs.get("reused", {}).items():
        found[name] = {"jobs": list(reused["jobs"]), "file": reused["file"], "clips": {}}
    return found


def size_of(name: str, assets: dict, finished: dict[str, list[float]]) -> tuple[str, float]:
    """Args:
        name: a model name.
        assets: assets.json of the island (346), whose world heights the
            citadel buildings keep, scaled so its figure stands FIGURE_METRES.
        finished: the measured [width, height, depth] of the finished town
            buildings, whose footprint their two other states take.

    Returns:
        (binding side, metres): "height" or "length", the longer horizontal
        side.
    """
    if name in SIZES:
        return SIZES[name]
    kind, rest = name.split("-", 1)
    if kind == "figure":
        return "height", FIGURE_METRES
    if kind == "interior":
        return "length", INTERIOR_METRES
    if kind == "building":
        world = next(asset["world"] for asset in assets["assets"] if asset["name"] == rest)
        return "height", round(world[1] * FIGURE_METRES / ISLAND_FIGURE, 3)
    base = next(f"town-{building}" for building in TOWN if name.startswith(f"town-{building}-"))
    width, _, depth = finished[base]
    return "length", max(width, depth)


def digest(path: Path) -> str:
    return harbour.digest(path.read_bytes())


def read_glb(path: Path) -> tuple[dict, bytes]:
    """Args:
        path: a binary glTF file.

    Returns:
        (its JSON document, its binary chunk).
    """
    data = path.read_bytes()
    magic, _, _ = struct.unpack_from("<4sII", data, 0)
    if magic != GLB_MAGIC:
        raise ValueError(f"{path} is no GLB")
    length, kind = struct.unpack_from("<I4s", data, 12)
    if kind != JSON_CHUNK:
        raise ValueError(f"{path} has no JSON chunk first")
    document = json.loads(data[20:20 + length])
    offset = 20 + length
    binary = b""
    if offset < len(data):
        size, kind = struct.unpack_from("<I4s", data, offset)
        binary = data[offset + 8:offset + 8 + size] if kind == BIN_CHUNK else b""
    return document, binary


def multiply(left: Matrix, right: Matrix) -> Matrix:
    return [[sum(left[row][k] * right[k][column] for k in range(4)) for column in range(4)] for row in range(4)]


def column_major(values: list[float] | tuple[float, ...], start: int) -> Matrix:
    """Args:
        values: glTF numbers, sixteen per matrix, columns first.
        start: index of the matrix's first number.

    Returns:
        That matrix, rows first.
    """
    return [[values[start + column * 4 + row] for column in range(4)] for row in range(4)]


def local(node: dict) -> Matrix:
    """Returns:
        The node's local matrix, rows first, from its matrix or its
        translation, rotation and scale.
    """
    if "matrix" in node:
        return column_major(node["matrix"], 0)
    x, y, z, w = node.get("rotation", (0.0, 0.0, 0.0, 1.0))
    sx, sy, sz = node.get("scale", (1.0, 1.0, 1.0))
    tx, ty, tz = node.get("translation", (0.0, 0.0, 0.0))
    turn = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    return [[turn[row][0] * sx, turn[row][1] * sy, turn[row][2] * sz, (tx, ty, tz)[row]] for row in range(3)] + [[0.0, 0.0, 0.0, 1.0]]


def worlds(document: dict) -> dict[int, Matrix]:
    """Returns:
        The world matrix of every node of the default scene.
    """
    found: dict[int, Matrix] = {}
    scene = document.get("scenes", [{}])[document.get("scene", 0)]
    stack = [(index, IDENTITY) for index in scene.get("nodes", [])]
    while stack:
        index, parent = stack.pop()
        found[index] = multiply(parent, local(document["nodes"][index]))
        stack.extend((child, found[index]) for child in document["nodes"][index].get("children", []))
    return found


def matrices(document: dict, binary: bytes, accessor: int) -> list[Matrix]:
    """Returns:
        The MAT4 float accessor's matrices, rows first.
    """
    entry = document["accessors"][accessor]
    view = document["bufferViews"][entry["bufferView"]]
    start = view.get("byteOffset", 0) + entry.get("byteOffset", 0)
    values = struct.unpack_from(f"<{16 * entry['count']}f", binary, start)
    return [column_major(values, 16 * index) for index in range(entry["count"])]


def bind(document: dict, binary: bytes, skin: dict, world: dict[int, Matrix]) -> Matrix:
    """Returns:
        The matrix that places a skinned mesh in its rest pose: each joint's
        world matrix times its inverse bind matrix, which a consistent rest
        pose makes the same for every joint. ValueError when they differ.
    """
    inverse = matrices(document, binary, skin["inverseBindMatrices"]) if "inverseBindMatrices" in skin else [IDENTITY] * len(skin["joints"])
    placed = [multiply(world[joint], inverse[index]) for index, joint in enumerate(skin["joints"])]
    for other in placed[1:]:
        if any(abs(other[row][column] - placed[0][row][column]) > 1e-3 for row in range(4) for column in range(4)):
            raise ValueError("the joints disagree on the rest pose")
    return placed[0]


def apply(matrix: Matrix, point: tuple[float, float, float]) -> tuple[float, ...]:
    return tuple(sum(matrix[row][k] * (point[k] if k < 3 else 1.0) for k in range(4)) for row in range(3))


def measure(path: Path) -> dict:
    """Args:
        path: a model GLB.

    Returns:
        {triangles, low, high, size, meshes, animations, materials}: the
        triangles of every primitive, the corners of the box around the
        model in its rest pose (Y up, metres), its [width, height, depth],
        the mesh names, the animation names and per material
        {name, meshes, emissive, base, textured}.
    """
    document, binary = read_glb(path)
    world = worlds(document)
    triangles = 0
    corners = []
    used: dict[int, set[str]] = {}
    for index, node in ((index, document["nodes"][index]) for index in world):
        if "mesh" not in node:
            continue
        mesh = document["meshes"][node["mesh"]]
        place = bind(document, binary, document["skins"][node["skin"]], world) if "skin" in node else world[index]
        for primitive in mesh["primitives"]:
            count = document["accessors"][primitive["indices"]]["count"] if "indices" in primitive else document["accessors"][primitive["attributes"]["POSITION"]]["count"]
            triangles += count // 3
            box = document["accessors"][primitive["attributes"]["POSITION"]]
            low, high = box["min"], box["max"]
            corners.extend(apply(place, (x, y, z)) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2]))
            if "material" in primitive:
                used.setdefault(primitive["material"], set()).add(mesh.get("name", ""))
    low = [min(corner[axis] for corner in corners) for axis in range(3)]
    high = [max(corner[axis] for corner in corners) for axis in range(3)]
    materials = []
    for index, material in enumerate(document.get("materials", [])):
        pbr = material.get("pbrMetallicRoughness", {})
        materials.append({"name": material.get("name", ""), "meshes": sorted(used.get(index, ())), "emissive": material.get("emissiveFactor", [0.0, 0.0, 0.0]),
                          "base": pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0]), "textured": "baseColorTexture" in pbr})
    return {"triangles": triangles, "low": low, "high": high, "size": [round(high[axis] - low[axis], 3) for axis in range(3)],
            "meshes": [mesh.get("name", "") for mesh in document.get("meshes", [])], "animations": [animation.get("name", "") for animation in document.get("animations", [])],
            "materials": materials}


def entry(name: str, path: Path, made: dict) -> dict:
    """Args:
        name: the model's name.
        path: its processed GLB.
        made: its sources() entry.

    Returns:
        Its manifest entry: name, class, file, digest, bytes, triangles,
        size [width, height, depth] in metres, lamps, run-time meshes, clips
        of a figure, state of a town building, and its source job ids.
    """
    measured = measure(path)
    found = {"name": name, "class": class_of(name), "file": path.name, "digest": digest(path), "bytes": path.stat().st_size, "triangles": measured["triangles"],
             "size": measured["size"], "lamps": sum(1 for mesh in measured["meshes"] if mesh.startswith(LAMP)),
             "runtime": sorted(mesh for mesh in measured["meshes"] if mesh in RUNTIME or mesh.startswith(SIGNAL))}
    if measured["animations"]:
        found["clips"] = measured["animations"]
    state = next((state for building, names in town_names().items() for state, one in zip(STATES, names) if one == name), None)
    if state:
        found["state"] = state
    found["jobs"] = made["jobs"]
    return found


def page_manifest(data: dict) -> dict:
    """Args:
        data: the manifest, models.json.

    Returns:
        What the hub page loads models by (harbour/galaxy/assets/loader.js): the
        triangle budget of each class and per model its name, class, digest
        and triangles, in the manifest's order.
    """
    return {"budgets": BUDGETS, "models": [{key: model[key] for key in PAGE_KEYS} for model in data["models"]]}


def page_text(page: dict) -> str:
    """Args:
        page: a page_manifest().

    Returns:
        Its JSON text: the budgets on one line, then one model per line.
    """
    models = ",\n".join(f"  {json.dumps(model)}" for model in page["models"])
    return f'{{\n "budgets": {json.dumps(page["budgets"])},\n "models": [\n{models}\n ]\n}}\n'


def manifest(folder: Path, jobs: dict) -> dict:
    """Args:
        folder: the models folder.
        jobs: the job file.

    Returns:
        The manifest written to folder/models.json: one entry per GLB of the
        folder, sorted by name. Its page_manifest() goes to PAGE in the
        templates folder beside it, which the hub page includes.
    """
    made = sources(jobs)
    data = {"unit": "metre", "axes": ["width x", "height y", "depth z"], "models": [entry(path.stem, path, made[path.stem]) for path in sorted(folder.glob("*.glb"))]}
    (folder / harbour.MODELS).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    page = folder.parent / PAGE
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(page_text(page_manifest(data)), encoding="utf-8")
    return data


def job(name: str, made: dict, art: Path, folder: Path, assets: dict, finished: dict[str, list[float]]) -> dict:
    """Returns:
        The Blender job of one model: what harbour_models_blender.py reads.
    """
    kind = class_of(name)
    axis, metres = size_of(name, assets, finished)
    common = {"name": name, "out": str(folder / f"{name}.glb"), "axis": axis, "metres": metres, "budget": BUDGETS[kind]}
    if name.startswith("figure-"):
        return {**common, "clips": {clip: str(art / made["clips"][clip]) for clip in CLIPS}}
    return {**common, "source": str(art / made["file"]), "lamps": kind not in LIGHTLESS, "paint_red": name in PAINT_RED}


def process(art: Path, names: list[str], folder: Path, batch: int) -> None:
    """Args:
        art: the art working folder with galaxy/ and ships/.
        names: the models to process; finished town buildings go before
            their states, whose size follows them.
        folder: where the GLBs go.
        batch: models per Blender process, to bound its memory.
    """
    jobs = json.loads(JOBS.read_text(encoding="utf-8"))
    assets = json.loads(ASSETS.read_text(encoding="utf-8"))
    made = sources(jobs)
    folder.mkdir(parents=True, exist_ok=True)
    finished = [one for one in names if not one.endswith(("-site", "-damaged"))]
    states = [one for one in names if one.endswith(("-site", "-damaged"))]
    for group in (finished, states):
        sizes = {f"town-{building}": measure(folder / f"town-{building}.glb")["size"] for building in TOWN if (folder / f"town-{building}.glb").exists()}
        for start in range(0, len(group), batch):
            planned = [job(name, made[name], art, folder, assets, sizes) for name in group[start:start + batch]]
            subprocess.run(["blender", "-b", "--factory-startup", "--python", str(BLENDER_SCRIPT)], input=json.dumps(planned), text=True, check=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Process the 407 models: metres, ground origin, lamp and run-time meshes, class budgets, merged figure clips; writes orchestrator/models/ and its models.json. Needs Blender.")
    parser.add_argument("--art", type=Path, required=True, help="the art working folder (.state/harbour-art)")
    parser.add_argument("--only", nargs="*", default=None, help="model names to process; all when omitted")
    parser.add_argument("--batch", type=int, default=BATCH, help="models per Blender process")
    parser.add_argument("--folder", type=Path, default=FOLDER, help="output folder")
    parser.add_argument("--manifest-only", action="store_true", help="only rewrite models.json from the GLBs of the folder")
    options = parser.parse_args(argv)
    jobs = json.loads(JOBS.read_text(encoding="utf-8"))
    if not options.manifest_only:
        process(options.art, options.only or sorted(sources(jobs)), options.folder, options.batch)
    data = manifest(options.folder, jobs)
    summary = {kind: {"models": 0, "bytes": 0, "triangles": 0} for kind in sorted(BUDGETS)}
    for model in data["models"]:
        row = summary[model["class"]]
        row["models"] += 1
        row["bytes"] += model["bytes"]
        row["triangles"] = max(row["triangles"], model["triangles"])
    sys.stdout.write(json.dumps(summary) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
