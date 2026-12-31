from __future__ import annotations

import importlib.util
import json
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_support import REPO_ROOT
from kvb_orchestrator import harbour

SPEC = importlib.util.spec_from_file_location("harbour_atlas", REPO_ROOT / "scripts" / "harbour" / "atlas.py")
TOOL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(TOOL)
LEVELS = [{"id": "Z0", "ppu": 20}, {"id": "Z1", "ppu": 70}, {"id": "Z2", "ppu": 200}]
ASSET = {"name": "crate", "group": "prop", "binds": "queue", "levels": ["Z0", "Z1", "Z2"], "depth": 2}
MADE = {"file": "sprites/crate.png", "mask": "masks/crate.png", "size": [400, 200], "world_drawn": [4, 2], "anchor": {"x": 200, "y": 200}, "tile": False}
GUIDE = "See [previews/](previews/) and [assets.json](assets.json).\n"


def write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def source(folder: Path, assets: list[dict] | None = None, jobs: dict | None = None, made: dict | None = None) -> Path:
    """Args:
        folder: where the processed art goes.
        assets: the assets of assets.json, the crate when left out.
        jobs: the job per asset name, the crate's when left out.
        made: the processing record per asset name, the crate's when left out.

    Returns:
        The folder, holding a processed art set the tool can check.
    """
    write(folder / "STYLE.md", GUIDE)
    write(folder / "assets.json", {"style": {"model": "m", "references": ["r"]}, "assets": [ASSET] if assets is None else assets})
    write(folder / "assets-jobs.json", {"jobs": {"crate": "job-1"} if jobs is None else jobs})
    write(folder / "sprites.json", {"sprites": {"crate": MADE} if made is None else made})
    write(folder / "sprites" / "crate.png", "picture")
    write(folder / "masks" / "crate.png", "mask")
    return folder


def target(root: Path) -> dict[str, Path]:
    """Returns:
        {atlas, table, record}: an atlas with one old picture, a sprite table
        without sprites and a docs folder with an old guide, under root.
    """
    paths = {"atlas": root / "orchestrator" / "atlas", "table": root / "orchestrator" / "templates" / "sprites.json", "record": root / "docs" / "harbour-art"}
    write(paths["atlas"] / "z1" / "old.webp", "old picture")
    write(paths["table"], {"version": 1, "levels": LEVELS, "max": 600, "sprites": []})
    write(paths["record"] / "STYLE.md", "old guide\n")
    return paths


def snapshot(root: Path) -> dict[str, bytes | None]:
    return {path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else None for path in sorted(root.rglob("*"))}


def encoded(folder: Path, made: dict, wanted: dict, into: Path) -> tuple[dict, dict]:
    found = {}
    for name, sizes in wanted.items():
        levels = {}
        for level, (width, height) in sizes.items():
            data = f"{name} {level} {width}x{height}".encode()
            path = into / harbour.relative(level, name, False, TOOL.FORMAT)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            levels[level] = {"hash": harbour.digest(data)}
        found[name] = {"art": levels}
    return found, {}


def broken(folder: Path, made: dict, wanted: dict, into: Path) -> tuple[dict, dict]:
    (into / "z0").mkdir(parents=True)
    (into / "z0" / "half.webp").write_bytes(b"half")
    raise RuntimeError("the encoder broke")


class TestAtlasCheck(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def test_a_sound_source_has_no_problem_and_plans_one_picture_per_listed_level_never_above_its_size(self):
        folder = source(self.root / "source")
        self.assertEqual(TOOL.problems(folder, {"Z0", "Z1", "Z2"}), [])
        self.assertEqual(TOOL.plan([ASSET], {"crate": MADE}, {"Z0": 20, "Z1": 70, "Z2": 200}), {"crate": {"Z0": (80, 40), "Z1": (280, 140), "Z2": (400, 200)}})

    def test_a_strip_plans_its_repeat_without_its_trimmed_edges(self):
        strip = {**MADE, "world_drawn": [3, 2], "tiling": {"trim": [60, 40]}}
        self.assertEqual(TOOL.plan([{**ASSET, "levels": ["Z1"]}], {"crate": strip}, {"Z1": 70}), {"crate": {"Z1": (210, 140)}})

    def test_negative_control_each_broken_input_is_named_with_its_flaw(self):
        outside = self.root / "outside.png"
        write(outside, "picture")
        cases = {
            "path in a name": ({"assets": [{**ASSET, "name": "../crate"}]}, ("../crate", "not a name the picture route serves")),
            "capital in a name": ({"assets": [{**ASSET, "name": "Crate"}]}, ("Crate", "not a name the picture route serves")),
            "name twice": ({"assets": [ASSET, ASSET]}, ("crate", "listed twice")),
            "no job": ({"jobs": {}}, ("crate", "no job in assets-jobs.json")),
            "no processing record": ({"made": {"other": MADE}}, ("crate", "no record in sprites.json")),
            "picture outside the folder": ({"made": {"crate": {**MADE, "file": "../outside.png"}}}, ("crate", "file missing or outside the source folder")),
            "level the table lacks": ({"assets": [{**ASSET, "levels": ["Z9"]}]}, ("crate", "level Z9 not in the sprite table")),
            "levels not a list": ({"assets": [{**ASSET, "levels": "Z1"}]}, ("crate", "levels is not a list")),
        }
        for case, (change, named) in cases.items():
            with self.subTest(case=case):
                folder = source(self.root / case.replace(" ", "-"), **change)
                self.assertEqual(TOOL.problems(folder, {"Z0", "Z1", "Z2"}), [named])
        shapes = {
            "assets as a map": ({"style": {"model": "m", "references": ["r"]}, "assets": {"crate": ASSET}}, ("assets.json", "assets is not a list")),
            "no style": ({"assets": [ASSET]}, ("assets.json", "no style with model and references")),
        }
        for case, (recorded, named) in shapes.items():
            with self.subTest(case=case):
                folder = source(self.root / case.replace(" ", "-"))
                write(folder / "assets.json", recorded)
                self.assertEqual(TOOL.problems(folder, {"Z0", "Z1", "Z2"}), [named])
        gone = {"masks/crate.png": ("crate", "mask missing or outside the source folder"), "assets-jobs.json": ("assets-jobs.json", "missing")}
        for name, named in gone.items():
            with self.subTest(missing=name):
                folder = source(self.root / f"without-{name.replace('/', '-')}")
                (folder / name).unlink()
                self.assertEqual(TOOL.problems(folder, {"Z0", "Z1", "Z2"}), [named])
        for name in ("STYLE.md", "sprites.json"):
            with self.subTest(linked=name):
                folder = source(self.root / f"linked-{name}")
                (folder / name).rename(self.root / f"outside-{name}")
                (folder / name).symlink_to(self.root / f"outside-{name}")
                self.assertEqual(TOOL.problems(folder, {"Z0", "Z1", "Z2"}), [(name, "a link or outside the source folder")])


class TestAtlasBuild(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name) / "repo"
        self.paths = target(self.root)
        self.before = snapshot(self.root)

    def build(self, folder: Path) -> dict:
        return TOOL.build(folder, self.paths["atlas"], self.paths["table"], self.paths["record"])

    def test_a_bad_name_or_a_missing_file_stops_the_build_before_anything_changes(self):
        bad = source(self.root.parent / "bad-name", assets=[{**ASSET, "name": "../crate"}])
        gone = source(self.root.parent / "missing-mask")
        (gone / "masks" / "crate.png").unlink()
        for folder in (bad, gone):
            with self.subTest(source=folder.name), mock.patch.object(TOOL, "encode", side_effect=encoded) as encode:
                with self.assertRaises(SystemExit):
                    self.build(folder)
                encode.assert_not_called()
                self.assertEqual(snapshot(self.root), self.before)

    def test_without_pillow_the_build_stops_naming_it_and_changes_nothing(self):
        folder = source(self.root.parent / "source")
        with mock.patch.dict(sys.modules, {"PIL": None}), self.assertRaises(SystemExit) as stopped:
            self.build(folder)
        self.assertIn("Pillow", str(stopped.exception))
        self.assertEqual(snapshot(self.root), self.before)

    def test_an_encoder_failing_halfway_leaves_atlas_table_and_docs_as_they_were(self):
        folder = source(self.root.parent / "source")
        with mock.patch.object(TOOL, "encode", side_effect=broken), self.assertRaises(RuntimeError):
            self.build(folder)
        self.assertEqual(snapshot(self.root), self.before)

    def modes(self, folder: Path) -> dict[str, int]:
        atlas = self.paths["atlas"]
        with mock.patch.object(TOOL, "encode", side_effect=encoded):
            self.build(folder)
        return {path.relative_to(atlas.parent).as_posix(): stat.S_IMODE(path.stat().st_mode) for path in [atlas, *atlas.rglob("*")]}

    def test_whatever_the_old_modes_the_folders_are_0755_pictures_and_table_0644_and_nothing_is_left_beside_them(self):
        folder = source(self.root.parent / "source")
        for old in (0o700, 0o644):
            with self.subTest(old=oct(old)):
                self.paths["atlas"].chmod(old)
                self.paths["table"].chmod(0o600)
                self.assertEqual(self.modes(folder), {"atlas": 0o755, "atlas/z0": 0o755, "atlas/z0/crate.webp": 0o644, "atlas/z1": 0o755, "atlas/z1/crate.webp": 0o644,
                                                      "atlas/z2": 0o755, "atlas/z2/crate.webp": 0o644})
                self.assertEqual(stat.S_IMODE(self.paths["table"].stat().st_mode), 0o644)
                self.assertEqual([path.name for path in (*self.paths["atlas"].parent.iterdir(), *self.paths["table"].parent.iterdir()) if path.name.startswith(".")], [])

    def test_a_failing_table_replace_puts_the_old_atlas_back_and_leaves_nothing_beside_it(self):
        folder = source(self.root.parent / "source")
        with mock.patch.object(TOOL, "encode", side_effect=encoded), mock.patch.object(TOOL.os, "replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.build(folder)
        self.assertEqual(snapshot(self.root), self.before)

    def test_negative_control_without_the_mode_step_the_atlas_keeps_the_private_staging_mode(self):
        with mock.patch.object(TOOL, "opened"):
            self.assertEqual(self.modes(source(self.root.parent / "source"))["atlas"], 0o700)

    def test_a_sound_build_swaps_in_atlas_and_table_and_then_copies_the_docs(self):
        folder = source(self.root.parent / "source")
        with mock.patch.object(TOOL, "encode", side_effect=encoded):
            self.build(folder)
        atlas, record = self.paths["atlas"], self.paths["record"]
        self.assertEqual(sorted(path.relative_to(atlas).as_posix() for path in atlas.rglob("*.webp")), ["z0/crate.webp", "z1/crate.webp", "z2/crate.webp"])
        self.assertEqual((atlas / "z1" / "crate.webp").read_bytes(), b"crate Z1 280x140")
        kept = "See previews/ and [assets.json](assets.json).\n"
        self.assertEqual((record / "STYLE.md").read_text(encoding="utf-8"), kept)
        self.assertEqual(sorted(path.name for path in record.iterdir()), ["STYLE.md", "assets-jobs.json", "assets.json"])
        written = json.loads(self.paths["table"].read_text(encoding="utf-8"))
        self.assertEqual((written["version"], written["levels"], written["art"]["model"]), (1, LEVELS, "m"))
        self.assertEqual(written["sprites"], [{**ASSET, "world": [4, 2], "anchor": [0.5, 1.0], "job": "job-1", "style": harbour.digest(kept.encode()),
                                               "art": {level: {"hash": harbour.digest(f"crate {level} {size}".encode())} for level, size in (("Z0", "80x40"), ("Z1", "280x140"), ("Z2", "400x200"))}}])
        self.assertEqual([path.name for path in (*atlas.parent.iterdir(), *self.paths["table"].parent.iterdir()) if path.name.startswith(".")], [])


if __name__ == "__main__":
    unittest.main()
