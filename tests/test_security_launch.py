"""What medusa gets of a session, and which files it has a scanner for, in the cloud and with --base."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import test_security_cloud as cloud

LAPTOP = ("--base", "main")


class TestLaunch(cloud.CloudCase):
    def test_medusa_gets_no_key_of_the_session_and_the_way_to_the_network_only_with_linters(self):
        self.write("app.py", "print(2)\n")
        for way, commands in (((), ("secrets", "scan")), (LAPTOP, ("scan",))):
            self.assertEqual(self.scan(*way, SOME_TOKEN=cloud.KEY, MEDUSA_SOME="yes", https_proxy="http://proxy.invalid").returncode, 0)
            for command in commands:
                with self.subTest(way=way, command=command):
                    path = self.bin / f"given-{command}.json"
                    given = json.loads(path.read_text(encoding="utf-8"))
                    path.unlink()
                    self.assertEqual((cloud.KEY in given.values(), given["MEDUSA_SOME"], "https_proxy" in given), (False, "yes", way == LAPTOP))

    def test_a_file_without_a_scanner_is_not_covered_until_a_linter_reads_it(self):
        self.write("app.py", "print(2)\n")
        self.write("odd.json", "MARK-UNREAD\n")
        self.assertIn("1 file not covered", self.ended(self.scan(), 4, "open"))
        self.assertIn("in 1 file; not covered: odd.json)", self.scan(*LAPTOP).stdout)
        self.program("linter", "#!/bin/sh\n")
        self.ended(self.scan(), 0, "clean")
        self.assertIn("in 2 files)", self.scan(*LAPTOP).stdout)

    def test_a_change_of_files_without_a_scanner_gets_no_number(self):
        self.write("odd.json", "MARK-UNREAD\n")
        result = self.scan(*LAPTOP, "--json")
        answer = json.loads(result.stdout)
        self.assertEqual((result.returncode, answer["security"], answer["nothing"]), (4, None, True))

    def test_a_medusa_among_the_packages_of_the_user_scans(self):
        python = Path(sys.executable).resolve()
        asked = subprocess.run([python, "-m", "site", "--user-site"], env={"HOME": str(self.home)}, capture_output=True, text=True, check=False)
        shutil.move(next(self.bin.parent.glob("lib/*/site-packages")), asked.stdout.strip())
        self.program("medusa", cloud.FAKE.format(shebang=python))
        self.write("app.py", "print(2)\n")
        result = self.scan(*LAPTOP)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_a_medusa_that_does_not_name_its_scanners_gives_no_number_in_the_cloud(self):
        self.write("app.py", "print(2)\n")
        scanners = next(self.bin.parent.rglob("scanners/__init__.py"))
        for text, code in (("", 0), ("registry = 1\n", 4)):
            with self.subTest(text=text):
                scanners.write_text(text, encoding="utf-8")
                self.assertEqual(self.ended(self.scan(), 4, "open"), "no number: medusa gives no readable report")
                result = self.scan(*LAPTOP)
                self.assertEqual((result.returncode, "does not name its scanners" in result.stderr), (code, code == 0))


if __name__ == "__main__":
    unittest.main()
