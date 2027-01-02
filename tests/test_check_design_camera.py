"""Requirement 516: which camera takes the pictures, whose work it shows here and what it learns."""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

from _design_support import (
    CAMERA,
    NAMES_CAMERA,
    PAGE,
    STYLE,
    DesignCase,
    answer,
    module,
)
from review_support import change, git

NAVY = "h1 { color: navy; }\n"
NONE = "this repository names no camera"


class TestCamera(DesignCase):
    def test_the_camera_a_repository_names_takes_the_pictures(self):
        self.commit({STYLE: NAVY})
        for state in ("before", "after"):
            self.assertIn("took 4 pictures of 1 pages", self.ok("take", "--state", state))
        report = self.report()
        self.assertIn("need a reader", report["problem"])
        self.assertIsNone(report["skipped"])

    def test_without_a_camera_the_report_says_so_and_take_names_the_next_step(self):
        for named in (None, "x", "[]", '{"fonts": ["a"]}'):
            with self.subTest(named=named):
                git(self.repo, "checkout", "-q", "-B", "work", self.base)
                start, self.base = self.base, self.commit({NAMES_CAMERA: named})
                self.commit({STYLE: NAVY})
                report = self.report()
                self.assertIn(f"not looked at {PAGE}", report["problem"])
                self.assertTrue(report["skipped"].startswith(NONE), report)
                self.stopped("take", "--state", "after", words=("names no camera", NAMES_CAMERA))
                self.base = start

    def test_a_change_that_takes_the_camera_away_is_still_held_to_it(self):
        self.commit({STYLE: NAVY, NAMES_CAMERA: None})
        self.assertIsNone(self.report()["skipped"])

    def test_a_camera_that_is_no_list_of_words_keeps_the_page_unseen(self):
        for text in ('{"camera": []}', '{"camera": "npm test"}', '{"camera": [""]}'):
            with self.subTest(text=text):
                self.commit({NAMES_CAMERA: text, STYLE: NAVY + text})
                report = self.report()
                self.assertIn(f"{NAMES_CAMERA} must name its camera as", report["problem"])
                self.assertIsNone(report["skipped"])

    def lacking(self, path: str) -> dict:
        """Returns:
            The report of a clone that lacks the file as it was at the base.
        """
        blob = git(self.repo, "rev-parse", f"{self.base}:{path}").strip()
        (self.repo / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
        return self.report()

    def test_a_clone_that_lacks_a_file_stops_only_a_repository_with_a_camera(self):
        self.commit({STYLE: NAVY})
        report = self.lacking("site/about.html")
        self.assertIn("lacks 1 page files, such as site/about.html: look at the change in a clone made without --filter", report["problem"])
        self.assertIsNone(report["skipped"])

    def test_without_a_camera_a_clone_that_lacks_a_file_says_so_and_goes_on(self):
        self.base = self.commit({NAMES_CAMERA: None})
        self.commit({STYLE: NAVY})
        report = self.lacking("site/about.html")
        self.assertIn("such as site/about.html", report["skipped"])
        self.assertIn(NONE, report["skipped"])

    def test_a_camera_learns_only_what_it_needs(self):
        self.commit({STYLE: NAVY})
        self.env |= {"LANG": "C.UTF-8", "TMPDIR": str(self.root), "A_TOKEN": "x"}
        done = self.call("take", "--state", "after", "--", "env")
        self.assertEqual({line.split("=")[0] for line in done.stdout.splitlines()}, {"PATH", "HOME", "LANG", "TMPDIR", "DESIGN_OUT", "DESIGN_PAGES"})


class TestStateBefore(DesignCase):
    OLD = Path("build/design/before") / PAGE / "wide-light.png"

    def shows_the_base(self) -> None:
        """Checks that the picture holds the page and its styles as they were at the base."""
        styles = sorted(name for name in git(self.repo, "ls-tree", "--name-only", self.base, f"{Path(PAGE).parent}/").split() if name.endswith(".css"))
        seen = "".join(git(self.repo, "show", f"{self.base}:{name}") for name in (PAGE, *styles))
        self.assertEqual((self.repo / self.OLD).read_bytes(), b"\x89PNG\r\n\x1a\nwide-light" + seen.encode())

    def test_the_state_before_needs_no_worktree(self):
        self.commit({STYLE: NAVY})
        (self.repo / ".git" / "worktrees").write_text("", encoding="utf-8")
        self.take("before")
        self.shows_the_base()

    def test_a_camera_the_change_brings_runs_before_it_with_the_installed_packages(self):
        self.base = self.commit({NAMES_CAMERA: None, ".gitignore": "node_modules\n", "package.json": "{}\n"})
        (self.repo / "node_modules" / "lens").mkdir(parents=True)
        needs = "test -d node_modules/lens && grep -q pictures package.json && exec python3 tests/camera.py\n"
        self.commit({NAMES_CAMERA: json.dumps({"camera": ["sh", "./tests/take.sh"]}), "tests/take.sh": needs, "tests/camera.py": CAMERA.read_text(encoding="utf-8"), "package.json": '{"scripts": "pictures"}\n', STYLE: NAVY})
        self.assertIn("took 4 pictures", self.ok("take", "--state", "before"))
        self.shows_the_base()
        self.assertTrue((self.repo / "node_modules" / "lens").is_dir())
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

    def test_a_picture_or_a_font_the_change_adds_is_not_there_before_it(self):
        self.base = self.commit({PAGE: '<!doctype html><link rel="stylesheet" href="look.css"><img src="logo.svg"><img src="{{ hero }}">\n'})
        self.commit({"site/logo.svg": "<svg/>\n", "site/hero.png": "x\n", "site/one.woff2": "x\n", "tools/draw.sh": "x\n", STYLE: NAVY})
        looks = "test ! -e site/logo.svg && test ! -e site/hero.png && test ! -e site/one.woff2 && test -e tools/draw.sh"
        self.assertIn("took 4 pictures", self.ok("take", "--state", "before", "--", "sh", "-c", f"{looks} && exec python3 -I {CAMERA}"))
        self.shows_the_base()

    def test_what_a_changed_camera_takes_in_comes_along_and_the_program_of_the_page_does_not(self):
        draws = CAMERA.read_text(encoding="utf-8")
        self.base = self.commit({"tests/camera.py": f"from helper import one\n{draws}", "tests/helper.py": "one = 1\n", "srv/app.py": "old = 1\n"})
        self.commit({"tests/camera.py": f"from helper import two\n{draws}", "tests/helper.py": "two = 2\n", "srv/app.py": "new = 2\n", STYLE: NAVY})
        for command in (("python3", "tests/camera.py"), ("sh", "-c", "grep -q old srv/app.py && exec python3 tests/camera.py")):
            with self.subTest(command=command):
                self.assertIn("took 4 pictures", self.ok("take", "--state", "before", "--", *command))
                self.shows_the_base()

    def test_what_a_reader_sees_stays_as_it_was_also_in_a_folder_of_tests_or_named_by_the_command(self):
        stays = ("docs/spec/chapter.md", "tests/site/hero.png", "tests/site/page.html", "e2e/one.woff2")
        comes = ("tests/shop.json", "e2e/lens.mts", "specs/steps.py", "test/show.php")
        self.base = self.commit(dict.fromkeys((*stays, *comes), "old\n"))
        self.commit({**dict.fromkeys((*stays, *comes), "new\n"), "docs/more.md": "new\n", PAGE: "<!doctype html><h1>New</h1>\n"})
        looks = f"grep -L old {' '.join(stays)} | wc -l | grep -qx 0 && grep -L new {' '.join(comes)} | wc -l | grep -qx 0 && test ! -e docs/more.md"
        self.assertIn("took 4 pictures", self.ok("take", "--state", "before", "--", "sh", "-c", f"{looks} && exec python3 -I {CAMERA}", PAGE))
        self.shows_the_base()

    def test_a_page_the_camera_cannot_show_any_more_counts_as_new(self):
        self.commit({STYLE: NAVY})
        for camera in ("false", "no-such-camera"):
            with self.subTest(camera=camera):
                self.assertIn(f"new, no picture before: {camera} ended with", self.ok("take", "--state", "before", "--", camera))
        self.take("after")
        (digest,) = self.sets()
        self.record({digest: answer(80)})
        report = self.report()
        self.assertIsNone(report["problem"])
        self.assertEqual([(one["severity"], one["rule"]) for one in report["findings"]], [("low", f"design.before@{PAGE}")])


class TestWhoseWork(DesignCase):
    def setUp(self):
        super().setUp()
        self.origin, self.fork = self.root / "origin.git", self.root / "fork"
        git(self.root, "clone", "-q", "--bare", str(self.repo), str(self.origin))
        git(self.repo, "remote", "add", "origin", str(self.origin))
        git(self.repo, "fetch", "-q", "origin")
        git(self.root, "clone", "-q", str(self.origin), str(self.fork))

    def fetched(self, *author: str) -> str:
        """Args:
            author: options of the commit the other clone makes.

        Returns:
            That commit, which the repository has fetched by hand.
        """
        (self.fork / STYLE).write_text(NAVY, encoding="utf-8")
        git(self.fork, "commit", "-q", "-a", "-m", "commit: mine", *author)
        git(self.repo, "fetch", "-q", str(self.fork), "main")
        return git(self.repo, "rev-parse", "FETCH_HEAD").strip()

    def after(self) -> subprocess.CompletedProcess:
        return self.call("take", "--state", "after")

    def refused(self) -> None:
        self.stopped("take", "--state", "after", words=("foreign work", "preview on GitHub", "a commit of your own"))
        self.assertFalse((self.repo / "build" / "design" / "after").exists())
        self.assertEqual(self.report()["skipped"], "foreign work, nobody looked")

    def test_take_runs_nothing_until_somebody_says_whose_work_it_is(self):
        self.switch = ()
        for staged in (False, True):
            (self.repo / STYLE).write_text(NAVY + "a { top: 0; }\n" * staged, encoding="utf-8")
            git(self.repo, "add", STYLE)
            ends = ("--base", "HEAD") if staged else ()
            if not staged:
                git(self.repo, "commit", "-q", "-m", "navy")
            with self.subTest(staged=staged):
                self.stopped("take", "--state", "after", *ends, words=("add --own", "you or your agents wrote this change", "read it"))
        self.assertFalse((self.repo / "build").exists())

    def test_only_the_default_branch_of_origin_vouches_for_a_commit(self):
        git(self.repo, "checkout", "-q", "-b", "theirs", self.fetched())
        self.refused()
        git(self.fork, "push", "-q", "origin", "main:fix/theirs")
        git(self.repo, "fetch", "-q", "origin")
        self.refused()
        git(self.fork, "push", "-q", "origin", "main")
        git(self.repo, "fetch", "-q", "origin")
        self.assertEqual(self.after().returncode, 0)

    def test_a_remote_of_another_name_vouches_when_it_is_the_only_one(self):
        git(self.repo, "checkout", "-q", self.fetched())
        git(self.fork, "push", "-q", "origin", "main")
        git(self.repo, "remote", "rename", "origin", "github")
        git(self.repo, "fetch", "-q", "github")
        self.assertEqual(self.after().returncode, 0)

    def test_the_base_is_checked_like_the_head(self):
        self.base = self.fetched()
        self.stopped("take", "--state", "before", words=("foreign work",))

    def test_taking_the_work_of_somebody_else_in_does_not_make_it_local(self):
        stranger = self.fetched("--author", "Stranger <stranger@example.org>")
        for way in (("merge", "-q", "--no-edit", "--no-ff"), ("merge", "-q", "--ff-only"), ("cherry-pick",), ("cherry-pick", "--ff")):
            with self.subTest(way=way):
                git(self.repo, "checkout", "-q", "-B", "work", self.base)
                git(self.repo, *way, stranger)
                self.refused()

    def test_what_somebody_made_in_this_clone_is_looked_at(self):
        for make in (lambda: change(self.repo, {STYLE: NAVY}, "navy"), lambda: git(self.repo, "commit", "-q", "--amend", "-m", "blue"), lambda: self.rebased()):
            make()
            done = self.after()
            self.assertEqual(done.returncode, 0, done.stderr)

    def rebased(self) -> None:
        git(self.repo, "checkout", "-q", "-b", "other", self.base)
        change(self.repo, {"README.md": "# Other\n"}, "other")
        git(self.repo, "rebase", "-q", "other", "main")


class TestMade(unittest.TestCase):
    def test_only_an_entry_that_wrote_a_commit_counts(self):
        made = module("look.camera").MADE
        wrote = ("commit: x", "commit (initial): x", "commit (amend): x", "commit (merge): x", "commit (reviewed): x", "cherry-pick: x", "revert: Revert x", "rebase (pick): x", "rebase -i (squash): x",
                 "pull --rebase origin main (pick): x", "merge work: Merge made by the 'ort' strategy.", "pull: Merge made by the 'ort' strategy.")
        came = ("clone: from https://example.org", "checkout: moving from main to x", "fetch origin: storing head", "pull: Fast-forward", "merge work: Fast-forward", "merge x(pick): Fast-forward", "cherry-pick: fast-forward",
                "rebase (start): checkout main", "rebase (finish): returning to refs/heads/x", "reset: moving to FETCH_HEAD", "branch: Created from x", "")
        self.assertEqual([told for told in (*wrote, *came) if made.fullmatch(told)], list(wrote))


if __name__ == "__main__":
    unittest.main()
