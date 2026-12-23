from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

import jinja2

from . import bundles
from .errors import Missing
from .records import read_json

VIEW_ROUTE = "/api/harbour"
NAME = "[a-z0-9-]{1,48}"
DIGEST = 12
TILE_ROUTE = re.compile(rf"/harbour/atlas/(z[0-3])/({NAME})(\.lamps)?\.([0-9a-f]{{{DIGEST}}})\.([a-z]{{3,4}})")
POSE_ROUTE = re.compile(rf"/harbour/poses/([0-9a-f]{{{DIGEST}}})/({NAME})\.webp")
MODEL_ROUTE = re.compile(rf"/harbour/models/([0-9a-f]{{{DIGEST}}})/({NAME})\.glb")
SPRITES = "harbour/scene/sprites.json"
POSES = "harbour/island/poses.json"
POSE_FOLDER = "poses"
MODEL_FOLDER = "models"
MODELS = "models.json"
GLB = "model/gltf-binary"
FX = "fx"
ATLAS = "atlas"
LAMPS = "lamps"
TYPES = {"webp": "image/webp", "png": "image/png"}
CACHE = bundles.CACHE
WATCH = "watch.json"
STAGES = ("ok", "warn", "stop", "critical")


@dataclass(frozen=True, slots=True)
class Tile:
    """Args:
        level: the zoom level of the URL, z0 to z3.
        name: the sprite's name.
        lamps: ".lamps" for the sprite's lamp layer, None for its art.
        digest: the content hash the URL carries.
        extension: the file type the URL names.
    """

    level: str
    name: str
    lamps: str | None
    digest: str
    extension: str


def digest(data: bytes) -> str:
    """Args:
        data: the bytes of an atlas picture or of a docs file.

    Returns:
        The content hash the sprite table and the picture URL carry.
    """
    return hashlib.sha256(data).hexdigest()[:DIGEST]


def table(templates: jinja2.Environment) -> dict:
    """Args:
        templates: the hub's template environment, which holds sprites.json.

    Returns:
        The parsed sprite table: {levels, max, art, sprites}, each sprite
        with the hash of its picture per zoom level it has one for.
    """
    source, _, _ = templates.loader.get_source(templates, SPRITES)
    return json.loads(source)


def folder(templates: jinja2.Environment) -> Path:
    """Args:
        templates: the hub's template environment.

    Returns:
        The atlas folder beside the templates folder: orchestrator/atlas in
        the repository and the installed hub, /app/atlas in the image.
    """
    return Path(templates.loader.searchpath[0]).parent / ATLAS


def relative(level: str, name: str, lamps: bool, form: str) -> str:
    """Args:
        level: a level id of the sprite table, such as Z1.
        name: a sprite name of the table.
        lamps: the lamp layer instead of the art.
        form: the table's picture format.

    Returns:
        Where the picture lies inside the atlas folder.
    """
    return f"{level.lower()}/{name}{'.' + LAMPS if lamps else ''}.{form}"


def pose_table(templates: jinja2.Environment) -> dict:
    """Args:
        templates: the hub's template environment, which holds poses.json.

    Returns:
        The parsed pose table of the island (346): {version, format, height,
        figures, poses, views, fx, faces, faceless}.
    """
    source, _, _ = templates.loader.get_source(templates, POSES)
    return json.loads(source)


def pose_names(data: dict) -> set[str]:
    """Args:
        data: a pose_table().

    Returns:
        Every picture name the table lists: figure-pose-view for each
        figure, pose and view, and fx-name for each overlay.
    """
    figures = {f"{figure}-{pose}-{view}" for figure in data["figures"] for pose in data["poses"] for view in data["views"]}
    return figures | {f"{FX}-{name}" for name in data["fx"]}


def pose_folder(templates: jinja2.Environment) -> Path:
    """Args:
        templates: the hub's template environment.

    Returns:
        The pose folder beside the templates folder: orchestrator/poses in
        the repository and the installed hub, /app/poses in the image.
    """
    return Path(templates.loader.searchpath[0]).parent / POSE_FOLDER


def pose_version(folder_path: Path) -> str:
    """Args:
        folder_path: a pose folder.

    Returns:
        The digest over every picture of the folder, name and bytes, in name
        order: the version the pose table and the picture URLs carry.
    """
    hashed = hashlib.sha256()
    for path in sorted(folder_path.glob("*.webp")):
        hashed.update(path.name.encode() + b"\0" + path.read_bytes())
    return hashed.hexdigest()[:DIGEST]


def pose(templates: jinja2.Environment, version: str, name: str) -> tuple[str, bytes]:
    """Args:
        templates: the hub's template environment.
        version: the set version the URL carries.
        name: the picture's name.

    Returns:
        (content type, bytes) of the pose or overlay picture. A version other
        than the table's, a name the table does not list or a picture missing
        on disk is Missing.
    """
    data = pose_table(templates)
    if version != data["version"] or name not in pose_names(data):
        raise Missing(f"pose {name}")
    path = pose_folder(templates) / f"{name}.{data['format']}"
    try:
        return TYPES[data["format"]], path.read_bytes()
    except FileNotFoundError as gone:
        raise Missing(f"pose {name}") from gone


def model_folder(templates: jinja2.Environment) -> Path:
    """Args:
        templates: the hub's template environment.

    Returns:
        The model folder beside the templates folder: orchestrator/models in
        the repository and the installed hub, /app/models in the image.
    """
    return Path(templates.loader.searchpath[0]).parent / MODEL_FOLDER


def model(templates: jinja2.Environment, hashed: str, name: str) -> tuple[str, bytes]:
    """Args:
        templates: the hub's template environment.
        hashed: the model digest the URL carries.
        name: the model's name.

    Returns:
        (content type, bytes) of a galaxy model (407 decision 11). A name the
        manifest models.json does not list, another digest, or a file
        missing on disk or no longer carrying that digest is Missing.
    """
    folder_path = model_folder(templates)
    data = read_json(folder_path / MODELS)
    listed = data.get("models", []) if isinstance(data, dict) else []
    entry = next((one for one in listed if isinstance(one, dict) and one.get("name") == name), None)
    if entry is None or entry.get("digest") != hashed:
        raise Missing(f"model {name}")
    try:
        body = (folder_path / f"{entry['name']}.glb").read_bytes()
    except FileNotFoundError as gone:
        raise Missing(f"model {name}") from gone
    if digest(body) != hashed:
        raise Missing(f"model {name}")
    return GLB, body


def view(tree: dict, council: Path) -> dict:
    """Args:
        tree: the pkgmgr tree as Tree.get() serves it.
        council: the council directory; watch.json in it holds the watch's
            memory stage.

    Returns:
        {repos, memory}: every repository name of the tree once, sorted,
        and the memory stage, one of STAGES, None while the watch names
        none.
    """
    repos = sorted({repo["name"] for repo in tree.get("repos", []) if isinstance(repo, dict) and isinstance(repo.get("name"), str) and repo["name"]})
    watch = read_json(council / WATCH)
    stage = watch.get("memory_stage") if isinstance(watch, dict) else None
    return {"repos": repos, "memory": stage if stage in STAGES else None}


def art_level(entry: dict, level: str) -> str | None:
    """Args:
        entry: a sprite of the table.
        level: the zoom level of the URL, z0 to z3.

    Returns:
        The level id the table keeps the sprite's art of that level under,
        None without art for it.
    """
    return next((key for key in entry.get("art", {}) if key.lower() == level), None)


def picture(templates: jinja2.Environment, *fields: "*tuple[str, str, str | None, str, str]") -> tuple[str, bytes]:
    """Args:
        templates: the hub's template environment.
        fields: the fields of Tile in their order, by position only, as TILE_ROUTE groups them.

    Returns:
        (content type, bytes) of the atlas picture (317 F4). Name, level and
        file come from the sprite table alone, never from the URL: a sprite
        or level the table lacks, a layer the sprite has none of, another
        hash, another file type or a picture missing on disk is Missing.
    """
    tile = Tile(*fields)
    data = table(templates)
    form = data["art"]["format"]
    entry = next((one for one in data["sprites"] if one["name"] == tile.name), None)
    listed = art_level(entry, tile.level) if entry else None
    key = LAMPS if tile.lamps else "hash"
    if listed is None or tile.extension != form or entry["art"][listed].get(key) != tile.digest:
        raise Missing(f"{tile.level}/{tile.name}")
    path = folder(templates) / relative(listed, entry["name"], bool(tile.lamps), form)
    try:
        return TYPES[form], path.read_bytes()
    except FileNotFoundError as gone:
        raise Missing(f"{tile.level}/{tile.name}") from gone
