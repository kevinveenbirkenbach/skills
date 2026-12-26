from __future__ import annotations

import json
import unittest

from review_support import STORE, ReviewCase, change, git, script, starts, store_module

HEADER = ('msgid ""\nmsgstr ""\n"Project-Id-Version: security\\n"\n"Language: {lang}\\n"\n"MIME-Version: 1.0\\n"\n'
          '"Content-Type: text/plain; charset=UTF-8\\n"\n"Content-Transfer-Encoding: 8bit\\n"\n"Plural-Forms: nplurals=2; plural=(n != 1);\\n"\n')
IDS = ("Scan", "Alerts")
RANGED = ("security", "waivers")
WAIVED = "# nocheck" + ": test.text-presence -- reason"


def catalog(lang: str, ids: tuple[str, ...] = IDS, placeholder: str = "count") -> str:
    """Args:
        lang: the catalog's language.
        ids: its plain msgids besides the python-format one.
        placeholder: the name its msgstr gives the format argument; any
            other than count breaks the format string.
    """
    entries = [f'#, python-format\nmsgid "%(count)s alerts"\nmsgstr "%({placeholder})s {lang}"\n'] + [f'msgid "{name}"\nmsgstr "{name} {lang}"\n' for name in ids]
    return "\n".join([HEADER.format(lang=lang), *entries])


def catalogs(count: int, **odd: str) -> dict[str, str]:
    """Args:
        count: the languages, l000 upwards, of the security domain.
        odd: per language the catalog text that replaces its generated one.
    """
    langs = [f"l{index:03d}" for index in range(count)]
    return {f"locale/{lang}/LC_MESSAGES/security.po": odd.get(lang, catalog(lang)) for lang in langs}


class CatalogCase(ReviewCase):
    def run_report(self) -> dict:
        return json.loads(self.ok("run", "--repo", str(self.repo), "--target", self.target))

    def judged(self) -> None:
        self.record("standards", [])
        self.record("legal", [])
        self.record("autonomy", [])

    def verdict(self):
        return self.call("verdict", "--repo", str(self.repo), "--target", self.target)

    def excluded(self) -> dict[str, list[str]]:
        jobs = json.loads(self.ok("run", "--repo", str(self.repo), "--target", self.target, "--dry-run"))["jobs"]
        return {name: sorted(jobs[name][index + 1] for index, item in enumerate(jobs[name]) if item == "--exclude") for name in RANGED}


class TestCatalogUnit(CatalogCase):
    def test_186_catalogs_and_three_code_files_run_as_one_unit_and_are_stamped(self):
        change(self.repo, {**catalogs(186), "src/three.py": "THREE = 3\n"}, "catalogs")
        plan = self.plan()
        self.assertEqual(plan["files"], 189)
        self.assertEqual(script("review_scope").counted([f"f{index}" for index in range(3)] + list(catalogs(186))), 4)
        standards = next(item for item in plan["lenses"] if item["lens"] == "standards")
        self.assertFalse([path for path in standards["missing"] if path.endswith(".po")])
        report = self.run_report()
        self.assertEqual((report["catalogs"]["status"], report["catalogs"]["findings"]), ("ran", 0))
        principles = [argv for name, _, argv in starts(self.root) if name == "principles"][-1]
        self.assertFalse([item for item in principles if item.endswith(".po")])
        self.judged()
        done = self.verdict()
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("catalogs ran", done.stdout)
        self.assertIn("stamped clean", self.ok("stamp", "--repo", str(self.repo), "--target", self.target))
        tree = git(self.repo, "rev-parse", "HEAD^{tree}").strip()
        store = store_module()
        with store.opened(self.root / STORE) as connection:
            entry = store.fetched(connection, "stamps", [tree])[tree]["value"]
        self.assertIn("catalogs", entry["lenses"])

    def scans(self) -> int:
        self.run_report()
        return sum(name == "security" for name, _, _ in starts(self.root))

    def test_186_catalogs_leave_the_security_scan_in_one_part(self):
        change(self.repo, catalogs(186), "catalogs")
        self.assertEqual(self.scans(), 1)

    def test_negative_control_186_other_files_are_scanned_in_parts(self):
        change(self.repo, {f"notes/l{index:03d}/security.txt": f"{index}\n" for index in range(186)}, "notes")
        self.assertGreater(self.scans(), 1)


class TestCatalogsStayInTheirLens(CatalogCase):
    def setUp(self):
        super().setUp()
        self.found = catalogs(40, l007=f"{WAIVED}\n{catalog('l007')}")
        change(self.repo, {**self.found, "src/three.py": "THREE = 3\n"}, "catalogs")

    def test_only_the_catalogs_lens_lists_the_catalogs(self):
        missing = {item["lens"]: item["missing"] for item in self.plan()["lenses"]}
        self.assertEqual(missing.pop("catalogs"), sorted(self.found))
        self.assertEqual({lens: [path for path in paths if path in self.found] for lens, paths in missing.items()}, {lens: [] for lens in missing})
        self.assertIn("src/three.py", missing["security"])

    def test_the_range_lenses_exclude_every_catalog_and_never_read_one(self):
        self.assertEqual(self.excluded(), {name: sorted(self.found) for name in RANGED})
        self.assertEqual(self.run_report()["waivers"]["findings"], 0)


class TestRangeLensesWithoutCatalogs(CatalogCase):
    def test_negative_control_a_change_without_catalogs_excludes_nothing(self):
        self.assertEqual(self.excluded(), {name: [] for name in RANGED})


class TestCatalogFindings(CatalogCase):
    def assert_not_clean(self, text: str) -> None:
        report = self.run_report()
        self.assertEqual(report["catalogs"]["status"], "ran")
        self.assertGreater(report["catalogs"]["findings"], 0)
        self.judged()
        done = self.verdict()
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("verdict: pending", done.stdout)
        self.assertIn(text, done.stdout)
        refused = self.call("stamp", "--repo", str(self.repo), "--target", self.target)
        self.assertEqual(refused.returncode, 2, refused.stdout)

    def test_a_broken_format_string_makes_the_verdict_not_clean(self):
        change(self.repo, catalogs(3, l001=catalog("l001", placeholder="anzahl")), "catalogs")
        self.assert_not_clean("anzahl")

    def test_a_catalog_that_adds_a_msgid_makes_the_verdict_not_clean(self):
        change(self.repo, catalogs(3, l002=catalog("l002", (*IDS, "Extra"))), "catalogs")
        self.assert_not_clean("1 added, 0 dropped")

    def test_a_catalog_that_drops_a_msgid_makes_the_verdict_not_clean(self):
        change(self.repo, catalogs(3, l000=catalog("l000", IDS[:1])), "catalogs")
        self.assert_not_clean("0 added, 1 dropped")

    def test_negative_control_generated_catalogs_give_a_clean_verdict(self):
        change(self.repo, catalogs(3), "catalogs")
        self.assertEqual(self.run_report()["catalogs"]["findings"], 0)
        self.judged()
        done = self.verdict()
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("verdict: clean", done.stdout)


class TestCatalogsWithoutMsgfmt(CatalogCase):
    def setUp(self):
        super().setUp()
        tools = self.root / "tools"
        tools.mkdir()
        for name in ("git", "timeout"):
            (tools / name).symlink_to(f"/usr/bin/{name}")
        self.env["PATH"] = f"{self.root / 'bin'}:{tools}"
        change(self.repo, catalogs(3), "catalogs")

    def test_without_msgfmt_the_catalogs_stay_unreviewed_and_the_verdict_pending(self):
        report = self.run_report()
        self.assertEqual(report["catalogs"]["status"], "skipped")
        self.assertIn("msgfmt is not installed", report["catalogs"]["reason"])
        self.judged()
        done = self.verdict()
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("unreviewed: catalogs", done.stdout)
        self.assertIn("verdict: pending", done.stdout)
        self.assertEqual(self.call("stamp", "--repo", str(self.repo), "--target", self.target).returncode, 2)


if __name__ == "__main__":
    unittest.main()
