from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, REPO_ROOT
from kvb_orchestrator import bundles, harbour
from test_hub_sso import SUBJECT, SsoCase

SPRITES = HUB / "templates" / harbour.SPRITES
ATLAS = HUB / harbour.ATLAS
RECORD = REPO_ROOT / "docs" / "harbour-art"


def digest(path: Path) -> str:
    return harbour.digest(path.read_bytes())


def listed(table: dict) -> dict[str, str]:
    """Returns:
        Every atlas picture the sprite table lists, as its path inside the
        atlas folder to the content hash the table holds for it.
    """
    form = table["art"]["format"]
    found = {}
    for sprite in table["sprites"]:
        for level, art in sprite.get("art", {}).items():
            found[harbour.relative(level, sprite["name"], False, form)] = art["hash"]
            if harbour.LAMPS in art:
                found[harbour.relative(level, sprite["name"], True, form)] = art[harbour.LAMPS]
    return found


def gaps(table: dict, folder: Path) -> dict[str, list[str]]:
    """Args:
        table: the sprite table, the versioned asset list.
        folder: an atlas folder.

    Returns:
        {unlisted, missing, changed}: the pictures in the folder the table
        does not list, the listed ones the folder lacks, and those whose
        bytes no longer carry the hash the table lists; all empty for an
        atlas that matches its list.
    """
    files = {path.relative_to(folder).as_posix(): digest(path) for path in folder.rglob("*") if path.is_file()}
    wanted = listed(table)
    return {
        "unlisted": sorted(set(files) - set(wanted)),
        "missing": sorted(set(wanted) - set(files)),
        "changed": sorted(name for name in set(files) & set(wanted) if files[name] != wanted[name]),
    }


def drift(data: dict, record: Path) -> list[str]:
    """Args:
        data: the sprite table.
        record: a docs folder with the style guide and the asset lists.

    Returns:
        The sprites whose job or style reference the docs no longer carry and
        the assets only one side lists, sorted; empty while the art matches
        the docs it was built against.
    """
    guide = digest(record / Path(data["art"]["guide"]).name)
    jobs = json.loads((record / "assets-jobs.json").read_text(encoding="utf-8"))["jobs"]
    assets = {asset["name"] for asset in json.loads((record / "assets.json").read_text(encoding="utf-8"))["assets"]}
    names = {sprite["name"] for sprite in data["sprites"]}
    stale = {sprite["name"] for sprite in data["sprites"] if sprite["job"] != jobs.get(sprite["name"]) or sprite["style"] != guide}
    return sorted(stale | (names ^ assets))


def table() -> dict:
    return json.loads(SPRITES.read_text(encoding="utf-8"))


def url(level: str, name: str, lamps: bool, hashed: str, form: str) -> str:
    return f"/harbour/atlas/{level.lower()}/{name}{'.' + harbour.LAMPS if lamps else ''}.{hashed}.{form}"


class TestAtlasList(unittest.TestCase):
    def test_every_picture_of_the_atlas_is_listed_with_its_hash_and_every_listed_one_exists(self):
        self.assertEqual(gaps(table(), ATLAS), {"unlisted": [], "missing": [], "changed": []})
        self.assertTrue(listed(table()))

    def test_negative_control_a_dropped_a_stray_and_a_changed_picture_are_each_found(self):
        wanted = sorted(listed(table()))
        dropped, changed = wanted[0], wanted[-1]
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch) / "atlas"
            shutil.copytree(ATLAS, folder)
            (folder / dropped).unlink()
            (folder / "z1" / "stray.webp").write_bytes(b"RIFF")
            with (folder / changed).open("ab") as handle:
                handle.write(b"\0")
            found = gaps(table(), folder)
        self.assertEqual(found, {"unlisted": ["z1/stray.webp"], "missing": [dropped], "changed": [changed]})

    def test_the_art_still_matches_the_style_guide_and_the_jobs_the_docs_keep(self):
        self.assertEqual(drift(table(), RECORD), [])

    def test_negative_control_a_guide_edited_a_job_swapped_or_an_asset_dropped_after_the_build_is_found(self):
        names = sorted(sprite["name"] for sprite in table()["sprites"])
        with tempfile.TemporaryDirectory() as scratch:
            record = Path(scratch) / "harbour-art"
            for change, expected in ((self.edited_guide, names), (self.swapped_job, [names[0]]), (self.dropped_asset, [names[-1]])):
                with self.subTest(change=change.__name__):
                    shutil.rmtree(record, ignore_errors=True)
                    shutil.copytree(RECORD, record)
                    change(record, names)
                    self.assertEqual(drift(table(), record), expected)

    @staticmethod
    def edited_guide(record: Path, names: list[str]) -> None:
        with (record / "STYLE.md").open("a", encoding="utf-8") as guide:
            guide.write("\nA later rule.\n")

    @staticmethod
    def swapped_job(record: Path, names: list[str]) -> None:
        path = record / "assets-jobs.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["jobs"][names[0]] = "another-job"
        path.write_text(json.dumps(data), encoding="utf-8")

    @staticmethod
    def dropped_asset(record: Path, names: list[str]) -> None:
        path = record / "assets.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["assets"] = [asset for asset in data["assets"] if asset["name"] != names[-1]]
        path.write_text(json.dumps(data), encoding="utf-8")


class TestAtlasRoute(HubCase):
    def first(self, lamps: bool) -> tuple[dict, str]:
        """Returns:
            The first sprite of the table and its first level with a
            picture, with a lamp layer when lamps.
        """
        return next((sprite, level) for sprite in table()["sprites"] for level, art in sprite["art"].items() if not lamps or harbour.LAMPS in art)

    def test_a_listed_picture_and_its_lamp_layer_come_from_the_hubs_own_files_immutable(self):
        form = table()["art"]["format"]
        for lamps in (False, True):
            with self.subTest(lamps=lamps):
                sprite, level = self.first(lamps)
                hashed = sprite["art"][level][harbour.LAMPS if lamps else "hash"]
                status, headers, body = self.get(url(level, sprite["name"], lamps, hashed, form))
                self.assertEqual(status, 200, body)
                self.assertEqual(headers["content-type"], harbour.TYPES[form])
                self.assertEqual(headers["cache-control"], bundles.CACHE)
                self.assertEqual(harbour.digest(body), hashed)
                self.assertEqual(body, (ATLAS / harbour.relative(level, sprite["name"], lamps, form)).read_bytes())

    def test_negative_control_a_wrong_hash_an_unknown_level_or_name_or_another_type_is_404(self):
        form = table()["art"]["format"]
        sprite, level = self.first(False)
        hashed = sprite["art"][level]["hash"]
        unlisted = next(one["id"] for one in table()["levels"] if one["id"] not in sprite["art"])
        flipped = ("0" if hashed[0] != "0" else "1") + hashed[1:]
        for path in (url(level, sprite["name"], False, flipped, form), url(unlisted, sprite["name"], False, hashed, form), url(level, "no-such-sprite", False, hashed, form),
                     url("Z9", sprite["name"], False, hashed, form), url(level, sprite["name"], False, hashed, "png"), url(level, "../templates/app", False, hashed, form)):
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[0], 404)

    def test_a_listed_picture_missing_on_disk_is_404_and_breaks_nothing_else(self):
        form = table()["art"]["format"]
        sprite, level = self.first(False)
        with tempfile.TemporaryDirectory() as scratch, mock.patch.object(harbour, "folder", lambda templates: Path(scratch)):
            self.assertEqual(self.get(url(level, sprite["name"], False, sprite["art"][level]["hash"], form))[0], 404)
            self.assertEqual(self.get("/api/state")[0], 200)


class TestAtlasGate(SsoCase):
    def test_art_holds_no_data_so_it_answers_without_a_session_like_before_while_the_api_stays_shut(self):
        self.configure()
        self.principal("Kevin", "internal", ["operator"], SUBJECT)
        form = table()["art"]["format"]
        sprite = table()["sprites"][0]
        level = sprite["levels"][0]
        hashed = sprite["art"][level]["hash"]
        self.assertEqual(self.read(url(level, sprite["name"], False, hashed, form), None), 200)
        self.assertEqual(self.read(url(level, sprite["name"], False, "0" * harbour.DIGEST, form), None), 404)
        self.assertEqual(self.read("/api/state", None), 401)


if __name__ == "__main__":
    unittest.main()
