from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from review_support import SKILL

sys.path.insert(0, str(SKILL / "scripts"))

import review_accepted
import review_lenses

SECURITY = next(lens for lens in review_lenses.LENSES if lens.name == "security")
CHANGED = ("src/app.py", "src/two.py")


def row(path: str) -> str:
    return json.dumps({"rule": "MEDUSA-X", "path": path, "sha1": "0" * 40}) + "\n"


class AcceptKeyTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        self.accepted, self.kept = folder / "security-accepted.jsonl", folder / "kept.jsonl"
        watch = folder / "watch.py"
        watch.write_text(f"from pathlib import Path\nACCEPTED = Path({str(self.accepted)!r})\nKEPT_ACCEPTED = Path({str(self.kept)!r})\n")
        patcher = mock.patch.object(review_accepted, "WATCH", watch)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.accepted.write_text(row("src/app.py") + row("src/other.py"))
        self.before = review_lenses.version(SECURITY, CHANGED)

    def add(self, listing: Path, text: str) -> None:
        with listing.open("a") as rows:
            rows.write(text)

    def test_an_accept_on_a_changed_path_changes_the_security_version(self) -> None:
        self.add(self.accepted, row("src/two.py"))
        self.assertNotEqual(self.before, review_lenses.version(SECURITY, CHANGED))

    def test_an_accept_on_another_path_keeps_the_security_version(self) -> None:
        self.add(self.accepted, row("docs/other.md"))
        self.assertEqual(self.before, review_lenses.version(SECURITY, CHANGED))

    def test_the_kept_copy_catching_up_in_any_order_keeps_the_security_version(self) -> None:
        self.add(self.accepted, row("src/two.py"))
        ahead = review_lenses.version(SECURITY, CHANGED)
        self.kept.write_text(row("src/two.py") + row("docs/other.md") + row("src/app.py"))
        self.assertEqual(ahead, review_lenses.version(SECURITY, CHANGED))

    def test_a_row_only_the_kept_copy_holds_changes_the_security_version(self) -> None:
        self.kept.write_text(row("src/two.py"))
        self.assertNotEqual(self.before, review_lenses.version(SECURITY, CHANGED))

    def test_a_row_that_names_no_path_changes_the_version_of_every_change(self) -> None:
        before = {paths: review_lenses.version(SECURITY, paths) for paths in (CHANGED, ("docs/other.md",))}
        for broken in ("no json\n", "[]\n", '{"rule": "MEDUSA-X"}\n', '{"path": ["src/app.py"]}\n'):
            self.accepted.write_text(row("src/app.py") + row("src/other.py") + broken)
            for paths, version in before.items():
                with self.subTest(broken=broken, paths=paths):
                    self.assertNotEqual(version, review_lenses.version(SECURITY, paths))


if __name__ == "__main__":
    unittest.main()
