from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import statistics
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "orchestrator"))

from kvb_orchestrator import harbour

if TYPE_CHECKING:
    from PIL.Image import Image as Picture

TABLE = REPO / "orchestrator" / "templates" / harbour.SPRITES
ATLAS = REPO / "orchestrator" / harbour.ATLAS
RECORD = REPO / "docs" / "harbour-art"
GUIDE = "STYLE.md"
RECORDED = (GUIDE, "assets.json", "assets-jobs.json")
PROCESSED = "sprites.json"
INPUTS = (*RECORDED, PROCESSED)
KEPT = ("name", "group", "binds", "levels", "depth")
REQUIRED = ("file", "mask", "size", "world_drawn", "anchor", "tile")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s:#]+)\)")
FORMAT = "webp"
PILLOW = "install the atlas dependency group of pyproject.toml (pip install --group atlas, from the repository root)"
FOLDER_MODE = 0o755
PICTURE_MODE = 0o644
ENCODE = {"quality": 86, "alpha_quality": 90, "method": 6}
ROUND = 4
DEEP_ALPHA = 250
DEEP_BAND = (2, 10)
DEEP_STRIPS = ("water-far", "water-near")


def share(value: float, whole: float) -> float:
    return round(value / whole, ROUND)


def line(value: object) -> str:
    return json.dumps(value, separators=(", ", ": "))


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def unlinked(text: str) -> str:
    """Args:
        text: the style guide of the source folder.

    Returns:
        The guide as the docs keep it: a relative link to a file the docs
        folder does not get, such as the previews, is reduced to its text.
    """
    return LINK.sub(lambda link: link[0] if link[2] in RECORDED else link[1], text)


def inside(path: Path, root: Path) -> bool:
    return path.resolve().is_relative_to(root) and path.is_file()


def flaws(entry: dict, jobs: dict, processed: dict, root: Path, levels: set[str]) -> list[tuple[str, str]]:
    """Args:
        entry: an asset of assets.json whose name the picture route serves.
        jobs: the job id per asset name.
        processed: the processing step's record per asset name.
        root: the resolved source folder.
        levels: the level ids of the sprite table.

    Returns:
        (asset name, flaw) per reason the asset cannot be built, empty when it
        can.
    """
    name = entry["name"]
    found = [(name, f"no {key} in assets.json") for key in KEPT if key not in entry]
    listed = entry.get("levels", [])
    if not isinstance(listed, list):
        return [*found, (name, "levels is not a list")]
    if name not in jobs:
        found.append((name, "no job in assets-jobs.json"))
    made = processed.get(name)
    if not isinstance(made, dict):
        return [*found, (name, f"no record in {PROCESSED}")]
    found += [(name, f"no {key} in {PROCESSED}") for key in REQUIRED if key not in made]
    found += [(name, f"{key} missing or outside the source folder") for key in ("file", "mask") if key in made and not inside(root / str(made[key]), root)]
    return found + [(name, f"level {level} not in the sprite table") for level in listed if level not in levels]


def problems(source: Path, levels: set[str]) -> list[tuple[str, str]]:
    """Args:
        source: the folder of the processed art.
        levels: the level ids of the sprite table.

    Returns:
        (input, flaw) per reason the folder cannot be built, empty when it can:
        an input file missing, linked or outside the folder, assets not a
        list, no style with model and references, an asset name the picture
        route refuses or that repeats, an asset without its job or processing
        record or with levels not a list, a picture or mask missing or outside
        the folder, a level the table lacks.
    """
    root = source.resolve()
    refused = [(name, "a link or outside the source folder" if (source / name).is_file() else "missing") for name in INPUTS if (source / name).is_symlink() or not inside(source / name, root)]
    if refused:
        return refused
    recorded = load(source / "assets.json")
    assets = recorded.get("assets", [])
    if not isinstance(assets, list):
        return [("assets.json", "assets is not a list")]
    style = recorded.get("style")
    found = [] if isinstance(style, dict) and {"model", "references"} <= style.keys() else [("assets.json", "no style with model and references")]
    jobs = load(source / "assets-jobs.json").get("jobs", {})
    processed = load(source / PROCESSED).get("sprites", {})
    if not assets:
        found.append(("assets.json", "no asset"))
    seen = set()
    for entry in assets:
        name = entry.get("name")
        if not isinstance(name, str) or not re.fullmatch(harbour.NAME, name):
            found.append((str(name), "not a name the picture route serves"))
        elif name in seen:
            found.append((name, "listed twice"))
        else:
            seen.add(name)
            found += flaws(entry, jobs, processed, root, levels)
    return found


def plan(assets: list[dict], processed: dict, ppu: dict[str, float]) -> dict[str, dict[str, tuple[int, int]]]:
    """Args:
        assets: the assets of assets.json, checked by problems().
        processed: the processing step's record per asset name.
        ppu: the pixels per world unit per level id.

    Returns:
        {name: {level: (width, height)}}: every picture the atlas gets, each
        asset at each level it lists, scaled to the level's pixels per world
        unit and never above its processed size, a strip cut to its repeat.
    """
    wanted = {}
    for entry in assets:
        made = processed[entry["name"]]
        width = made["size"][0] - sum(made.get("tiling", {}).get("trim", [0, 0]))
        height = made["size"][1]
        sizes = {}
        for level in entry["levels"]:
            k = min(1.0, ppu[level] * made["world_drawn"][0] / width)
            sizes[level] = (max(1, round(width * k)), max(1, round(height * k)))
        wanted[entry["name"]] = sizes
    return wanted


def geometry(entry: dict, processed: dict) -> dict:
    """Args:
        entry: the asset of assets.json.
        processed: its record of the processing step.

    Returns:
        The table's geometry of the sprite, every length a share of the
        picture: world [w, h] the drawn world size; anchor [x, y] the point
        that lands on its baseline; face [x, y, r] the face disc, r a share
        of the shorter side; surfaces the rows things stand on; tile true for
        a strip whose picture is one repeat; lamps [x, y, r] per lamp, r a
        share of the height.
    """
    width, height = processed["size"]
    trim = processed.get("tiling", {}).get("trim", [0, 0])
    width -= sum(trim)
    found = {"world": processed["world_drawn"], "anchor": [share(processed["anchor"]["x"] - trim[0], width), share(processed["anchor"]["y"], height)]}
    if entry.get("face"):
        face = processed["face"]
        found["face"] = [share(face["x"], width), share(face["y"], height), share(face["r"], min(width, height))]
    if processed.get("surfaces"):
        found["surfaces"] = [share(row, height) for row in processed["surfaces"]]
    if processed["tile"]:
        found["tile"] = True
    if processed.get("lamps"):
        found["lamps"] = [[share(spot["x"] - trim[0], width), share(spot["y"], height), share(spot["r"], height)] for spot in processed["lamps"]]
    return found


def pillow() -> None:
    try:
        from PIL import features
    except ImportError as missing:
        raise SystemExit(f"The atlas build needs Pillow, which this Python lacks: {PILLOW} and run it again. Nothing changed.") from missing
    if not features.check(FORMAT):
        raise SystemExit(f"Pillow here cannot write {FORMAT}. Nothing changed.")


def premultiplied(picture: Picture, size: tuple[int, int]) -> Picture:
    from PIL import Image

    return picture.convert("RGBa").resize(size, Image.LANCZOS).convert("RGBA")


def scaled(picture: Picture, size: tuple[int, int], tile: bool) -> Picture:
    """Args:
        picture: an RGBA picture.
        size: the wanted (width, height).
        tile: whether the picture repeats sideways; it is then scaled as three
            copies side by side and the middle one kept.

    Returns:
        The picture at size, filtered on premultiplied alpha.
    """
    from PIL import Image

    if not tile:
        return premultiplied(picture, size)
    row = Image.new("RGBA", (picture.width * 3, picture.height))
    for at in range(3):
        row.paste(picture, (picture.width * at, 0))
    wide = premultiplied(row, (size[0] * 3, size[1]))
    return wide.crop((size[0], 0, size[0] * 2, size[1]))


def lamp_layer(art: Picture, mask: Picture) -> Picture | None:
    """Args:
        art: the sprite's RGBA picture.
        mask: its lamp mask, mode L, the same size.

    Returns:
        The lamp layer: the art's colours with its alpha times the mask; None
        when the mask is empty.
    """
    from PIL import Image, ImageChops

    if mask.getbbox() is None:
        return None
    red, green, blue, alpha = art.split()
    return Image.merge("RGBA", (red, green, blue, ImageChops.multiply(alpha, mask)))


def deep(art: Picture) -> dict:
    """Args:
        art: a water strip's RGBA picture.

    Returns:
        {colour, from}: the median colour of its lowest fully opaque rows, two
        to ten rows above its last row whose median alpha is opaque, and the
        share of its height where the flat deep fill below it starts.
    """
    alpha = art.getchannel("A")
    width = art.width
    rows = [row for row in range(art.height) if statistics.median(alpha.getpixel((x, row)) for x in range(0, width, 4)) >= DEEP_ALPHA]
    last = rows[-1]
    band = [art.getpixel((x, row)) for row in range(last - DEEP_BAND[1], last - DEEP_BAND[0]) for x in range(width)]
    opaque = [pixel for pixel in band if pixel[3] >= DEEP_ALPHA]
    colour = "#" + "".join(f"{round(statistics.median(pixel[channel] for pixel in opaque)):02x}" for channel in range(3))
    return {"colour": colour, "from": round((last - DEEP_BAND[0] + 1) / art.height, ROUND)}


def pictures(source: Path, processed: dict) -> tuple[Picture, Picture | None]:
    """Args:
        source: the folder of the processed art.
        processed: the sprite's record of the processing step.

    Returns:
        The art and its lamp layer (None without lamps) at full resolution,
        a strip cut to its repeat.
    """
    from PIL import Image

    art = Image.open(source / processed["file"]).convert("RGBA")
    mask = Image.open(source / processed["mask"]).convert("L")
    left, right = processed.get("tiling", {}).get("trim", [0, 0])
    box = (left, 0, art.width - right, art.height)
    art, mask = art.crop(box), mask.crop(box)
    return art, lamp_layer(art, mask)


def save(picture: Picture, path: Path, totals: dict[str, list[int]], level: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    picture.save(path, FORMAT.upper(), **ENCODE)
    data = path.read_bytes()
    totals.setdefault(level, [0, 0])
    totals[level][0] += 1
    totals[level][1] += len(data)
    return harbour.digest(data)


def encode(source: Path, processed: dict, wanted: dict[str, dict[str, tuple[int, int]]], into: Path) -> tuple[dict, dict]:
    """Args:
        source: the folder of the processed art.
        processed: the processing step's record per asset name.
        wanted: the plan() of the build.
        into: the empty folder the pictures go to.

    Returns:
        ({name: {deep?, art}}, {level: [pictures, bytes]}): per sprite the
        deep fill of a water strip and the hash of its picture and lamp layer
        per level; per level what the folder now holds.
    """
    pillow()
    made = {}
    totals = {}
    for name, sizes in wanted.items():
        tile = processed[name]["tile"]
        art, lamps = pictures(source, processed[name])
        levels = {}
        for level, size in sizes.items():
            levels[level] = {"hash": save(scaled(art, size, tile), into / harbour.relative(level, name, False, FORMAT), totals, level)}
            if lamps is not None:
                levels[level][harbour.LAMPS] = save(scaled(lamps, size, tile), into / harbour.relative(level, name, True, FORMAT), totals, level)
        made[name] = ({"deep": deep(art)} if name in DEEP_STRIPS else {}) | {"art": levels}
    return made, totals


def listed(entry: dict, processed: dict, made: dict, job: str, style: str) -> dict:
    """Args:
        entry: the asset of assets.json.
        processed: its record of the processing step.
        made: its encode() result.
        job: its generation job.
        style: the hash of the style guide the docs keep.

    Returns:
        The sprite's entry of the sprite table.
    """
    deep_fill = {"deep": made["deep"]} if "deep" in made else {}
    return {key: entry[key] for key in KEPT} | geometry(entry, processed) | deep_fill | {"job": job, "style": style, "art": made["art"]}


def opened(folder: Path) -> None:
    """Args:
        folder: an atlas folder; it and every folder in it get FOLDER_MODE,
            each before its entries are listed, every file PICTURE_MODE, a
            link keeps its own.
    """
    folder.chmod(FOLDER_MODE)
    for path in folder.iterdir():
        if path.is_symlink():
            continue
        if path.is_dir():
            opened(path)
        else:
            path.chmod(PICTURE_MODE)


def swap(staging: Path, atlas: Path, fresh: Path, table: Path) -> None:
    """Args:
        staging: the encoded atlas folder beside the atlas.
        atlas: the atlas folder the hub serves.
        fresh: the rewritten sprite table beside the table.
        table: the sprite table.

    Raises:
        OSError: a rename failed; the old atlas is back and staging and fresh
            are where they were.
    """
    aside = staging.with_name(f"{staging.name}-old")
    if atlas.exists():
        atlas.rename(aside)
    moved = False
    try:
        staging.rename(atlas)
        moved = True
        os.replace(fresh, table)
    except BaseException:
        if moved:
            atlas.rename(staging)
        if aside.exists():
            aside.rename(atlas)
        raise
    with contextlib.suppress(OSError):
        opened(aside)
    shutil.rmtree(aside, ignore_errors=True)


def build(source: Path, atlas: Path = ATLAS, table: Path = TABLE, record: Path = RECORD) -> dict:
    """Args:
        source: the folder of the processed art in a checkout of the
            harbour-art repository, the source of the pictures: sprites/,
            masks/, sprites.json, assets.json, assets-jobs.json and STYLE.md.
        atlas: the atlas folder the hub serves.
        table: the sprite table, the versioned asset list.
        record: the docs folder that keeps the guide and the asset lists.

    Returns:
        {level: [pictures, bytes]}: what the atlas holds per zoom level.
        Checks every input first and stops with all problems before anything
        changes; encodes into a folder beside the atlas, gives its folders
        FOLDER_MODE and its pictures PICTURE_MODE, swaps it in with the
        rewritten table in PICTURE_MODE, and copies the guide and the asset
        lists into the docs last. A run that fails before the docs copy leaves
        atlas, table and docs as they were.
    """
    current = load(table)
    ppu = {level["id"]: level["ppu"] for level in current["levels"]}
    found = problems(source, set(ppu))
    if found:
        raise SystemExit("The atlas was not built; nothing changed:\n" + "\n".join(f"{subject}: {flaw}" for subject, flaw in found))
    assets = load(source / "assets.json")
    jobs = load(source / "assets-jobs.json")["jobs"]
    processed = load(source / PROCESSED)["sprites"]
    guide = unlinked((source / GUIDE).read_text(encoding="utf-8"))
    style = harbour.digest(guide.encode("utf-8"))
    staging = Path(tempfile.mkdtemp(dir=atlas.parent, prefix=f".{atlas.name}-"))
    fresh = table.with_name(f".{table.name}{staging.name}")
    try:
        made, totals = encode(source, processed, plan(assets["assets"], processed, ppu), staging)
        sprites = [listed(entry, processed[entry["name"]], made[entry["name"]], jobs[entry["name"]], style) for entry in assets["assets"]]
        header = {key: value for key, value in current.items() if key != "sprites"}
        header["art"] = {"guide": f"{RECORD.relative_to(REPO).as_posix()}/{GUIDE}", "format": FORMAT, "model": assets["style"]["model"], "references": assets["style"]["references"]}
        fresh.write_text(dumped(header, sprites), encoding="utf-8")
        fresh.chmod(PICTURE_MODE)
        opened(staging)
        swap(staging, atlas, fresh, table)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        fresh.unlink(missing_ok=True)
        raise
    record.mkdir(parents=True, exist_ok=True)
    (record / GUIDE).write_text(guide, encoding="utf-8")
    for name in RECORDED[1:]:
        shutil.copyfile(source / name, record / name)
    return totals


def dumped(header: dict, sprites: list[dict]) -> str:
    """Returns:
        The sprite table as JSON: the header keys one per line, the levels
        and every sprite one per line, in the layout the file had by hand.
    """
    parts = []
    for key, value in header.items():
        if key == "levels":
            parts.append('  "levels": [\n' + ",\n".join(f"    {line(level)}" for level in value) + "\n  ]")
        else:
            parts.append(f"  {json.dumps(key)}: {line(value)}")
    parts.append('  "sprites": [\n' + ",\n".join(f"    {line(sprite)}" for sprite in sprites) + "\n  ]")
    return "{\n" + ",\n".join(parts) + "\n}\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=f"Build the Harbour's sprite atlas per zoom level from the processed art of the harbour-art repository (317 F4); for Pillow, {PILLOW}.")
    parser.add_argument("--source", type=Path, required=True, help="the processed art folder in your harbour-art checkout: sprites/, masks/, sprites.json, assets.json, assets-jobs.json, STYLE.md")
    totals = build(parser.parse_args(argv).source)
    for level, (count, size) in sorted(totals.items()):
        print(f"{level}: {count} pictures, {size / 1e6:.2f} MB")
    print(f"atlas: {sum(count for count, _ in totals.values())} pictures, {sum(size for _, size in totals.values()) / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
