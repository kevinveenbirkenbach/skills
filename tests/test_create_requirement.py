from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from unittest import TestCase, main, mock
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL = REPO_ROOT / "skills" / "kvb-create-requirement"
sys.path.insert(0, str(SKILL / "scripts"))

import next_number

NAME = "me/project"
FOLDER = "docs/requirements"
PAGE = re.compile(r"/pulls\?state=open&per_page=(\d+)&page=(\d+)")
TREE = re.compile(r"/git/trees/([^?/]+)\?recursive=1")
RUN = subprocess.run


def documents(*names: str) -> list[str]:
    return [f"{FOLDER}/{name}" for name in names]


def entry(path: str) -> dict:
    """Args:
        path: with `@WORDS` behind it the file holds these, else what holds()
            writes.
    """
    name, _, words = path.partition("@")
    data = words.encode() if words else b"x\n"
    return {"path": name, "sha": hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()}


def pull(number: int, base: str, *held: str) -> dict:
    """Args:
        base: the branch it goes to.
        held: every path its head commit holds; the base may have moved on.
    """
    return {"number": number, "base": {"ref": base}, "head": {"ref": f"lane-{number}", "sha": f"sha{number}", "repo": {"full_name": NAME}}, "held": list(held)}


def strange(repository: dict | None, opened: dict) -> dict:
    """Args:
        repository: where its head comes from, None once that one is deleted.
        opened: a pull().
    """
    return {**opened, "head": {**opened["head"], "repo": repository}}


@dataclass
class Project:
    """Attributes:
        branches: per branch the paths it holds; main is the default one.
        pulls: the open pull requests, each made by pull() or strange().
    """

    branches: dict[str, list[str]]
    pulls: list[dict]

    def answer(self, path: str) -> int | str:
        if path == "{owner}/{repo}":
            return json.dumps({"full_name": NAME, "default_branch": "main"})
        path = path.removeprefix(NAME)
        if page := PAGE.fullmatch(path):
            size, number = int(page[1]), int(page[2])
            return json.dumps(self.pulls[size * (number - 1): size * number])
        ref, _, folder = unquote(TREE.fullmatch(path)[1]).partition(":")
        held = {**self.branches, **{one["head"]["sha"]: one["held"] for one in self.pulls}}[ref]
        if folder in held:
            return 422
        start = f"{folder}/" if folder else ""
        below = [entry(name.removeprefix(start)) for name in held if name.startswith(start)]
        return json.dumps({"tree": below, "truncated": False}) if below else 404


class Gh:
    """Stands in for `gh`; every other command runs for real.

    Args:
        top: the only folder whose remotes name the project.
        project: what GitHub holds.
        fails: per part of an asked path what happens instead of the answer:
            an exception to raise, an HTTP status or a text to print.
        pace: the seconds each answer takes on the clock of the script.
    """

    def __init__(self, top: Path, project: Project, fails: dict[str, Exception | int | str], pace: int) -> None:
        self.top, self.project, self.fails, self.pace = top, project, fails, pace
        self.now = 0
        self.asked: list[str] = []

    def __call__(self, argv: list[str], **options) -> subprocess.CompletedProcess:
        if argv[0] != "gh":
            return RUN(argv, **options)
        path = argv[2].removeprefix("repos/")
        self.asked.append(path)
        self.now += self.pace
        if options["timeout"] < self.pace:
            raise subprocess.TimeoutExpired(argv, options["timeout"])
        failure = next((failure for part, failure in self.fails.items() if part in path), None)
        answer = failure or (self.project.answer(path) if options["cwd"] == self.top else 404)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, int):
            return subprocess.CompletedProcess(argv, 1, "", f"gh: refused (HTTP {answer})")
        return subprocess.CompletedProcess(argv, 0, answer, "")


class NumberCase(TestCase):
    def setUp(self):
        self.fresh()

    def fresh(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name).resolve()
        RUN(["git", "init", "--quiet", "--initial-branch=lane-3", str(self.top)], check=True)

    def holds(self, *paths: str) -> list[str]:
        for path in paths:
            (self.top / path).parent.mkdir(parents=True, exist_ok=True)
            (self.top / path).write_text("x\n", encoding="utf-8")
        return list(paths)

    def project(self, branches: dict[str, list[str]], *pulls: dict) -> Gh:
        return Gh(self.top, Project(branches, list(pulls)), {}, 0)

    def said(self, gh: Gh, *flags: str) -> tuple[int, dict[str, str], str]:
        """Returns:
            The exit code, stdout as label and value per line, and stderr.
        """
        out, err = io.StringIO(), io.StringIO()
        argv = [*(() if "--repo" in flags else ("--repo", str(self.top))), *flags]
        with (mock.patch.object(next_number.subprocess, "run", gh), mock.patch.object(next_number.time, "monotonic", lambda: gh.now),
              contextlib.redirect_stdout(out), contextlib.redirect_stderr(err)):
            code = next_number.main(argv)
        return code, dict(line.split(": ", 1) for line in out.getvalue().splitlines()), err.getvalue()

    def lines(self, gh: Gh, *flags: str) -> dict[str, str]:
        code, lines, err = self.said(gh, *flags)
        self.assertEqual((code, err), (0, ""))
        return lines


class TestOpenPullRequests(NumberCase):
    def test_two_open_pull_requests_that_both_add_one_leave_the_number_behind_both(self):
        base = self.holds(*documents("README.md", "001-a.md", "002-b.md"))
        gh = self.project({"main": base}, pull(8, "main", *base, *documents("003-c.md")), pull(7, "main", *base, *documents("003-d.md")), pull(6, "main", *base, "README.md"))
        self.assertEqual(self.lines(gh), {
            "number": "004", "repository": NAME, "branches read": "main", "pull requests read": "#8, #7, #6",
            "#8 adds": "003", "#7 adds": "003", "folder": FOLDER,
        })

    def test_every_page_of_the_open_pull_requests_counts(self):
        base = self.holds(*documents("1-a.md"))
        gh = self.project({"main": base}, *(pull(number, "main") for number in range(300, 199, -1)), pull(9, "main", *documents("40-old.md")))
        self.assertEqual(self.lines(gh)["number"], "41")

    def test_a_branch_that_moved_on_and_the_base_of_another_pull_request_count(self):
        base = self.holds(*documents("001-a.md"))
        merged = self.project({"main": [*base, *documents("002-merged.md")]})
        self.assertEqual(self.lines(merged)["number"], "003")
        twin = pull(4, "main", *base)
        twin["head"]["ref"] = "lane-3"
        released = self.project({"main": base, "release/v2": [*base, *documents("006-released.md")]}, pull(3, "release/v2", *base), twin)
        self.assertEqual(self.lines(released)["number"], "007")

    def test_a_pull_request_without_the_folder_adds_nothing(self):
        base = self.holds(*documents("001-a.md"))
        gh = self.project({"main": base, "pages": ["index.html"]}, pull(5, "pages", "style.css"))
        self.assertEqual(self.lines(gh)["number"], "002")

    def test_a_file_in_the_place_of_the_folder_adds_nothing_and_stops_nothing(self):
        base = self.holds(*documents("001-a.md"))
        gh = self.project({"main": base}, pull(9, "main", FOLDER), pull(8, "main", *base, *documents("002-b.md")))
        lines = self.lines(gh)
        self.assertEqual((lines["number"], lines["pull requests read"]), ("003", "#9, #8"))

    def test_a_number_a_stranger_sets_far_beyond_the_project_is_named_and_does_not_count(self):
        base = self.holds(*documents("001-z.md", "417-a.md"))
        gh = self.project(
            {"main": base}, strange({"full_name": "you/fork"}, pull(9, "main", *documents("999999-x.md", "0418-b.md"))),
            strange(None, pull(8, "main", *documents("518-c.md"))), strange({"full_name": "you/fork"}, pull(7, "main", *documents("517-d.md"))),
        )
        lines = self.lines(gh)
        self.assertEqual((lines["number"], lines["#9 adds"], lines["#7 adds"]), ("518", "418", "517"))
        self.assertEqual((lines["#9 left out"], lines["#8 left out"]), ("999999", "518"))

    def test_a_long_series_in_a_pull_request_of_the_project_itself_counts_in_full(self):
        base = self.holds(*documents("159-a.md"))
        self.assertEqual(self.lines(self.project({"main": base}, pull(24, "main", *base, *documents("160-b.md", "338-c.md"))))["number"], "339")


class TestATakenNumber(NumberCase):
    def test_a_new_document_whose_number_another_one_carries_is_named_with_the_place(self):
        base = documents("001-a.md", "003-c.md")
        self.holds(*base, *documents("002-mine.md"))
        gh = self.project({"main": [*base, *documents("002-merged.md")]}, pull(4, "main", *documents("002-other.md", "003-old-name.md")), pull(3, "main", *base, *documents("002-mine.md")))
        lines = self.lines(gh)
        self.assertEqual((lines["taken"], lines["number"]), ("002 by main, #4", "004"))

    def test_the_own_document_in_the_own_pull_request_is_no_clash(self):
        base = documents("001-a.md")
        mine = self.holds(*base, *documents("002-mine.md"))
        self.assertNotIn("taken", self.lines(self.project({"main": base}, pull(3, "main", *mine))))

    def test_the_same_file_name_with_other_content_in_another_pull_request_is_a_clash(self):
        base = documents("001-a.md")
        mine = self.holds(*base, *documents("002-login.md"))
        other = pull(4, "main", *base, *documents("002-login.md@theirs"))
        for case, pulls in (("the own one is open", [pull(3, "main", *base, *documents("002-login.md@before my last change"))]), ("no own one", [])):
            with self.subTest(case=case):
                self.assertEqual(self.lines(self.project({"main": base}, other, *pulls))["taken"], "002 by #4")
                self.assertNotIn("taken", self.lines(self.project({"main": base}, pull(4, "main", *mine), *pulls)))

    def test_what_a_pull_request_only_has_from_its_base_is_no_clash(self):
        base = documents("001-a.md")
        self.holds(*base, *documents("002-login.md"))
        pushed = [*base, *documents("002-login.md@before my last change")]
        gh = self.project({"main": base, "lane-3": pushed}, pull(5, "lane-3", *pushed), pull(3, "main", *pushed))
        self.assertNotIn("taken", self.lines(gh))

    def test_a_document_on_the_checked_out_default_branch_still_sees_what_was_merged_there(self):
        RUN(["git", "switch", "--quiet", "--orphan", "main"], cwd=self.top, check=True)
        base = self.holds(*documents("001-a.md"))
        self.holds(*documents("002-mine.md"))
        self.assertEqual(self.lines(self.project({"main": [*base, *documents("002-merged.md")]}))["taken"], "002 by main")

    def test_the_old_name_of_a_file_that_was_moved_and_not_pushed_is_no_clash(self):
        base = self.holds(*documents("001-a.md", "002-old.md"))
        RUN(["git", "add", "."], cwd=self.top, check=True)
        (self.top / FOLDER / "002-old.md").rename(self.top / FOLDER / "002-new.md")
        self.assertNotIn("taken", self.lines(self.project({"main": documents("001-a.md")}, pull(3, "main", *base))))

    def test_a_clash_stays_named_once_the_other_document_came_in_with_the_base(self):
        merged = self.holds(*documents("001-a.md", "002-merged.md"))
        mine = self.holds(*documents("002-mine.md"))
        gh = self.project({"main": merged}, pull(5, "main", *merged), pull(3, "main", *merged, *mine))
        self.assertEqual(self.lines(gh)["taken"], "002 by main")
        release = self.project({"main": [], "lane-4": merged}, pull(4, "main", *merged), pull(3, "lane-4", *merged, *mine))
        self.assertEqual(self.lines(release)["taken"], "002 by lane-4")

    def test_a_clash_with_a_pull_request_others_build_on_names_that_one_and_not_the_branch(self):
        base = documents("001-a.md")
        other = [*base, *documents("002-other.md")]
        mine = self.holds(*base, *documents("002-mine.md"))
        gh = self.project({"main": base, "lane-8": other}, pull(9, "lane-8", *other), pull(8, "main", *other), pull(3, "main", *mine))
        self.assertEqual(self.lines(gh)["taken"], "002 by #8")
        gh.fails = {"sha9": 503}
        self.assertEqual(self.said(gh)[1]["taken"], "002 by lane-8")

    def test_what_goes_into_my_branch_gives_way_unless_a_stranger_or_nobody_with_a_pull_request_is_involved(self):
        base = documents("001-a.md")
        mine = self.holds(*base, *documents("002-mine.md"))
        under, own = pull(5, "lane-3", *base, *documents("002-other.md")), pull(3, "main", *mine)
        self.assertNotIn("taken", self.lines(self.project({"main": base, "lane-3": mine}, under, own)))
        for pushed, *pulls in ((mine, strange(None, under), own), (base, under)):
            with self.subTest(pulls=len(pulls)):
                self.assertEqual(self.lines(self.project({"main": base, "lane-3": pushed}, *pulls))["taken"], "002 by #5")

    def test_a_clash_stays_named_when_other_branches_hold_the_own_document_too(self):
        base = documents("001-a.md")
        mine = self.holds(*base, *documents("002-mine.md"))
        gh = self.project(
            {"main": base, "lane-3": mine, "lane-5": mine}, pull(6, "lane-5", *mine), pull(5, "lane-3", *mine),
            pull(4, "main", *base, *documents("002-other.md")), pull(3, "main", *mine),
        )
        self.assertEqual(self.lines(gh)["taken"], "002 by #4")

    def test_a_long_series_of_a_stranger_is_passed_with_one_new_number_wherever_it_goes_to(self):
        series = documents(*(f"{number:03d}-x.md" for number in range(1, 400)))
        for base, goal in ((documents("001-a.md"), "main"), (documents("001-a.md"), "lane-3"), ([], "main")):
            with self.subTest(base=base, goal=goal):
                self.fresh()
                self.holds(*base, *documents("002-mine.md"))
                fork = strange({"full_name": "you/fork"}, pull(2, goal, *series))
                clash = self.lines(self.project({"main": base, "lane-3": documents("002-mine.md")}, fork))
                self.assertEqual(clash["taken"], "002 by #2")
                (self.top / FOLDER / "002-mine.md").rename(self.top / FOLDER / f"{clash['number']}-mine.md")
                moved = documents(f"{clash['number']}-mine.md")
                self.assertNotIn("taken", self.lines(self.project({"main": base, "lane-3": moved}, fork)))


class TestTheProjectsNaming(NumberCase):
    def follows(self, *cases: tuple[list[str], str]) -> None:
        for names, expected in cases:
            with self.subTest(names=names):
                self.fresh()
                self.assertEqual(self.lines(self.project({"main": self.holds(*documents(*names))}))["number"], expected)

    def test_a_gap_stays_a_gap_and_ten_is_more_than_nine(self):
        self.follows((["001-a.md", "002-b.md", "005-e.md"], "006"), (["9-a.md", "10-b.md"], "11"))

    def test_prefix_and_width_follow_the_documents(self):
        self.follows(
            (["REQ-0099-a.md"], "REQ-0100"), (["099-a.md"], "100"), (["9-a.md"], "10"), (["req_7.md"], "req_8"), (["areas/ui/012-a.md"], "013"),
            (["REQ-1-a.md", "REQ-2-b.md", "ADR-7-c.md"], "REQ-3"),
            (["README.md", "area/index.md", "1-a.md", "glossary.md"], "2"), (["1-a.md", "002-b.md"], "003"),
        )

    def test_the_name_of_the_folder_may_start_with_a_capital(self):
        self.assertEqual(self.lines(self.project({"main": self.holds("Docs/Requirements/001-a.md")}))["number"], "002")

    def test_a_project_without_numbers_gets_none_and_the_reason_without_a_look_at_github(self):
        for paths, reason in (
            (documents("login.md", "oauth2-login.md"), "0 of 2 documents"),
            (documents("ipv6-only.md", "move-to-python-3.md"), "0 of 2 documents"),
            (documents("2026-12-23-login.md", "2026-12-24-logout.md"), "0 of 2 documents"),
            (documents("login.md", "logout.md", "3-steps.md"), "1 of 3 documents"),
            (["README.md"], "--folder"),
        ):
            with self.subTest(paths=paths):
                self.fresh()
                gh = self.project({"main": self.holds(*paths)})
                lines = self.lines(gh)
                self.assertEqual((lines["number"], gh.asked), ("none", []))
                self.assertIn(reason, lines["reason"])

    def test_a_subfolder_of_the_checkout_and_other_files_beside_the_documents_change_nothing(self):
        base = self.holds(*documents("001-a.md"), "docs/requirements-old/050-z.md", "src/x.py", ".gitignore")
        (self.top / ".gitignore").write_text("090-*.md\n", encoding="utf-8")
        self.holds(*documents("090-ignored.md"))
        self.assertEqual(self.lines(self.project({"main": base}), "--repo", str(self.top / "src"))["number"], "002")

    def test_a_name_that_is_no_utf8_changes_nothing(self):
        base = self.holds(*documents("001-a.md"))
        try:
            Path(os.fsdecode(os.fsencode(self.top) + b"/caf\xe9.png")).touch()
        except OSError as error:
            self.skipTest(f"this file system refuses the name: {error}")
        self.assertEqual(self.lines(self.project({"main": base}))["number"], "002")


class TestRefusals(NumberCase):
    def refused(self, *flags: str) -> str:
        gh = self.project({})
        code, lines, err = self.said(gh, *flags)
        self.assertEqual((code, lines, gh.asked), (2, {}, []))
        return err

    def test_several_folders_are_refused_until_one_is_named(self):
        base = self.holds("app/requirements/3-a.md", "lib/requirements/8-b.md")
        self.assertIn("['app/requirements', 'lib/requirements']", self.refused())
        self.assertEqual(self.lines(self.project({"main": base}), "--folder", "app/requirements/")["number"], "4")

    def test_the_top_of_the_checkout_and_a_hidden_folder_can_be_the_folder(self):
        for given, held in ((".", "3-a.md"), (".github/needs", ".github/needs/3-a.md")):
            with self.subTest(given=given):
                self.fresh()
                gh = self.project({"main": self.holds(held)}, pull(2, "main", held.replace("3-a", "7-b")))
                self.assertEqual(self.lines(gh, "--folder", given)["number"], "8")

    def test_a_folder_without_documents_is_refused_and_not_called_unnumbered(self):
        self.holds(*documents("001-a.md"))
        for given in ("docs/requirement", str(self.top / FOLDER), f"{FOLDER}/001-a.md"):
            with self.subTest(given=given):
                self.assertIn("--folder", self.refused("--folder", given))

    def test_two_equally_common_forms_are_refused(self):
        self.holds(*documents("FR-1.md", "FR-2.md", "NFR-8.md", "NFR-9.md"))
        self.assertIn("['FR-', 'NFR-']", self.refused())

    def test_a_folder_without_a_checkout_is_refused(self):
        with tempfile.TemporaryDirectory() as plain:
            self.assertIn("no git checkout", self.refused("--repo", plain))


class TestSilentGitHub(NumberCase):
    def silent(self, gh: Gh) -> tuple[str, str, str]:
        """Returns:
            The number, the pull requests read and the warning.
        """
        code, lines, err = self.said(gh)
        self.assertEqual((code, err.startswith("warning: ")), (0, True), err)
        return lines["number"], lines["pull requests read"], err

    def test_a_silent_github_gives_the_number_of_the_checkout_plus_one_and_a_warning(self):
        base = self.holds(*documents("001-a.md", "002-b.md"))
        for failure in (FileNotFoundError("gh"), "<html>busy</html>", 404, 502):
            with self.subTest(failure=failure):
                gh = self.project({"main": base}, pull(4, "main", *documents("009-x.md")))
                gh.fails = {"": failure}
                self.assertEqual(self.silent(gh)[:2], ("003", "none"))

    def test_a_folder_github_shows_only_in_part_is_a_warning_unless_a_stranger_made_it_too_long(self):
        base = self.holds(*documents("001-a.md"))
        twin = strange(None, {**pull(5, "main"), "number": 9})
        gh = self.project({"main": base}, pull(5, "main"), pull(4, "main", *documents("007-x.md")), strange(None, pull(6, "main")), twin)
        cut = json.dumps({"tree": [entry("003-y.md")], "truncated": True})
        gh.fails = {"sha6": cut}
        self.assertEqual(self.lines(gh)["number"], "008")
        gh.fails = {"sha5": cut}
        number, read, err = self.silent(gh)
        self.assertEqual((number, read), ("008", "#5, #4, #6, #9"))
        self.assertIn("sha5", err)

    def test_an_answer_in_utf8_is_read_whatever_the_locale_of_the_machine(self):
        self.holds(*documents("001-a.md"))
        lane = {**pull(5, "gr\N{LATIN SMALL LETTER O WITH DIAERESIS}n"), "title": "\N{CROSS MARK} broken"}
        answers = {"{owner}/{repo}": {"full_name": NAME, "default_branch": "main"}, "/pulls?": [lane], "sha5": {"tree": [entry("009-x.md")], "truncated": False}, "/git/trees/": {"tree": [], "truncated": False}}
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "answers.json").write_text(json.dumps(answers), encoding="utf-8")
            gh = Path(folder) / "gh"
            gh.write_text(f"""#!{sys.executable}
import json, pathlib, sys
answers = json.loads(pathlib.Path(__file__).with_name("answers.json").read_text(encoding="utf-8"))
found = next(answer for part, answer in answers.items() if part in sys.argv[2])
sys.stdout.buffer.write(json.dumps(found, ensure_ascii=False).encode())
""", encoding="utf-8")
            gh.chmod(0o755)
            machine = {**os.environ, "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0", "PATH": os.pathsep.join((folder, os.environ["PATH"]))}
            plain, wide = (
                RUN([sys.executable, str(SKILL / "scripts" / "next_number.py"), "--repo", str(self.top)], env={**machine, "LC_ALL": locale}, capture_output=True, encoding="utf-8", check=True, timeout=60)
                for locale in ("C", "C.UTF-8")
            )
        self.assertEqual(plain.stderr, "")
        self.assertEqual(plain.stdout, wide.stdout)

    def test_a_slow_github_is_silent_once_the_time_is_up(self):
        base = self.holds(*documents("001-a.md"))
        gh = self.project({"main": base}, *(pull(number, "main", *documents(f"0{number}-x.md")) for number in range(30, 10, -1)))
        gh.pace = next_number.SECONDS // 5
        number, read, _ = self.silent(gh)
        self.assertEqual((number, read), ("031", "#30, #29"))

    def test_strangers_cannot_use_up_the_time_for_the_pull_requests_of_the_project(self):
        base = self.holds(*documents("001-a.md"))
        others = {f"old-{number}": base for number in range(30, 10, -1)}
        gh = self.project({"main": base, **others}, *(strange(None, pull(number, f"old-{number}")) for number in range(30, 10, -1)), pull(7, "main", *documents("002-b.md")))
        gh.pace = next_number.SECONDS // 5
        self.assertEqual(self.silent(gh)[:2], ("003", "#7, #30"))

    def test_a_folder_github_shows_nowhere_is_a_warning_since_a_token_may_lack_the_right_to_read(self):
        base = self.holds(*documents("001-a.md"))
        gh = self.project({"main": base}, pull(4, "main", *documents("009-x.md")))
        gh.fails = {"/git/trees/": 404}
        number, _, err = self.silent(gh)
        self.assertEqual(number, "002")
        self.assertIn(FOLDER, err)

    def test_what_was_read_before_github_fell_silent_still_counts_and_the_warning_names_the_call(self):
        base = self.holds(*documents("001-a.md"))
        gh = self.project({"main": base}, pull(6, "main", *documents("004-x.md")), pull(5, "main", *documents("009-y.md")))
        gh.fails = {"sha5": 502}
        number, read, err = self.silent(gh)
        self.assertEqual((number, read), ("005", "#6"))
        self.assertIn("sha5", err)


if __name__ == "__main__":
    main()
