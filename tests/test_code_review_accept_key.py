from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from review_support import SKILL

sys.path.insert(0, str(SKILL / "scripts"))

import review_lenses

SECURITY = next(lens for lens in review_lenses.LENSES if lens.name == "security")


class AcceptKeyTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        self.accepted = folder / "security-accepted.jsonl"
        watch = folder / "watch.py"
        watch.write_text(
            "from pathlib import Path\n"
            f"ACCEPTED = Path({str(self.accepted)!r})\n"
            f"KEPT_ACCEPTED = Path({str(folder / 'kept.jsonl')!r})\n"
        )
        patcher = mock.patch.object(review_lenses, "WATCH", watch)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_an_accept_changes_the_security_version(self) -> None:
        before = review_lenses.version(SECURITY)
        self.accepted.write_text('{"rule": "MEDUSA-X"}\n')
        self.assertNotEqual(before, review_lenses.version(SECURITY))


if __name__ == "__main__":
    unittest.main()
