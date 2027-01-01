from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
import unittest.mock
import warnings
import zipfile
from datetime import datetime
from pathlib import Path

from hub_support import HUB

sys.path.insert(0, str(HUB / "client"))
import cloudpart_packages
import cloudparts
import github

AT = "2026-12-23T04:20:00Z"
NAMED = datetime.fromisoformat(AT).timestamp()
NOW = NAMED + 60
SKILLS = Path(__file__).resolve().parents[1] / "skills"
COMMIT = "b" * 40
SECRET = "open hole in the login"
WORDS = {"HANDOVER.md": "Done: a. Missing: b.\nSet-up minutes: 3\nInstalled by hand: nothing\n", "PRIVATE.md": SECRET, "changes.patch": "", "notes/one.md": "n"}
CURL = f'''#!{sys.executable}
import json, os, pathlib, sys
here = pathlib.Path(__file__).parent
argv = sys.argv[1:]
with here.joinpath("curl-calls").open("a") as calls:
    calls.write(json.dumps(argv) + "\\n")
name = argv[-1].rpartition("/")[2]
code = here.joinpath("curl-code").read_text() if here.joinpath("curl-code").exists() else "200"
file = here.parent / "share" / name
if code == "200" and not file.exists():
    code = "404"
if code == "200":
    pathlib.Path(argv[argv.index("--output") + 1]).write_bytes(file.read_bytes())
sys.stdout.write(code)
sys.stderr.write("password")
sys.exit(0 if code in ("200", "404") else 7)
'''
GH = f'''#!{sys.executable}
import pathlib, sys
said = pathlib.Path(__file__).with_name("gh-says")
sys.exit(said.read_text() if said.exists() else 0)
'''


def link(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name)
    info.create_system, info.external_attr = 3, (stat.S_IFLNK | 0o777) << 16
    return info


def zipped(files: list[tuple[str | zipfile.ZipInfo, str | bytes]]) -> bytes:
    held = io.BytesIO()
    with warnings.catch_warnings(), zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as package:
        warnings.simplefilter("ignore")
        for name, text in files:
            package.writestr(name, text)
    return held.getvalue()


def good(**changed: str | None) -> bytes:
    """Args:
        changed: files that differ from WORDS, None for one left out.
    """
    return zipped([(name, text) for name, text in {**WORDS, **changed}.items() if text is not None])


class PackagesCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out, self.council, self.bin, self.share = (self.root / name for name in ("out", "council", "bin", "share"))
        self.scripts = self.root / "skills" / "kvb-org-parallel" / "scripts"
        for folder in (self.out, self.bin, self.share, self.scripts):
            folder.mkdir(parents=True)
        self.council.mkdir(mode=0o700)
        shutil.copytree(SKILLS / "kvb-org-organize" / "scripts", self.root / "skills" / "kvb-org-organize" / "scripts")
        for name, text in (("curl", CURL), ("gh", GH)):
            (self.bin / name).write_text(text, encoding="utf-8")
            (self.bin / name).chmod(0o755)
        self.access = self.root / "key-file"
        self.access.write_text("never read", encoding="utf-8")
        self.access.chmod(0o600)
        self.settings = self.root / "settings.json"
        self.configure()
        patches = [unittest.mock.patch.dict(os.environ, {"PATH": str(self.bin)}), unittest.mock.patch.object(cloudpart_packages, "SETTINGS", self.settings), unittest.mock.patch.dict(cloudparts.PARTS, {cloudparts.PACKAGES: cloudpart_packages.run}, clear=True)]
        for patched in patches:
            patched.start()
            self.addCleanup(patched.stop)

    def configure(self, **changed: str) -> None:
        self.settings.write_text(json.dumps({"v": 1, "url": "https://cloud.example/dav/", "access": str(self.access), **changed}), encoding="utf-8")

    def lane(self, topic: str, data: bytes | None, **changed: object) -> dict:
        """Args:
            data: the package the share holds, None for one that is not there.
            changed: what the status says else than the truth.
        """
        name = f"{topic}-20261223T042000Z.zip"
        if data is not None:
            (self.share / name).write_bytes(data)
        held = data if data else b"x"
        handover = {"name": name, "bytes": len(held), "sha256": hashlib.sha256(held).hexdigest(), "commit": COMMIT, "at": AT, **changed}
        return {"topic": topic, "repository": "o/r", "head": COMMIT, "status": {"state": "handed-over", "handover": handover}}

    def turn(self, *lanes: dict) -> dict:
        return self.turn_at(NOW, *lanes)

    def turn_at(self, now: float, *lanes: dict) -> dict:
        """Returns:
            {topic: (state, reason)} of the list, after one run looked at the
            packages and the next one wrote the list again.
        """
        listed = json.dumps({"version": 1, "lanes": list(lanes)})
        cloudparts.packed(github.read_json, github.replace)(self.out / cloudparts.LIST, listed)
        cloudparts.sync((self.out, self.council, self.scripts / "cloudstat.py"), now, github.read_json, github.replace)
        cloudparts.packed(github.read_json, github.replace)(self.out / cloudparts.LIST, listed)
        found = json.loads((self.out / cloudparts.LIST).read_text(encoding="utf-8"))["lanes"]
        return {one["topic"]: (one["package"]["state"], one["package"]["reason"]) if "package" in one else ("none", "") for one in found}

    def error(self) -> str:
        return json.loads((self.out / cloudparts.PACKAGES).read_text(encoding="utf-8"))["error"]

    def loads(self) -> int:
        file = self.bin / "curl-calls"
        return len(file.read_text(encoding="utf-8").splitlines()) if file.exists() else 0

    def held(self) -> list[str]:
        """Returns:
            Every file and folder below the packages of the week.
        """
        week = self.council / "private" / "packages" / "2026-52"
        return sorted(str(path.relative_to(week)) for path in week.rglob("*")) if week.exists() else []


class TestChecked(PackagesCase):
    def test_a_whole_package_lies_in_its_private_folder_reads_checked_and_is_loaded_once(self):
        lane = self.lane("fix-a", good())
        found = [self.turn(lane) for _ in range(2)]
        self.assertEqual(found, [{"fix-a": ("checked", "")}] * 2)
        self.assertEqual(self.loads(), 1)
        folder = "fix-a-20261223T042000Z"
        self.assertEqual(self.held(), sorted([folder, f"{folder}/notes", *(f"{folder}/{name}" for name in WORDS)]))
        packages = self.council / "private" / "packages"
        self.assertEqual((packages / "2026-52" / folder / "PRIVATE.md").read_text(encoding="utf-8"), SECRET)
        modes = {stat.S_IMODE(path.stat().st_mode) for path in (packages, packages / "2026-52", packages / "2026-52" / folder)}
        self.assertEqual((modes, stat.S_IMODE((packages / "2026-52" / folder / "PRIVATE.md").stat().st_mode)), ({0o700}, 0o600))
        self.assertNotIn(SECRET, "".join(file.read_text(encoding="utf-8") for file in self.out.iterdir()))

    def test_a_newer_package_is_loaded_and_a_broken_one_leaves_the_checked_one(self):
        self.turn(self.lane("fix-a", good()))
        kept = self.held()
        name = "fix-a-20261223T050000Z.zip"
        (self.share / name).write_bytes(b"no zip")
        broken = self.lane("fix-a", None, name=name, bytes=6, sha256=hashlib.sha256(b"no zip").hexdigest())
        self.assertEqual(self.turn(broken)["fix-a"][0], "refused")
        self.assertEqual(self.held(), kept)
        self.turn(broken)
        self.assertEqual(self.loads(), 2)

    def test_the_password_file_is_only_named_to_curl_which_reads_no_other_settings(self):
        self.turn(self.lane("fix-a", good()))
        argv = json.loads((self.bin / "curl-calls").read_text(encoding="utf-8"))
        self.assertEqual(argv[:3], ["-q", "-K", str(self.access)])
        self.assertEqual(argv[-1], "https://cloud.example/dav/fix-a-20261223T042000Z.zip")
        self.assertNotIn("never read", " ".join(argv))


class TestStates(PackagesCase):
    def test_none_asked_and_on_its_way_until_half_an_hour_after_it_was_named(self):
        bare = {"topic": "fix-b", "repository": "o/r", "status": None}
        asked = {**bare, "topic": "fix-c", "messages": [{"kind": "say"}, {"kind": "handover"}]}
        late = self.lane("fix-a", None)
        self.assertEqual(self.turn_at(NAMED + 1799, bare, asked, late), {"fix-b": ("none", ""), "fix-c": ("asked", ""), "fix-a": ("on-its-way", "")})
        self.assertEqual(self.turn_at(NAMED + 1800, late), {"fix-a": ("refused", "it did not arrive within 30 minutes")})
        late = self.lane("fix-a", good())
        self.assertEqual(self.turn_at(NAMED + 1900, late), {"fix-a": ("checked", "")})

    def test_a_silent_side_is_named_keeps_the_last_state_and_does_not_hold_up_the_next_package(self):
        lanes = (self.lane("fix-a", good()), self.lane("fix-b", good()))
        for name, text in (("curl-code", "503"), ("gh-says", "gh: HTTP 502")):
            with self.subTest(name=name):
                (self.bin / name).write_text(text, encoding="utf-8")
                self.assertEqual(self.turn(*lanes), {"fix-a": ("on-its-way", ""), "fix-b": ("on-its-way", "")})
                self.assertRegex(self.error(), "curl exit 7, HTTP 503|GitHub did not answer")
                self.assertNotIn("password", self.error())
                (self.bin / name).unlink()
        self.assertEqual({state for state, _ in self.turn(*lanes).values()}, {"checked"})

    def test_a_commit_that_is_not_on_github_is_refused_unloaded_until_it_is_there(self):
        lane = self.lane("fix-a", good())
        (self.bin / "gh-says").write_text("gh: No commit found (HTTP 422)", encoding="utf-8")
        self.assertEqual((self.turn(lane)["fix-a"], self.loads()), (("refused", "the commit it names is not on GitHub"), 0))
        (self.bin / "gh-says").unlink()
        self.assertEqual(self.turn(lane)["fix-a"], ("checked", ""))

    def test_wrong_settings_load_nothing_and_never_name_the_password_file(self):
        lane = self.lane("fix-a", good())
        for changed, mode in (({"url": "http://cloud.example/"}, 0o600), ({"url": "https://cloud.example"}, 0o600), ({"access": "/nowhere/key-file"}, 0o600), ({"access": str(self.bin)}, 0o600), ({}, 0o640)):
            with self.subTest(changed=changed, mode=mode):
                self.configure(**changed)
                self.access.chmod(mode)
                self.assertEqual(self.turn(lane)["fix-a"][0], "on-its-way")
                self.assertIn(str(self.settings), self.error())
                self.assertNotIn("key-file", self.error())
        self.assertEqual(self.loads(), 0)
        self.assertEqual((self.turn(), self.error()), ({}, ""))


class TestList(PackagesCase):
    def test_only_the_list_gets_packages_and_every_other_file_passes_as_it_is(self):
        write = cloudparts.packed(github.read_json, github.replace)
        write(self.out / "cloud-questions.json", '{"told": {}}')
        self.assertEqual((self.out / "cloud-questions.json").read_text(encoding="utf-8"), '{"told": {}}')


class TestRefused(PackagesCase):
    def refused(self, reason: str, lane: dict) -> None:
        with self.subTest(reason=reason):
            state, said = self.turn(lane)["fix-a"]
            self.assertEqual(state, "refused")
            self.assertIn(reason, said)
            self.assertEqual(self.held(), [])

    def test_what_the_status_says_must_fit_the_file(self):
        self.refused("its size", self.lane("fix-a", good(), bytes=5))
        self.refused("its checksum", self.lane("fix-a", good(), sha256="0" * 64))
        self.refused("names no checksum", self.lane("fix-a", good(), sha256="x"))
        self.refused("not the topic", self.lane("fix-a", good(), name="fix-b-20261223T042000Z.zip"))
        self.refused("not the topic", self.lane("fix-a", good(), name="fix-a-20261223T042000Z.zip/../x"))
        self.refused("no size up to 100 MB", self.lane("fix-a", good(), bytes=(100 << 20) + 1))
        self.refused("no size up to 100 MB", self.lane("fix-a", good(), bytes=True))
        self.refused("names no commit", self.lane("fix-a", good(), commit="main"))
        self.refused("names no time", self.lane("fix-a", good(), at="soon"))

    def test_a_package_that_is_not_exactly_the_four_parts_is_refused(self):
        self.refused("PRIVATE.md is missing", self.lane("fix-a", good(**{"PRIVATE.md": None})))
        self.refused("notes/ holds no file", self.lane("fix-a", good(**{"notes/one.md": None, "notes/": ""})))
        self.refused("HANDOVER.md is empty", self.lane("fix-a", good(**{"HANDOVER.md": " \n"})))
        self.refused("none of the four parts", self.lane("fix-a", good(**{"run.sh": "x"})))

    def test_nothing_leads_out_of_the_folder(self):
        for name in ("../x", "/etc/x", "notes/../../x", "notes//x", "notes/./x", "notes\\x", "notes/a\nb", f"notes/{'x' * 200}"):
            self.refused("leads outside or cannot be read", self.lane("fix-a", good(**{name: "x"})))
        self.refused("something else than plain files", self.lane("fix-a", zipped([*WORDS.items(), (link("notes/link"), "/etc")])))
        self.assertEqual([path.name for path in self.council.iterdir()], ["private"])

    def test_two_files_of_one_name_are_refused_also_when_only_the_case_differs_or_one_is_a_folder(self):
        for name in ("notes/one.md", "notes/ONE.md", "notes/one.md/x"):
            self.refused("two files of one name", self.lane("fix-a", zipped([*WORDS.items(), (name, "x")])))

    def test_a_bomb_a_crowd_and_a_broken_zip_are_refused(self):
        bomb = good(**{"notes/zero": b"\0" * ((100 << 20) + 1)})
        self.assertLess(len(bomb), 1 << 20)
        self.refused("grows over 100 MB", self.lane("fix-a", bomb))
        crowd = zipped([*WORDS.items(), *((f"notes/{number}", "") for number in range(2000))])
        self.refused("at most 2000 files", self.lane("fix-a", crowd))
        self.refused("no plain zip", self.lane("fix-a", b"PK"))
        broken = bytearray(good(**{"notes/one.md": "words " * 500}))
        broken[broken.index(b"notes/one.md") + 20] ^= 0xFF
        self.refused("cannot be read", self.lane("fix-a", bytes(broken)))

    def test_a_package_that_could_take_all_memory_is_refused_unread_and_none_ends_the_run_of_the_others(self):
        for method in (zipfile.ZIP_LZMA, zipfile.ZIP_BZIP2):
            entry = zipfile.ZipInfo("notes/two.md")
            entry.compress_type = method
            self.refused("another way than stored or deflated", self.lane("fix-a", zipped([*WORDS.items(), (entry, "x")])))
        keep = cloudpart_packages.cloudunpack.keep
        with unittest.mock.patch.object(cloudpart_packages.cloudunpack, "keep", side_effect=[MemoryError, unittest.mock.DEFAULT], wraps=keep):
            found = self.turn(self.lane("fix-b", good()), self.lane("fix-c", good()))
        self.assertEqual((found, self.error()), ({"fix-b": ("on-its-way", ""), "fix-c": ("checked", "")}, "fix-b: MemoryError"))

    def test_a_link_in_the_shared_folder_leads_no_package_out_of_it(self):
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir(mode=0o700)
        (self.council / "private").mkdir(mode=0o700)
        os.symlink(elsewhere, self.council / "private" / "packages")
        self.assertEqual(self.turn(self.lane("fix-a", good()))["fix-a"][0], "on-its-way")
        self.assertNotEqual(self.error(), "")
        self.assertEqual((self.loads(), list(elsewhere.iterdir())), (0, []))


if __name__ == "__main__":
    unittest.main()
