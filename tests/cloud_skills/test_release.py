from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from cloud_skills import realset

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
    *((f"{word} left to do", "blog/en.md", f"Restores.\n{word}\n", f"blog/en.md:2: placeholder {word}") for word in ("TODO", "XXX", "FIXME", "TBD")),
    ("a number that looks like a list", "blog/en.md", "Now it runs for\n75. That is a lot.\n", "blog/en.md:2: 75 is not in brief.yml"),
    ("a language without its draft", "listen.yml", LISTEN.replace("[en]", "[en, fr]"), "listen.yml: asks for mastodon/fr, no draft is named for it"),
    ("a key that names nothing", "listen.yml", LISTEN.replace("[en]", "[]"), "listen.yml: languages names nothing as [a, b] or as one - a a line"),
    ("a list over two lines", "listen.yml", LISTEN.replace("blog, ", "blog,\n  "), "listen.yml: channels names nothing as [a, b] or as one - a a line"),
    ("a channel without its draft", "listen.yml", LISTEN.replace("[changelog, blog, mastodon]", "\n  - changelog\n  - blog\n  - mastodon\n  - whatsapp"), "listen.yml: asks for whatsapp/en, no draft is named for it"),
    ("a channel the task leaves out", "listen.yml", LISTEN.replace("mastodon]", "whatsapp]"), "mastodon/en.txt: listen.yml asks for no mastodon/en"),
    ("too few words", "blog/en.md", "Restores are fast.\n", "blog/en.md: 3w, allowed 5-20w"),
    ("too many characters for the channel", "mastodon/en.txt", f"{'so ' * 160}https://example.org/releases/14\n", "mastodon/en.txt: 503c23, allowed 1-500c23"),
    ("a full stop behind the link of a full post", "mastodon/en.txt", f"{'so ' * 159}https://example.org/releases/14.\n", "mastodon/en.txt: 501c23, allowed 1-500c23"),
    ("a smaller number written alike", "blog/en.md", "Restores take only 0.040 s now.\n", "blog/en.md:1: 0.040 is not in brief.yml"),
    ("a day at the start of a line", "blog/en.md", "The price holds until\n7. April 2026 and not longer.\n", "blog/en.md:2: 7 is not in brief.yml"),
    ("a link without its scheme", "blog/en.md", "Read more at www.example.net/other today.\n", "blog/en.md:1: www.example.net/other is not in brief.yml"),
    ("a link in capitals", "blog/en.md", "Read HTTPS://example.net/other\n", "blog/en.md:1: HTTPS://example.net/other is not in brief.yml"),
    ("another page behind the same path", "blog/en.md", "Read https://example.org/releases/14?page=2\n", "blog/en.md:1: https://example.org/releases/14?page=2 is not in brief.yml"),
    ("a draft nobody named", "blog/fr.md", "Text\n", "blog/fr.md: not named, so nothing checks it"),
    ("a number without a place", "brief.yml", BRIEF.replace("  # CHANGELOG.md:7\n", "\n"), "brief.yml:5: 40 has no place beside it"),
    ("a place without the number", "brief.yml", BRIEF.replace("CHANGELOG.md:7\n", "CHANGELOG.md:8\n"), "brief.yml:5: 40 does not stand at the place beside it"),
    ("a line past the end", "brief.yml", BRIEF.replace("CHANGELOG.md:7\n", "CHANGELOG.md:70\n"), "brief.yml:5: nothing stands at CHANGELOG.md:70 in HEAD"),
    ("a file nobody committed", "brief.yml", BRIEF.replace("CHANGELOG.md:7\n", "notes.md:1\n"), "brief.yml:5: nothing stands at notes.md:1 in HEAD"),
    ("a version that is not the tag", "brief.yml", BRIEF.replace("1.4.0", "2.0.0"), "brief.yml:1: 2.0.0 has no place beside it"),
    ("a link without a place", "brief.yml", BRIEF.replace("  # CHANGELOG.md:10", ""), "brief.yml:9: https://example.org/releases/14 has no place beside it"),
    ("a link to a neighbour of the proven one", "brief.yml", BRIEF.replace("example.org/", "example.org.test/"), "brief.yml:9: https://example.org.test/releases/14 does not stand at the place beside it"),
    ("a folder as a place", "brief.yml", BRIEF.replace("CHANGELOG.md:7\n", "docs:1\n"), "brief.yml:5: nothing stands at docs:1 in HEAD"),
    ("a branch as a place", "brief.yml", BRIEF.replace("CHANGELOG.md:7\n", "main\n"), "brief.yml:5: nothing stands at main in HEAD"),
    ("a commit nobody merged", "brief.yml", BRIEF.replace("CHANGELOG.md:7\n", "v9.0.0\n"), "brief.yml:5: nothing stands at v9.0.0 in HEAD"),
    *((f"no word on {key}", "listen.yml", LISTEN.replace(f"\n{key}:", "\nnotes:").replace("tag:", "notes:" if key == "tag" else "tag:"), f"listen.yml: no {key}")
      for key in ("tag", "languages", "audience", "highlights", "leave_out", "channels", "assumptions", "open")),
)


class CloudCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.skills = realset.install(Path(tmp.name))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home, self.repo, self.drafts = (self.base / name for name in ("home", "repo", "drafts"))
        for folder in (self.home, self.repo, self.drafts):
            folder.mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "CLAUDE_CODE_REMOTE": "true"}
        self.trunk = "origin/main"

    def git(self, *words: str) -> str:
        who = {f"GIT_{role}_{part}": value for role in ("AUTHOR", "COMMITTER") for part, value in (("NAME", "A"), ("EMAIL", "a@example.org"), ("DATE", "2026-03-09T12:00:00Z"))}
        return subprocess.run(["git", "-C", str(self.repo), *words], env={**self.env, **who}, capture_output=True, text=True, check=True, timeout=60).stdout.strip()

    def released(self) -> None:
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("commit", "--quiet", "--allow-empty", "--message", "feat: first")
        self.git("tag", "v1.3.0")
        self.git("switch", "--quiet", "--create", "other")
        self.git("commit", "--quiet", "--allow-empty", "--message", "perf: 40 s instead of 90 s")
        self.git("tag", "v9.0.0")
        self.git("switch", "--quiet", "main")
        self.commit({"CHANGELOG.md": CHANGELOG, "docs/40-90.md": "Speed\n"}, "docs(changelog): entry for v1.4.0")
        self.git("switch", "--quiet", "--create", "cloud/release")
        self.push()
        (self.repo / "notes.md").write_text("40 s instead of 90 s\n", encoding="utf-8")

    def commit(self, files: dict[str, str], message: str) -> None:
        for name, text in files.items():
            (self.repo / name).parent.mkdir(exist_ok=True)
            (self.repo / name).write_text(text, encoding="utf-8")
            self.git("add", name)
        self.git("commit", "--quiet", "--allow-empty", "--message", message)

    def push(self) -> None:
        """The base takes in all there is, and the lane starts anew with the empty commit cloud-agent makes."""
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.commit({}, "chore: open release")

    def push_own(self) -> None:
        self.git("update-ref", "refs/remotes/origin/cloud/release", "HEAD")

    def write(self, files: dict[str, str]) -> None:
        shutil.rmtree(self.drafts)
        for name, text in files.items():
            (self.drafts / name).parent.mkdir(parents=True, exist_ok=True)
            (self.drafts / name).write_text(text, encoding="utf-8")

    def check(self, *named: str, drafts: Path | None = None) -> subprocess.CompletedProcess:
        script = self.skills / "kvb-release" / "scripts" / "drafts.py"
        argv = [str(script), "--repo", str(self.repo), "--base", self.trunk, "--drafts", str(drafts or self.drafts), *named]
        return subprocess.run(argv, env=self.env, cwd=self.home, capture_output=True, text=True, check=False, timeout=60)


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

    def test_the_entry_holds_no_open_fact_whatever_the_channels(self):
        self.commit({"CHANGELOG.md": CHANGELOG.replace("full backup", f"full backup of {CUSTOMER} for 49 EUR")}, "docs(changelog): entry for v1.4.0")
        self.push()
        (self.repo / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
        for channels in ("[changelog, blog, mastodon]", "[blog, mastodon]"):
            with self.subTest(channels=channels):
                self.write({**GOOD, "listen.yml": LISTEN.replace("[changelog, blog, mastodon]", channels)})
                done = self.check(*NAMED)
                self.assertEqual((done.returncode, done.stdout), (1, "".join(f"CHANGELOG.md:7: holds the open fact of listen.yml:{row}\n" for row in (10, 12))))

    def test_a_release_of_the_entry_alone_needs_no_draft_but_the_entry(self):
        self.write({"brief.yml": BRIEF, "listen.yml": LISTEN.replace("[changelog, blog, mastodon]", "[changelog]")})
        self.assertEqual(self.check().returncode, 0)
        self.write({"brief.yml": BRIEF, "listen.yml": LISTEN.replace("[changelog, blog, mastodon]", "[changelog/en]")})
        self.assertEqual(self.check().returncode, 0)
        self.git("rm", "--quiet", "CHANGELOG.md")
        self.commit({}, "docs: no changelog")
        self.assertIn("listen.yml: asks for the changelog, HEAD holds no CHANGELOG.md\n", self.check().stdout)

    def test_a_fact_in_a_commit_the_base_lacks_is_found_although_a_later_one_removes_it(self):
        self.write({**GOOD, "listen.yml": LISTEN.replace("open:\n", 'open:\n  - fact: "M\u00fcller"\n  - fact: "12"\n')})
        for case, files, message in (("in its message", {}, f"docs: offer\n\n- for {CUSTOMER}"), ("in a file", {"offer.md": f"For\n{CUSTOMER}\n" + "more\n" * 10}, "docs: offer"), ("in a path", {"docs/M\u00fcller.md": ""}, "docs: offer")):
            with self.subTest(case=case):
                self.commit(files, message)
                name = self.git("rev-parse", "--short", "HEAD")
                self.commit(dict.fromkeys(files if case == "in a file" else (), "For all\n"), "docs: without the name")
                for push in (self.push_own, self.push):
                    done = self.check(*NAMED)
                    self.assertEqual((done.returncode, done.stdout), (1, f"{name}: a push would publish the open fact of listen.yml:{10 if case == 'in a path' else 12}\n"))
                    push()
                self.assertEqual(self.check(*NAMED).returncode, 0)

    def test_a_fact_only_a_merge_brings_is_found_whatever_the_colours(self):
        self.write(GOOD)
        self.git("config", "color.ui", "always")
        self.git("switch", "--quiet", "--create", "side")
        self.commit({"offer.md": "For all\n"}, "docs: offer")
        self.git("switch", "--quiet", "cloud/release")
        self.commit({}, "docs: more")
        self.git("merge", "--quiet", "--no-commit", "--no-ff", "side")
        self.commit({"offer.md": f"For {CUSTOMER}\n"}, "docs: both")
        done = self.check(*NAMED)
        self.assertEqual((done.returncode, done.stdout), (1, f"{self.git('rev-parse', '--short', 'HEAD')}: a push would publish the open fact of listen.yml:10\n"))

    def test_a_fact_that_starts_with_a_plus_is_found_in_a_commit_and_in_a_merge(self):
        self.write({**GOOD, "listen.yml": LISTEN.replace(CUSTOMER, "+49 30 23125123")})
        self.git("branch", "side")
        self.commit({"offer.md": "+49 30 23125123\n"}, "docs: offer")
        first = self.git("rev-parse", "--short", "HEAD")
        self.assertIn(f"{first}: a push would publish the open fact of listen.yml:10\n", self.check(*NAMED).stdout)
        self.git("switch", "--quiet", "side")
        self.commit({"more.md": "For all\n"}, "docs: more")
        self.git("merge", "--quiet", "--no-commit", "--no-ff", "cloud/release")
        self.commit({"more.md": "+49 30 23125123\n"}, "docs: both")
        self.assertIn(f"{self.git('rev-parse', '--short', 'HEAD')}: a push would publish the open fact of listen.yml:10\n", self.check(*NAMED).stdout)

    def test_a_base_on_which_the_agent_proves_itself_is_refused(self):
        self.commit({"docs/offices.md": "In use in 3,000 offices\n"}, "docs: 3,000 offices")
        self.push_own()
        for name in ("cloud/other", "feature/other", "line"):
            self.git("update-ref", f"refs/remotes/origin/{name}", "HEAD")
        self.write({**GOOD, "brief.yml": f"{BRIEF}reach: 3,000 offices  # docs/offices.md:1\n"})
        for base in ("origin/cloud/release", "origin/cloud/other", "origin/feature/other", "origin/line", "cloud/release", "HEAD", "origin/line~0", "origin/gone"):
            with self.subTest(base=base):
                self.trunk = base
                done = self.check(*NAMED)
                self.assertEqual((done.returncode, done.stdout, "--base" in done.stderr), (2, "", True))

    def test_no_finding_shows_a_private_address_or_a_login(self):
        login = "https://jo:" + "k7x2q9@files.example.net/a"
        for name, text in (("blog/en.md", f"{BLOG}It runs on 10.0.0.5, see {login} there.\n"), ("brief.yml", f"{BRIEF}host: 10.0.0.5 and {login}  # 10.0.0.5:3\n")):
            with self.subTest(name=name):
                self.write({**GOOD, name: text})
                done = self.check(*NAMED)
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertNotRegex(done.stdout, r"10\.0\.0\.5|k7x2q9")
        self.write({**GOOD, "blog/jo@example.org.md": "Text\n"})
        self.assertEqual(self.check(*NAMED).stdout, "the name of a channel or draft holds a mail address\n")

    def test_personal_data_is_found_in_the_entry_a_commit_and_a_draft_and_never_shown(self):
        self.commit({"CHANGELOG.md": CHANGELOG.replace("full backup", "full backup of jo@example.org")}, "docs(changelog): entry for v1.4.0")
        name = self.git("rev-parse", "--short", "HEAD")
        self.write({**GOOD, "blog/en.md": f"{BLOG}It runs on nas.fritz.box.\n"})
        done = self.check(*NAMED)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertRegex(done.stdout, "CHANGELOG.md: line 7, .*: a mail address\n")
        self.assertRegex(done.stdout, "blog/en.md: line 5, .*: a name of the home network\n")
        self.assertNotRegex(done.stdout, "jo@|fritz")
        self.write(GOOD)
        self.commit({"CHANGELOG.md": CHANGELOG}, "docs(changelog): without the address")
        self.assertIn(f"{name}: a push would publish a mail address\n", (again := self.check(*NAMED)).stdout)
        self.assertNotIn("jo@", again.stdout)

    def test_without_the_check_for_personal_data_or_the_base_nothing_passes(self):
        self.write(GOOD)
        shutil.copytree(self.skills / "kvb-release", self.base / "alone" / "kvb-release")
        there, self.skills = self.skills, self.base / "alone"
        for case in ("kvb-check-leaks", "origin/main"):
            with self.subTest(case=case):
                done = self.check(*NAMED)
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertTrue(done.stderr)
                self.skills = there
                self.git("update-ref", "-d", "refs/remotes/origin/main")

    def test_what_the_agent_wrote_itself_proves_nothing_until_it_names_the_source(self):
        self.commit({"docs/offices.md": "In use in 3,000 offices\n"}, "docs: 3,000 offices")
        own = self.git("rev-parse", "--short", "HEAD")
        for place in ("docs/offices.md:1", own, "docs/offices.md:1", own):
            with self.subTest(place=place):
                self.write({**GOOD, "brief.yml": f"{BRIEF}reach: 3,000 offices  # {place}\n"})
                self.assertIn(f"brief.yml:10: {place} is a line you wrote, name the file or commit you took it from\n", self.check(*NAMED).stdout)
            if place == own:
                self.push_own()
        self.push()
        self.assertEqual(self.check(*NAMED).returncode, 0)

    def test_a_channel_or_file_named_after_an_open_fact_is_refused_without_the_name(self):
        channel = {"listen.yml": LISTEN.replace("mastodon]", "newsletter-example-works]"), "newsletter-example-works/en.txt": POST}
        for case, files, named in (("channel", channel, "newsletter-example-works/en.txt=1-500c"), ("file", {"mastodon/example_works.txt": POST}, NAMED[1])):
            with self.subTest(case=case):
                self.write({**GOOD, **files})
                done = self.check(NAMED[0], named)
                self.assertEqual((done.returncode, done.stdout), (1, "a channel or draft is named after the open fact of listen.yml:10\n"))

    def test_an_open_fact_is_found_however_the_draft_writes_it(self):
        for fact, name, line in (*(("3,000", "blog/en.md", f"In {number} offices") for number in ("3000", "3.000", "3 000", "3\u202f000")), *(("0800 123 456", "blog/en.md", f"Call {number}") for number in ("0800-123-456", "**0800** 123 456", "0800 123\n  456")), ("3 000", "blog/en.md", "In 3,000 offices"), (CUSTOMER, "blog/en.md", "**Example** _Works_ uses it."), *((CUSTOMER, "blog/en.md", f"At {name}") for name in ("Example&nbsp;Works", "`Example` Works", "~~Example~~ Works", "Exam\u00adple Works", "Example\u2011Works", "#ExampleWorks", "Example Workss")),
                                 ("M\u00fcller", "blog/en.md", "At Mu\u0308llers"), (CUSTOMER, "blog/en.md", "> all of Example\n> Works use it"),
                                 ("L'Atelier", "blog/en.md", "Chez L\u2019Atelier"), *((CUSTOMER, "blog/en.md", f"At {name} now") for name in ("Example [Works](https://example.org/releases/14)", "[Example](https://example.org/releases/14) Works", "[Example][1] Works", "Example <b>Works</b>", "Example<br>Works")), ("Acme_Works", "blog/en.md", "At Acme\\_Works"), *(("Meyer-Works", "blog/en.md", f"At {name}") for name in ("Meyer Works", "Meyer-\n  Works", "Meyer\u2011Works")), ("M\u00fcller & Co", "newsletter/en.html", "<p>M&uuml;ller &amp;&nbsp;Co</p>"), *((CUSTOMER, "newsletter/en.html", f"<p>Fast{tail}") for tail in (" at Exam<b>ple</b> Wor<!-- x -->ks</p>", "</p><!-- Example Works -->", " at <b>Example</b> Works</p>", '</p><a href="https://example.net/example-works">More</a>'))):
            with self.subTest(line=line):
                listen = MAILED if name.endswith("html") else LISTEN
                self.write({**GOOD, "newsletter/en.html": "<p>Fast</p>\n", name: f"{line}\n", "listen.yml": listen.replace(CUSTOMER, fact)})
                done = self.check(*NAMED, *(["newsletter/en.html=1-20w"] if listen == MAILED else []))
                self.assertIn(f"{name}:1: holds the open fact of listen.yml:10\n", done.stdout)
                self.assertNotRegex(done.stdout, "(?i)works|atelier|m.*ller|456")

    def test_a_fact_the_check_cannot_read_is_refused(self):
        for case, lines, row in (("a comment behind it", f'- fact: "{CUSTOMER}"  # the name', None), ("a block", f"- fact: >-\n      {CUSTOMER}", 10), ("a flow", f'- {{fact: "{CUSTOMER}", about: x}}', 10),
                                 ("a quoted key", f'- "fact": "{CUSTOMER}"', 10), ("two lines", "- fact: Example\n      Works", 10), ("a doubled quote", "- fact: 'O''Brien'", 10), ("no key", f'- "{CUSTOMER}"', 10), ("another key", f"- name: {CUSTOMER}", 10), ("a mapping", f'customer: "{CUSTOMER}"', 10),
                                 ("a flow below the key", f'["{CUSTOMER}"]', 10), ("a dash alone", f"-\n    name: {CUSTOMER}", 10), ("a second one without its key", f'- fact: "x"\n  - "{CUSTOMER}"', 11), ("a second dash alone", f'- fact: "x"\n  -\n    name: {CUSTOMER}', 11), ("behind another key", f'- fact: "x"\nnotes:\n  - {{fact: "{CUSTOMER}"}}', 12)):
            with self.subTest(case=case):
                self.write({**GOOD, "listen.yml": LISTEN.replace(f'- fact: "{CUSTOMER}"', lines), "blog/en.md": f"It helps {CUSTOMER} every day.\n"})
                wanted = f'listen.yml:{row}: an entry of open starts with - fact: "words" on one line\n' if row else "blog/en.md:1: holds the open fact of listen.yml:10\n"
                self.assertIn(wanted, self.check(*NAMED).stdout)

    def test_open_facts_on_the_line_of_their_key_are_refused(self):
        for case, line, code in (("a flow list", f'open: ["{CUSTOMER}"]', 1), ("one word", f"open: {CUSTOMER}", 1), ("nothing open", "open: []  # all proven", 0)):
            with self.subTest(case=case):
                self.write({**GOOD, "listen.yml": f"{LISTEN.partition('open:')[0]}{line}\n"})
                done = self.check(*NAMED)
                self.assertEqual((done.returncode, 'listen.yml:9: open is written as [] or as one - fact: "words" a line' in done.stdout), (code, bool(code)))

    def test_a_channel_in_one_language_needs_no_draft_in_the_others(self):
        listen = LISTEN.replace("[en]", "[en, fr]").replace("mastodon]", "mastodon/en]")
        self.write({**GOOD, "listen.yml": listen, "blog/fr.md": "Restaurer prend 40 s au lieu de 90 s\n"})
        self.assertEqual(self.check(*NAMED, "blog/fr.md=5-20w").returncode, 0)
        self.write({**GOOD, "listen.yml": listen, "blog/fr.md": "Restaurer prend 40 s au lieu de 90 s\n", "mastodon/fr.txt": POST})
        self.assertEqual(self.check(*NAMED, "blog/fr.md=5-20w", "mastodon/fr.txt=1-500c").stdout, "mastodon/fr.txt: listen.yml asks for no mastodon/fr\n")

    def test_a_list_with_comments_and_empty_lines_is_read_to_its_end(self):
        channels = "channels:\n  - changelog  # the entry\n\n  # short\n  - blog\n# public\n  - mastodon\n  - whatsapp"
        self.write({**GOOD, "listen.yml": LISTEN.replace("channels: [changelog, blog, mastodon]", channels)})
        self.assertEqual(self.check(*NAMED).stdout, "listen.yml: asks for whatsapp/en, no draft is named for it\n")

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
        self.commit({}, "perf: down to 1.5 GB for 1,200.50 EUR")
        self.git("tag", "--annotate", "v1.3.1", "--message", "Needs 1.5 GB for 1,200.50 EUR")
        self.push()
        for place in ("v1.3.1", self.git("rev-parse", "--short", "HEAD~1")):
            with self.subTest(place=place):
                blog = "Now 1,5 GB and 1.200 files or 1\u202f200\nfor 1.200,50 EUR on 9 March 2026\nor 09.03.2026\n"
                self.write({**GOOD, "brief.yml": f'{BRIEF}size: "1.5 GB, 1200.50 EUR"  # {place}\n', "blog/en.md": blog})
                done = self.check(*NAMED)
                self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)

    def test_the_signature_of_a_tag_proves_no_number(self):
        signed = "Release\n-----BEGIN PGP SIGNATURE-----\n\niQ 77\n-----END PGP SIGNATURE-----\n"
        tag = self.git("rev-parse", "HEAD~1")
        body = f"object {tag}\ntype commit\ntag v1.3.2\ntagger A <a@example.org> 1773057600 +0000\n\n{signed}"
        made = subprocess.run(["git", "-C", str(self.repo), "hash-object", "-t", "tag", "-w", "--stdin"], env=self.env, input=body, capture_output=True, text=True, check=True, timeout=60).stdout.strip()
        self.git("update-ref", "refs/tags/v1.3.2", made)
        self.write({**GOOD, "brief.yml": f"{BRIEF}speed: 77 % faster  # v1.3.2\n"})
        self.assertEqual(self.check(*NAMED).stdout, "brief.yml:10: 77 does not stand at the place beside it\n")

    def test_a_fact_is_found_in_what_a_commit_adds_whatever_the_file_holds(self):
        self.write({**GOOD, "listen.yml": LISTEN.replace(f'"{CUSTOMER}"', '"12 500 EUR"').replace("49 EUR", CUSTOMER)})
        for case, name, text, row in (("over two lines", "offer.md", "- saves 12\n  500 EUR a year\n", 10), ("an old line end", "list.csv", "name\rExample Works\rmore\r", 12), ("a file with a NUL", "a.dat", "a\0b\nExample Works\n", 12),
                                      ("a file in two bytes a letter", "a.txt", "\0".join("Example Works\n"), 12),
                                      ("a file that looks like a list of commits", "a.log", "x\0abcdef1\nmore\0 Example Works\n", 12), ("a list with a NUL between its entries", "a.lst", "a\0Example Works\0b\n", 12)):
            with self.subTest(case=case):
                self.commit({".gitattributes": "*.dat diff\n", name: text}, "docs: offer")
                found = f"{self.git('rev-parse', '--short', 'HEAD')}: a push would publish the open fact of listen.yml:{row}\n"
                for color in ("never", "always"):
                    self.git("config", "color.ui", color)
                    done = self.check(*NAMED)
                    self.assertEqual((done.returncode, done.stdout), (1, found), done.stderr)
                self.push()

    def test_two_changes_apart_are_no_fact(self):
        self.commit({"theme.txt": "color: red\na\nb\nc\n"}, "docs: theme")
        self.push()
        self.commit({"theme.txt": "color: example\na\nb\nworks: yes\n"}, "docs: theme")
        self.write(GOOD)
        self.assertEqual(self.check(*NAMED).stdout.count("a push would publish"), 0)

    def test_a_place_and_the_brief_may_both_write_a_number_or_link_as_a_page_does(self):
        self.commit({"docs/speed.md": "Reads 1&nbsp;200 files, see https://example.org/a?x=1&lte=5\n"}, "docs: speed")
        self.push()
        for written in ("1&nbsp;200 files", "1,200 files", "https://example.org/a?x=1&lte=5"):
            with self.subTest(written=written):
                self.write({**GOOD, "brief.yml": f'{BRIEF}files: "{written}"  # docs/speed.md:1\n'})
                done = self.check(*NAMED)
                self.assertEqual(done.returncode, 0, done.stdout)

    def test_a_list_keeps_its_numbers(self):
        for case, steps in (("long", "".join(f"{row}. step\n" for row in range(1, 11))), ("nested", "1. Stop it\n   1. the timer\n   2. the service\n   3. the mount\n   4. the share\n   5. the log\n2. Update\n"), ("aligned to the right", "".join(f"{row:2}. step\n" for row in range(1, 12)))):
            with self.subTest(case=case):
                self.write({**GOOD, "blog/en.md": steps})
                self.assertEqual(self.check(*NAMED).stdout.count(" is not in "), 0)

    def test_a_former_value_is_proven_by_the_file_as_it_was(self):
        self.commit({"docs/speed.md": "Backup: 12 s\n"}, "docs: speed")
        self.git("tag", "v1.3.3")
        self.commit({"docs/speed.md": "Backup: 8 s\n"}, "perf(backup): compress less")
        self.push()
        for place, code in (("v1.3.3:docs/speed.md:1", 0), ("v9.0.0:docs/speed.md:1", 1), ("main:docs/speed.md:1", 1)):
            with self.subTest(place=place):
                self.write({**GOOD, "brief.yml": f"{BRIEF}backup: 8 s instead of 12 s  # docs/speed.md:1 {place}\n"})
                self.assertEqual(self.check(*NAMED).returncode, code)

    def test_a_page_counts_what_a_reader_sees_and_the_links_in_its_tags(self):
        page = '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"\n  "http://www.w3.org/TR/xhtml1/DTD/xhtml1.dtd"><html xmlns="http://www.w3.org/1999/xhtml"><style>\np { width: 600px }\n</style>\n<p class="w7">Back in <b>40 s</b><!-- 8 --></p>\n<a href="https://example.org/releases/14">Read</a>\n'
        self.write({**GOOD, "listen.yml": MAILED, "newsletter/en.html": page})
        done = self.check(*NAMED, "newsletter/en.html=5-5w")
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        self.write({**GOOD, "listen.yml": MAILED, "newsletter/en.html": page.replace("40 s", "41 s").replace("releases/14", "other")})
        done = self.check(*NAMED, "newsletter/en.html=5-5w")
        self.assertEqual(done.stdout.splitlines(), ["newsletter/en.html:5: 41 is not in brief.yml", "newsletter/en.html:6: https://example.org/other is not in brief.yml"])
        for name in ("newsletter/en.htm", "newsletter/en.HTML"):
            self.write({**GOOD, "listen.yml": MAILED, name: page})
            self.assertEqual(self.check(*NAMED, f"{name}=5-5w").returncode, 0)
        self.write({**GOOD, "listen.yml": MAILED, "newsletter/en.html": '<p><b>Rest</b>ore: <a href="https://example.org/releases/14">40</a>, not<br>90 s</p><p>at last</p>\n'})
        self.assertEqual(self.check(*NAMED, "newsletter/en.html=7-7w").returncode, 0)
        self.write({**GOOD, "listen.yml": MAILED, "newsletter/en.html": "<p>1. Stop it<br>\n2. Update<br>\n3. Start it</p>\n"})
        self.assertEqual(self.check(*NAMED, "newsletter/en.html=5-9w").returncode, 0)
        self.write({**GOOD, "listen.yml": MAILED, "newsletter/en.html": page.replace("Back in", "Back &mdash;")})
        done = self.check(*NAMED, "newsletter/en.html=5-5w")
        self.assertEqual(done.stdout, "newsletter/en.html:5: em dash\n")
        self.write({**GOOD, "listen.yml": MAILED, "newsletter/en.html": page.replace("Read</a>", '<img src="//example.net/a.png" title="60 %" alt="75 %"></a>')})
        done = self.check(*NAMED, "newsletter/en.html=1-9w")
        self.assertEqual(done.stdout.splitlines(), [f"newsletter/en.html:6: {what} is not in brief.yml" for what in ("60", "75", "//example.net/a.png")])

    def test_a_place_counts_lines_as_an_editor_does(self):
        self.commit({"limits.txt": "a page\fbreak\n75 files\n"}, "docs: limits")
        self.push()
        for line, code in ((2, 0), (3, 1)):
            with self.subTest(line=line):
                self.write({**GOOD, "brief.yml": f"{BRIEF}limit: 75 files  # limits.txt:{line}\n"})
                self.assertEqual(self.check(*NAMED).returncode, code)

    def test_a_link_stays_the_same_with_a_mark_that_touches_it(self):
        for text in ("*{}*", "**{}**", "_{}_.", "~{}~", "|{}|more|"):
            with self.subTest(text=text):
                self.write({**GOOD, "blog/en.md": f"All of it stands here: {text.format('https://example.org/releases/14')}\n"})
                done = self.check(*NAMED)
                self.assertEqual(done.returncode, 0, done.stdout)

    def test_a_link_stays_the_same_with_what_tracks_a_reader(self):
        tracked = " ".join(f"https://example.org/releases/14{end}" for end in ("?utm_source=a&utm_medium=b", "?mtm_campaign=a", "?pk_campaign=a", "?source=a", "?ref=a", "#top"))
        self.write({**GOOD, "blog/en.md": f"{tracked}\n"})
        self.assertEqual(self.check(*NAMED).returncode, 0)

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
