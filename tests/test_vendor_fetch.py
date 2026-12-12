from __future__ import annotations

import base64
import hashlib
import importlib.util
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SPEC = importlib.util.spec_from_file_location("vendor_fetch", Path(__file__).resolve().parents[1] / "orchestrator" / "vendor" / "fetch.py")
fetch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fetch)
CONTENT = b"window.mermaid = {};\n"
SOURCE = "https://registry.npmjs.org/mermaid/-/mermaid-0.0.1.tgz"


def packed(content: bytes) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        entry = tarfile.TarInfo("package/dist/mermaid.min.js")
        entry.size = len(content)
        archive.addfile(entry, io.BytesIO(content))
    return buffer.getvalue()


def answer(data: bytes) -> mock.MagicMock:
    response = mock.MagicMock()
    response.__enter__.return_value.read.side_effect = lambda limit: data[:limit]
    return response


class TestVendorFetch(unittest.TestCase):
    def folder(self, tmp: str, data: bytes, source: str = SOURCE) -> Path:
        folder = Path(tmp) / "mermaid"
        folder.mkdir()
        pin = {"file": "mermaid.min.js", "sha256": hashlib.sha256(CONTENT).hexdigest(), "source": source, "path": "package/dist/mermaid.min.js",
               "integrity": "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()}
        (folder / "PIN.json").write_text(json.dumps(pin), encoding="utf-8")
        return folder

    def test_check_reports_a_missing_file_and_downloads_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fetch.urllib.request, "urlopen") as urlopen:
            self.assertIn("missing or differs", fetch.ensure(self.folder(tmp, packed(CONTENT)), check=True))
            urlopen.assert_not_called()

    def test_a_good_tarball_writes_the_pinned_file_and_a_second_run_keeps_it(self):
        data = packed(CONTENT)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fetch.urllib.request, "urlopen", return_value=answer(data)) as urlopen:
            folder = self.folder(tmp, data)
            self.assertIsNone(fetch.ensure(folder, check=False))
            self.assertEqual((folder / "mermaid.min.js").read_bytes(), CONTENT)
            self.assertIsNone(fetch.ensure(folder, check=True))
            self.assertEqual(urlopen.call_count, 1)

    def test_a_tampered_tarball_or_a_foreign_source_is_refused_and_writes_nothing(self):
        good = packed(CONTENT)
        for served, source, words in ((packed(b"evil();\n"), SOURCE, "integrity"), (good, "https://example.com/mermaid.tgz", "no registry.npmjs.org tarball"),
                                      (good, SOURCE.replace(".tgz", ".zip"), "no registry.npmjs.org tarball")):
            with self.subTest(source=source, words=words), tempfile.TemporaryDirectory() as tmp, mock.patch.object(fetch.urllib.request, "urlopen", return_value=answer(served)):
                folder = self.folder(tmp, good, source)
                self.assertIn(words, fetch.ensure(folder, check=False))
                self.assertFalse((folder / "mermaid.min.js").exists())

    def test_a_pin_of_a_committed_file_is_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "rank"
            folder.mkdir()
            (folder / "PIN.json").write_text(json.dumps({"files": ["a.mjs"], "source": "x"}), encoding="utf-8")
            self.assertIsNone(fetch.ensure(folder, check=True))


if __name__ == "__main__":
    unittest.main()
