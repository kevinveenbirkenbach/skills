from __future__ import annotations

import hashlib
import json
import unittest

from review_support import ReviewCase, change, git, script

MB = 1000 * 1000
KB = 1024
LIMIT = 20 * 1000


def row(number: int) -> str:
    return json.dumps({"id": number, "name": f"row {number}"})


def data(size: int) -> str:
    rows, held = [], 0
    while held < size:
        rows.append(row(len(rows)))
        held += len(rows[-1]) + 1
    return "\n".join(rows) + "\n"


def code(size: int) -> str:
    return "".join(f"VALUE_{number:06d} = {number}\n" for number in range(size // 20 + 1))


class BriefCase(ReviewCase):
    def brief(self, files: dict[str, str], lens: str) -> str:
        """Returns:
            The brief of a change that adds nothing but files to a branch
            whose other change was read before.
        """
        self.record("standards", [])
        self.record("legal", [])
        change(self.repo, files, "files")
        return self.ok("brief", "--repo", str(self.repo), "--target", self.target, "--lens", lens)


class LargeFiles(BriefCase):
    def test_a_data_file_of_one_megabyte_is_named_and_the_brief_stays_small(self) -> None:
        for path, text in (("data/rows.jsonl", data(MB)), ("data/one-line.json", json.dumps(["x" * 90] * (MB // 100))), ("data/over.csv", data(script("review_scope").MAX_BYTES + 1))):
            with self.subTest(path=path):
                brief = self.brief({path: text}, "standards")
                self.assertIn(path, brief)
                self.assertLess(len(brief.encode()), LIMIT)

    def test_a_named_file_shows_its_size_checksum_changed_lines_and_first_lines(self) -> None:
        text = data(60 * KB)
        self.brief({"data/rows.jsonl": text}, "standards")
        self.record("standards", [])
        other = text.replace(row(700), row(701))
        brief = self.brief({"data/rows.jsonl": other}, "standards")
        blob = hashlib.sha1(b"blob %d\0" % len(other) + other.encode()).hexdigest()
        self.assertIn(f"data/rows.jsonl: {len(other)} bytes, checksum {blob}, changed: 1-{len(other.splitlines())}\n| {row(0)}\n", brief)
        self.assertNotIn(row(30), brief)

    def test_a_file_that_shrank_from_one_megabyte_is_named_too(self) -> None:
        change(self.repo, {"data/rows.jsonl": data(MB)}, "large")
        self.base = script("review_scope").commit(self.repo, "HEAD")
        self.target = f"range {self.base}..HEAD"
        change(self.repo, {"data/rows.jsonl": "{}\n"}, "small")
        brief = self.ok("brief", "--repo", str(self.repo), "--target", self.target, "--lens", "standards")
        self.assertLess(len(brief.encode()), LIMIT)
        self.assertIn("data/rows.jsonl: 3 bytes", brief)

    def test_a_submodule_that_moved_has_no_bytes_here_and_still_a_brief(self) -> None:
        for number in "12":
            git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{number * 40},lib")
            brief = self.ok("brief", "--repo", str(self.repo), "--target", "staged", "--lens", "standards")
            self.assertIn(f"+Subproject commit {number * 40}", brief)
            git(self.repo, "commit", "-qm", f"lib {number}")

    def test_the_limit_follows_the_kind_of_the_file(self) -> None:
        cases = (("data/rows.jsonl", data(40 * KB), True), ("data/rows.jsonl", data(60 * KB), False), ("src/big.py", code(100 * KB), True), ("src/big.py", code(210 * KB), False),
                 ("src/made.py", f"# DO NOT EDIT\n{code(60 * KB)}", False), ("web/app.min.js", code(60 * KB), False))
        for path, text, quoted in cases:
            with self.subTest(path=path, size=len(text)):
                self.assertIs(f"+{text.splitlines()[20]}\n" in self.brief({path: text}, "standards"), quoted)


class RulesOfABrief(BriefCase):
    def setUp(self) -> None:
        super().setUp()
        change(self.repo, {"docs/contributing/style.md": "# Style\n\nApplies to: programs\n\n## Names of variables\n"}, "rules")
        self.base = script("review_scope").commit(self.repo, "HEAD")
        self.target = f"range {self.base}..HEAD"

    def standards(self) -> list[str]:
        return self.plan()["standards"]

    def test_a_readme_is_read_against_no_rule_that_is_only_for_programs(self) -> None:
        change(self.repo, {"README.md": "# App\n\nText.\n"}, "readme")
        brief = self.ok("brief", "--repo", str(self.repo), "--target", self.target, "--lens", "standards")
        self.assertNotIn("docs/contributing/style.md", brief)
        self.assertNotIn("tests.md", brief)
        self.assertIn("AGENTS.md:1 # Agents", brief)
        self.assertEqual(self.standards(), ["AGENTS.md", "CONTRIBUTING.md"])

    def test_negative_control_a_program_beside_it_brings_the_rule_for_itself_alone(self) -> None:
        change(self.repo, {"README.md": "# App\n\nText.\n", "src/new.py": "NEW = 1\n"}, "both")
        brief = self.ok("brief", "--repo", str(self.repo), "--target", self.target, "--lens", "standards")
        self.assertIn("docs/contributing/style.md is only for programs\ndocs/contributing/style.md:1 # Style", brief)
        self.assertIn("docs/contributing/style.md", self.standards())


if __name__ == "__main__":
    unittest.main()
