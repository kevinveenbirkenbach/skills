from __future__ import annotations

import base64
import copy
import hashlib
import importlib.util
import io
import json
import stat
import tarfile
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

SPEC = importlib.util.spec_from_file_location("vendor_fetch", Path(__file__).resolve().parents[1] / "orchestrator" / "vendor" / "fetch.py")
fetch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fetch)
CONTENT = b"window.mermaid = {};\n"
SOURCE = "https://registry.npmjs.org/mermaid/-/mermaid-0.0.1.tgz"
SEVERAL_SOURCE = "https://registry.npmjs.org/three/-/three-0.0.1.tgz"
UPSTREAM = {
    "package/LICENSE": b"MIT\n",
    "package/examples/jsm/loaders/L.js": b"import { A } from 'three';\nimport { b } from '../utils/B.js';\n",
    "package/examples/jsm/utils/B.js": b"import { A } from 'three';\nexport const b = 1;\n",
}
SERVED = {
    "LICENSE": b"MIT\n",
    "addons/loaders/L.js": b"import { A } from './three.module.js';\nimport { b } from './b.js';\n",
    "addons/utils/B.js": b"import { A } from './three.module.js';\nexport const b = 1;\n",
}
TARGETS = {
    "LICENSE": ("package/LICENSE", []),
    "addons/loaders/L.js": ("package/examples/jsm/loaders/L.js", [["from 'three';", "from './three.module.js';"], ["from '../utils/B.js';", "from './b.js';"]]),
    "addons/utils/B.js": ("package/examples/jsm/utils/B.js", [["from 'three';", "from './three.module.js';"]]),
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def integrity(data: bytes) -> str:
    return "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()


def packed_files(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path, content in files.items():
            entry = tarfile.TarInfo(path)
            entry.size = len(content)
            archive.addfile(entry, io.BytesIO(content))
    return buffer.getvalue()


def packed(content: bytes) -> bytes:
    return packed_files({"package/dist/mermaid.min.js": content})


def answer(data: bytes) -> mock.MagicMock:
    response = mock.MagicMock()
    response.__enter__.return_value.read.side_effect = lambda limit: data[:limit]
    return response


def several_pin(data: bytes) -> dict:
    """Args:
        data: the tarball whose integrity the pin names.

    Returns:
        A pin of the three files of TARGETS, each served as SERVED holds it.
    """
    files = {target: {"path": path, "sha256": sha256(SERVED[target]), "rewrite": rewrite, "upstream": sha256(UPSTREAM[path])} for target, (path, rewrite) in TARGETS.items()}
    return {"package": "three", "source": SEVERAL_SOURCE, "integrity": integrity(data), "files": files}


def written(folder: Path) -> list[str]:
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file() and path.name != "PIN.json")


class TestVendorFetch(unittest.TestCase):
    def folder(self, tmp: str, data: bytes, source: str = SOURCE) -> Path:
        folder = Path(tmp) / "mermaid"
        folder.mkdir()
        pin = {"file": "mermaid.min.js", "sha256": hashlib.sha256(CONTENT).hexdigest(), "source": source, "path": "package/dist/mermaid.min.js",
               "integrity": "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()}
        (folder / "PIN.json").write_text(json.dumps(pin), encoding="utf-8")
        return folder

    def test_check_reports_a_missing_file_and_downloads_nothing(self):
        with TemporaryDirectory() as tmp, mock.patch.object(fetch.urllib.request, "urlopen") as urlopen:
            self.assertIn("missing or differs", fetch.ensure(self.folder(tmp, packed(CONTENT)), check=True))
            urlopen.assert_not_called()

    def test_a_good_tarball_writes_the_pinned_file_and_a_second_run_keeps_it(self):
        data = packed(CONTENT)
        with TemporaryDirectory() as tmp, mock.patch.object(fetch.urllib.request, "urlopen", return_value=answer(data)) as urlopen:
            folder = self.folder(tmp, data)
            self.assertIsNone(fetch.ensure(folder, check=False))
            self.assertEqual((folder / "mermaid.min.js").read_bytes(), CONTENT)
            self.assertTrue((folder / "mermaid.min.js").stat().st_mode & stat.S_IROTH)
            self.assertIsNone(fetch.ensure(folder, check=True))
            self.assertEqual(urlopen.call_count, 1)

    def test_a_tampered_tarball_or_a_foreign_source_is_refused_and_writes_nothing(self):
        good = packed(CONTENT)
        for served, source, words in ((packed(b"evil();\n"), SOURCE, "integrity"), (good, "https://example.com/mermaid.tgz", "no registry.npmjs.org tarball"),
                                      (good, SOURCE.replace(".tgz", ".zip"), "no registry.npmjs.org tarball")):
            with self.subTest(source=source, words=words), TemporaryDirectory() as tmp, mock.patch.object(fetch.urllib.request, "urlopen", return_value=answer(served)):
                folder = self.folder(tmp, good, source)
                self.assertIn(words, fetch.ensure(folder, check=False))
                self.assertFalse((folder / "mermaid.min.js").exists())

    def test_a_rank_shaped_pin_of_committed_files_is_left_alone(self):
        pin = {"package": "@kevinveenbirkenbach/rank", "commit": "0" * 40, "source": "https://github.com/kevinveenbirkenbach/rank", "files": {"a.mjs": sha256(b"a")}, "license": "MIT"}
        with TemporaryDirectory() as tmp, mock.patch.object(fetch.urllib.request, "urlopen") as urlopen:
            folder = Path(tmp) / "rank"
            folder.mkdir()
            (folder / "PIN.json").write_text(json.dumps(pin), encoding="utf-8")
            self.assertEqual((fetch.ensure(folder, check=True), fetch.ensure(folder, check=False)), (None, None))
            self.assertEqual(written(folder), [])
            urlopen.assert_not_called()


class TestVendorFetchSeveralFiles(unittest.TestCase):
    def folder(self, tmp: str, pin: dict) -> Path:
        folder = Path(tmp) / "three"
        folder.mkdir()
        (folder / "PIN.json").write_text(json.dumps(pin), encoding="utf-8")
        return folder

    def test_a_multi_file_pin_writes_every_rewritten_file_from_one_download_and_a_second_run_keeps_them(self):
        data = packed_files(UPSTREAM)
        with TemporaryDirectory() as tmp, mock.patch.object(fetch.urllib.request, "urlopen", return_value=answer(data)) as urlopen:
            folder = self.folder(tmp, several_pin(data))
            self.assertIsNone(fetch.ensure(folder, check=False))
            self.assertEqual({name: (folder / name).read_bytes() for name in written(folder)}, SERVED)
            self.assertTrue(all((folder / name).stat().st_mode & stat.S_IROTH for name in SERVED))
            self.assertIsNone(fetch.ensure(folder, check=False))
            self.assertIsNone(fetch.ensure(folder, check=True))
            self.assertEqual(urlopen.call_count, 1)

    def test_only_the_missing_file_is_fetched_and_a_present_one_is_not_rewritten(self):
        data = packed_files(UPSTREAM)
        with TemporaryDirectory() as tmp, mock.patch.object(fetch.urllib.request, "urlopen", return_value=answer(data)):
            folder = self.folder(tmp, several_pin(data))
            self.assertIsNone(fetch.ensure(folder, check=False))
            kept = folder / "LICENSE"
            before = kept.stat().st_mtime_ns
            (folder / "addons/utils/B.js").unlink()
            self.assertIsNone(fetch.ensure(folder, check=False))
            self.assertEqual(((folder / "addons/utils/B.js").read_bytes(), kept.stat().st_mtime_ns), (SERVED["addons/utils/B.js"], before))

    def test_a_missing_anchor_a_tampered_tarball_an_sha_mismatch_or_a_path_outside_is_refused_and_writes_nothing(self):
        data = packed_files(UPSTREAM)
        tampered = packed_files({**UPSTREAM, "package/examples/jsm/utils/B.js": b"import { A } from 'three';\nevil();\n"})
        anchor, served, upstream, outside = (copy.deepcopy(several_pin(data)) for _ in range(4))
        anchor["files"]["addons/utils/B.js"]["rewrite"].append(["from 'absent';", "from './absent.js';"])
        served["files"]["addons/utils/B.js"]["sha256"] = sha256(b"other")
        upstream["integrity"] = integrity(tampered)
        outside["files"]["../escape.js"] = outside["files"].pop("addons/utils/B.js")
        cases = ((anchor, data, "rewrite anchor"), (several_pin(data), tampered, "integrity"), (served, data, "differ from their pinned sha256"),
                 (upstream, tampered, "upstream sha256"), (outside, data, "leave the vendor folder"))
        for pin, given, words in cases:
            with self.subTest(words=words), TemporaryDirectory() as tmp, mock.patch.object(fetch.urllib.request, "urlopen", return_value=answer(given)):
                folder = self.folder(tmp, pin)
                self.assertIn(words, fetch.ensure(folder, check=False))
                self.assertEqual(sorted(Path(tmp).rglob("*")), [folder, folder / "PIN.json"])

    def test_check_reports_a_missing_target_and_downloads_nothing(self):
        data = packed_files(UPSTREAM)
        with TemporaryDirectory() as tmp, mock.patch.object(fetch.urllib.request, "urlopen") as urlopen:
            folder = self.folder(tmp, several_pin(data))
            (folder / "LICENSE").write_bytes(SERVED["LICENSE"])
            (folder / "addons/loaders").mkdir(parents=True)
            (folder / "addons/loaders/L.js").write_bytes(SERVED["addons/loaders/L.js"])
            self.assertEqual(fetch.ensure(folder, check=True), f"{folder / 'addons/utils/B.js'} is missing or differs from its pinned sha256")
            urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
