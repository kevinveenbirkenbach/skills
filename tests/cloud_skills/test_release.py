from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RELEASE = ("kvb-release", "kvb-release-article", "kvb-release-changelog", "kvb-release-post")
DASH = "\u2014"
CUSTOMER = "Example Works"
CHANGELOG = """# Changelog

## [Unreleased]

Fixed:

- Restore: 40 s instead of 90 s for a full backup
- Backup: reads 1,200 files a minute

More: <https://example.org>.

## [1.3.0] - 2026-03-09

- Restore: works for Example Works, too
"""
LISTEN = f"""tag: v1.4.0
languages: [en]
audience: [customers]
highlights: all
leave_out: []
channels: [changelog, blog, mastodon]
assumptions:
  languages: the task names none, so English
open:
  - fact: "{CUSTOMER}"
    about: the customer the task names
  - fact: 49 EUR
    about: the price the task names
"""
MAILED = LISTEN.replace("mastodon]", "mastodon, newsletter]")
BRIEF = """version: 1.4.0
languages: [en]
headline: Restores finish in half the time
benefits:
  - "Restore: 40 s instead of 90 s"  # CHANGELOG.md:7
  - "Backup: 1,200 files a minute"  # CHANGELOG.md:7-8
since: 1.3.0 of 2026-03-09  # v1.3.0
links:
  - https://example.org/releases/14  # CHANGELOG.md:10
"""
BLOG = "# Restores finish in 40 s\n\n1. Update to 1.4.0\n2. Read https://example.org/releases/14?ref=blog.\n"
POST = "Restore in 40 s, not 90. https://example.org/releases/14\n"
GOOD = {"brief.yml": BRIEF, "listen.yml": LISTEN, "blog/en.md": BLOG, "mastodon/en.txt": POST}
NAMED = ("blog/en.md=5-20w", "mastodon/en.txt=1-500c23")
BROKEN = (
    ("a number the brief lacks", "blog/en.md", "Restores are 75 % faster.\n", "blog/en.md:1: 75 is not in brief.yml"),
    ("a link the brief lacks", "blog/en.md", "Read https://example.net/other\n", "blog/en.md:1: https://example.net/other is not in brief.yml"),
    ("an em dash", "blog/en.md", f"Fast {DASH} at last\n", "blog/en.md:1: em dash"),
    ("a placeholder", "blog/en.md", "Dear <first name>\n", "blog/en.md:1: placeholder <first name>"),
    ("a word left to do", "blog/en.md", "Restores.\nTODO\n", "blog/en.md:2: placeholder TODO"),
    ("a number that looks like a list", "blog/en.md", "Now it runs for\n75. That is a lot.\n", "blog/en.md:2: 75 is not in brief.yml"),
    ("a language without its draft", "listen.yml", LISTEN.replace("[en]", "[en, fr]"), "listen.yml: asks for mastodon/fr, no draft is named for it"),
    ("a key that names nothing", "listen.yml", LISTEN.replace("[en]", "[]"), "listen.yml: languages names nothing"),
    ("a channel without its draft", "listen.yml", LISTEN.replace("[changelog, blog, mastodon]", "\n  - changelog\n  - blog\n  - mastodon\n  - whatsapp"), "listen.yml: asks for whatsapp/en, no draft is named for it"),
    ("a channel the task leaves out", "listen.yml", LISTEN.replace("mastodon]", "whatsapp]"), "mastodon/en.txt: listen.yml asks for no mastodon/en"),
    ("too few words", "blog/en.md", "Restores are fast.\n", "blog/en.md: 3w, allowed 5-20w"),
    ("a draft nobody named", "blog/fr.md", "Text\n", "blog/fr.md: not named, so nothing checks it"),
    ("a number without a place", "brief.yml", BRIEF.replace("  # CHANGELOG.md:7\n", "\n"), "brief.yml:5: 40 has no place beside it"),
    ("a place without the number", "brief.yml", BRIEF.replace("CHANGELOG.md:7\n", "CHANGELOG.md:8\n"), "brief.yml:5: 40 does not stand at the place beside it"),
    ("a line past the end", "brief.yml", BRIEF.replace("CHANGELOG.md:7\n", "CHANGELOG.md:70\n"), "brief.yml:5: nothing stands at CHANGELOG.md:70 in HEAD"),
    ("a file nobody committed", "brief.yml", BRIEF.replace("CHANGELOG.md:7\n", "notes.md:1\n"), "brief.yml:5: nothing stands at notes.md:1 in HEAD"),
    ("a version that is not the tag", "brief.yml", BRIEF.replace("1.4.0", "2.0.0"), "brief.yml:1: 2.0.0 has no place beside it"),
    ("a link without a place", "brief.yml", BRIEF.replace("  # CHANGELOG.md:10", ""), "brief.yml:9: https://example.org/releases/14 has no place beside it"),
    ("a link to a neighbour of the proven one", "brief.yml", BRIEF.replace("example.org/", "example.org.test/"), "brief.yml:9: https://example.org.test/releases/14 does not stand at the place beside it"),
    ("no word on the assumptions", "listen.yml", LISTEN.replace("assumptions:", "notes:"), "listen.yml: no assumptions"),
    ("no word on open facts", "listen.yml", LISTEN.partition("open:")[0], "listen.yml: no open"),
)


def installed(home: Path, base: Path) -> subprocess.CompletedProcess:
    """Args:
        home: the empty home of a cloud session.
        base: a scratch folder for the skills to install from.
    """
    for name in RELEASE:
        shutil.copytree(REPO_ROOT / "skills" / name, base / "skills" / name, ignore=shutil.ignore_patterns("__pycache__"))
    config = base / "cloud.json"
    config.write_text(json.dumps({"third_party": [], "exclude": []}), encoding="utf-8")
    argv = [sys.executable, "-I", str(REPO_ROOT / "cloud" / "install.py"), "--skills", str(base / "skills"), "--third", str(base / "third"),
            "--config", str(config), "--contract", str(REPO_ROOT / "cloud" / "CLAUDE.md"), "--home", str(home)]
    return subprocess.run(argv, capture_output=True, text=True, check=False, timeout=60)


class CloudCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home, self.repo, self.drafts = (self.base / name for name in ("home", "repo", "drafts"))
        for folder in (self.home, self.repo, self.drafts):
            folder.mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "CLAUDE_CODE_REMOTE": "true"}
        self.install = installed(self.home, self.base)

    def git(self, *words: str) -> None:
        who = {f"GIT_{role}_{part}": value for role in ("AUTHOR", "COMMITTER") for part, value in (("NAME", "A"), ("EMAIL", "a@example.org"), ("DATE", "2026-03-09T12:00:00Z"))}
        subprocess.run(["git", "-C", str(self.repo), *words], env={**self.env, **who}, capture_output=True, check=True, timeout=60)

    def released(self) -> None:
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("commit", "--quiet", "--allow-empty", "--message", "feat: first")
        self.git("tag", "v1.3.0")
        (self.repo / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
        self.git("add", "CHANGELOG.md")
        self.git("commit", "--quiet", "--message", "docs(changelog): entry for v1.4.0")
        (self.repo / "notes.md").write_text("40 s instead of 90 s\n", encoding="utf-8")

    def write(self, files: dict[str, str]) -> None:
        shutil.rmtree(self.drafts)
        for name, text in files.items():
            (self.drafts / name).parent.mkdir(parents=True, exist_ok=True)
            (self.drafts / name).write_text(text, encoding="utf-8")

    def check(self, *named: str, drafts: Path | None = None) -> subprocess.CompletedProcess:
        script = self.home / ".claude" / "skills" / "kvb-release" / "scripts" / "drafts.py"
        argv = [str(script), "--repo", str(self.repo), "--drafts", str(drafts or self.drafts), *named]
        return subprocess.run(argv, env=self.env, cwd=self.home, capture_output=True, text=True, check=False, timeout=60)


class TestArrival(CloudCase):
    def test_the_four_skills_arrive_whole_in_the_empty_home_of_a_cloud_session(self):
        self.assertEqual(self.install.returncode, 0, self.install.stderr)
        target = self.home / ".claude" / "skills"
        self.assertEqual(sorted(path.name for path in target.iterdir()), sorted(RELEASE))
        for name in RELEASE:
            with self.subTest(skill=name):
                sent, came = ({path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()} for root in (self.base / "skills" / name, target / name))
                self.assertEqual(came, sent)


class TestDrafts(CloudCase):
    def setUp(self):
        super().setUp()
        self.released()

    def test_proven_drafts_pass_and_come_back_as_a_table_with_their_lengths(self):
        self.write(GOOD)
        done = self.check(*NAMED)
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        self.assertIn("| blog/en.md | 13 | 95 | 5-20w |", done.stdout)
        self.assertIn(f"| mastodon/en.txt | 7 | {len('Restore in 40 s, not 90. ') + 23} | 1-500c23 |", done.stdout)

    def test_each_broken_rule_is_named_with_its_place(self):
        for case, name, text, finding in BROKEN:
            with self.subTest(case=case):
                self.write({**GOOD, name: text})
                done = self.check(*NAMED)
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn(finding, done.stdout.splitlines())

    def test_a_missing_draft_is_named(self):
        self.write(GOOD)
        done = self.check(*NAMED, "blog/en:blog/long.md=5-20w")
        self.assertEqual((done.returncode, done.stdout), (1, "blog/long.md: missing\n"))

    def test_a_file_name_of_the_project_says_its_channel_and_language_in_front(self):
        self.write({name.replace("blog/en", "post-en"): text for name, text in GOOD.items()})
        for name, code in (("blog/en:post-en.md=5-20w", 0), ("post-en.md=5-20w", 1)):
            with self.subTest(name=name):
                done = self.check(name, NAMED[1])
                self.assertEqual(done.returncode, code, done.stdout + done.stderr)

    def commit_entry(self, text: str | None) -> None:
        entry = self.repo / "CHANGELOG.md"
        entry.unlink() if text is None else entry.write_text(text, encoding="utf-8")
        self.git("commit", "--quiet", "--all", "--message", "docs(changelog): entry for v1.4.0")

    def test_the_entry_on_the_branch_holds_no_open_fact_whatever_the_channels(self):
        self.commit_entry(CHANGELOG.replace("full backup", f"full backup of {CUSTOMER}"))
        for channels in ("[changelog, blog, mastodon]", "[blog, mastodon]"):
            with self.subTest(channels=channels):
                self.write({**GOOD, "listen.yml": LISTEN.replace("[changelog, blog, mastodon]", channels)})
                done = self.check(*NAMED)
                self.assertEqual((done.returncode, done.stdout), (1, "CHANGELOG.md:7: holds the open fact of listen.yml:10\n"))

    def test_a_release_of_the_entry_alone_needs_no_draft_but_the_entry(self):
        self.write({"brief.yml": BRIEF, "listen.yml": LISTEN.replace("[changelog, blog, mastodon]", "[changelog]")})
        self.assertEqual(self.check().returncode, 0)
        self.commit_entry(None)
        done = self.check()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("listen.yml: asks for the changelog, HEAD holds no CHANGELOG.md\n", done.stdout)

    def test_an_open_fact_is_found_across_a_line_break_and_never_shown(self):
        for name, text, row in (("blog/en.md", "It costs 49 EUR now, and\nall of example\nworks well with it.\n", 2), ("brief.yml", f"{BRIEF}quote: {CUSTOMER} pays 49 EUR\n", 10)):
            with self.subTest(file=name):
                self.write({**GOOD, name: text})
                done = self.check(*NAMED)
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn(f"{name}:{row}: holds the open fact of listen.yml:10", done.stdout)
                self.assertRegex(done.stdout, rf"{name}:\d+: holds the open fact of listen.yml:12")
                self.assertNotRegex(done.stdout + done.stderr, "(?i)works|49")

    def test_numbers_match_across_the_way_languages_write_them(self):
        brief = f'{BRIEF}size: "1.5 GB"  # v1.3.1\n'
        self.git("commit", "--quiet", "--allow-empty", "--message", "perf: down to 1.5 GB")
        self.git("tag", "--annotate", "v1.3.1", "--message", "Needs 1.5 GB")
        self.write({**GOOD, "brief.yml": brief, "blog/en.md": "Now 1,5 GB and 1.200 files on 9 March 2026\n"})
        done = self.check(*NAMED)
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)

    def test_a_page_counts_what_a_reader_sees_and_the_links_in_its_tags(self):
        page = '<style>\np { width: 600px }\n</style>\n<p class="w7">Back in <b>40 s</b><!-- 8 --></p>\n<a href="https://example.org/releases/14">Read</a>\n'
        self.write({**GOOD, "listen.yml": MAILED, "newsletter/en.html": page})
        done = self.check(*NAMED, "newsletter/en.html=5-5w")
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        self.write({**GOOD, "listen.yml": MAILED, "newsletter/en.html": page.replace("40 s", "41 s").replace("releases/14", "other")})
        done = self.check(*NAMED, "newsletter/en.html=5-5w")
        self.assertEqual(done.stdout.splitlines(), ["newsletter/en.html:4: 41 is not in brief.yml", "newsletter/en.html:5: https://example.org/other is not in brief.yml"])
        self.write({**GOOD, "listen.yml": MAILED, "newsletter/en.html": page.replace("Back in", "Back &mdash;")})
        done = self.check(*NAMED, "newsletter/en.html=5-5w")
        self.assertEqual(done.stdout, "newsletter/en.html:4: em dash\n")

    def test_a_place_counts_lines_as_an_editor_does(self):
        (self.repo / "limits.txt").write_text("a page\fbreak\n75 files\n", encoding="utf-8")
        self.git("add", "limits.txt")
        self.git("commit", "--quiet", "--message", "docs: limits")
        for line, code in ((2, 0), (3, 1)):
            with self.subTest(line=line):
                self.write({**GOOD, "brief.yml": f"{BRIEF}limit: 75 files  # limits.txt:{line}\n"})
                self.assertEqual(self.check(*NAMED).returncode, code)

    def test_drafts_inside_the_repository_are_refused(self):
        self.write(GOOD)
        shutil.copytree(self.drafts, self.repo / "drafts")
        done = self.check(*NAMED, drafts=self.repo / "drafts")
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("lies inside the repository", done.stdout)

    def test_what_cannot_be_read_ends_with_2_and_no_table(self):
        self.write({name: text for name, text in GOOD.items() if name != "listen.yml"})
        for case, named in (("no listen.yml", NAMED), ("no unit", ("blog/en.md=5-20",)), ("bounds upside down", ("blog/en.md=20-5w",))):
            with self.subTest(case=case):
                done = self.check(*named)
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertTrue(done.stderr)


if __name__ == "__main__":
    unittest.main()
