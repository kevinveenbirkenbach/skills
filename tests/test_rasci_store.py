from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RASCI = REPO_ROOT / "skills" / "kvb-org-rasci" / "scripts" / "rasci.py"
OLD_END = "2020-01-01T00:00:00+00:00"


class TestRasciStore(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "council"
        self.root.mkdir()
        self.enterContext(unittest.mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.root)}))
        spec = importlib.util.spec_from_file_location("rasci_store_under_test", RASCI)
        self.rasci = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.rasci)
        self.db = self.root / "rasci.json"

    def write(self, tasks: dict[str, dict]) -> None:
        self.db.write_text(json.dumps(tasks, indent=1, sort_keys=True), encoding="utf-8")
        self.db.chmod(0o600)

    def node(self, path: Path) -> tuple[int, int]:
        info = path.stat()
        return info.st_ino, info.st_mtime_ns

    def test_a_pass_that_changes_nothing_leaves_the_register_file_as_it_was(self):
        self.write({"work/a": {"roles": {}, "status": "running", "updated": "x"}})
        before = self.node(self.db)
        with self.rasci.database():
            pass
        with self.rasci.database() as tasks:
            tasks["work/a"]["roles"] = {}
        self.assertEqual(self.node(self.db), before)

    def test_a_changed_row_is_written_and_stamped_and_a_missing_register_is_created(self):
        self.write({"work/a": {"roles": {}, "status": "running"}})
        before = self.node(self.db)
        with self.rasci.database() as tasks:
            tasks["work/a"]["title"] = "Alpha"
        self.assertNotEqual(self.node(self.db), before)
        row = json.loads(self.db.read_text(encoding="utf-8"))["work/a"]
        self.assertEqual(row["title"], "Alpha")
        self.assertIn("updated", row)
        self.db.unlink()
        with self.rasci.database():
            pass
        self.assertEqual(json.loads(self.db.read_text(encoding="utf-8")), {})

    def test_a_row_that_aged_out_still_moves_to_the_archive_in_an_unchanged_pass(self):
        self.write({"work/a": {"roles": {}, "status": "running"}, "work/old": {"roles": {}, "status": "done", "end": OLD_END}})
        with self.rasci.database():
            pass
        self.assertEqual(list(json.loads(self.db.read_text(encoding="utf-8"))), ["work/a"])
        self.assertEqual(list(json.loads((self.root / "rasci-archive.json").read_text(encoding="utf-8"))), ["work/old"])


if __name__ == "__main__":
    unittest.main()
