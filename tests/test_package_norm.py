"""A package of a cloud agent is judged by the norm of requirement 464."""

from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest.mock
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "kvb-org-parallel" / "scripts"))

import package_duty
import package_norm

ORDER = {"topic": "own-postgres", "owner": "Skills", "repository": "o/r", "branch": "feature/own-postgres", "base": "b" * 40, "skills": "c" * 40, "number": "f00d"}
DUTY = "Requirement: none, a trial\nStatic: make test\nE2E: make e2e\nMinutes: 20\n"
COMMIT = f"From {'a' * 40} Mon Sep 17 00:00:00 2001\nFrom: A <a@example.org>\nDate: Wed, 23 Dec 2026 10:00:00 +0000\nSubject: [PATCH] x\n"
END = "-- \n2.43.0\n\n"
LYING = "diff --git a/docs/a.md b/docs/a.md\nindex 5626abf..f719efd 100644\n--- {0}\n+++ {1}\n@@ -1 +1 @@\n-one\n+two\n"
FLOWED = "Content-Type: text/plain; charset=UTF-8; format=flowed\n"
RECODED = "is packed or recoded, so what git applies does not stand in it"
BINARY = f"diff --git a/r.sh b/r.sh\nnew file mode 100755\nindex {'0' * 40}..c227083464fb9af8955c90d2924774ee50abb547\nGIT binary patch\nliteral 1\nIcmZPo000310RR91\n\nliteral 0\nHcmV?d00001\n\n"
HUNK = "--- a/lib\n+++ b/lib2\n@@ -1 +1 @@\n-old\n+new\n"
OWN_LINE = "brings a line Package: itself, which only the owning line writes"
NO_OUTPUT = "is no output of git format-patch"
ACTING = [
    *(f"{folder}/x" for folder in (".github", ".gitea", ".forgejo", ".claude", ".agents", ".codex", ".vscode", ".devcontainer", ".githooks", ".husky", ".cursor")),
    *(f"x/{name}" for name in ("AGENTS.md", "CLAUDE.md", "CLAUDE.local.md", "GEMINI.md", "SKILL.md", ".mcp.json", "Makefile", "GNUmakefile", "conftest.py", "build.rs", ".envrc")),
    *(".gitattributes", ".gitmodules", ".gitlab-ci.yml", ".pre-commit-config.yaml", "package.json", "composer.json", "npm-shrinkwrap.json", "package-lock.json", "pyproject.toml"),
    *("setup.py", "setup.cfg", "requirements.txt", "dev-requirements.in", "requirements/base.txt", "Pipfile", "Gemfile", "Cargo.toml", "go.mod", "go.sum", "flake.nix"),
    *("build.gradle", "build.gradle.kts", "pom.xml", "pnpm-lock.yaml", "uv.lock", "bun.lockb", "gradle.lockfile", "makefile"),
    *(".npmrc", ".cursorrules", "tox.ini", "pytest.ini", "noxfile.py", "Justfile", ".justfile", "rules.mk", "action.yml", "x/action.yaml"),
]


def new(path: str, header: str) -> str:
    """Args:
        path: the file the change really creates.
        header: the file its first line names.
    """
    return f"diff --git a/{header} b/{header}\nnew file mode 100644\nindex 0000000..5626abf\n--- /dev/null\n+++ b/{path}\n@@ -0,0 +1 @@\n+one\n"


def mail(change: str, said: str = "", head: str = "") -> str:
    """Args:
        said: more lines of the commit message.
        head: more lines above it.
    """
    return f"{COMMIT}{head}\n{said}---\n\n{change}{END}"


def patch(said: str = "", head: str = "") -> str:
    return mail(new("a.txt", "a.txt"), said, head)


def smuggled() -> dict[str, str]:
    """Returns:
        Patches whose raw text shows git only a.txt while git am brings in
        .github/x too.
    """
    stuffed = "".join(f" {line}\n" for line in new(".github/x", ".github/x").splitlines())
    packed = base64.encodebytes(f"m\n---\n{new('.github/x', '.github/x')}".encode()).decode()
    return {
        "flowed": mail(stuffed + new("a.txt", "a.txt"), "hello\n", FLOWED),
        "folded": f"{patch('first')}{COMMIT}Content-Transfer-Encoding: 8bit\n base64\n\n{packed}\n".replace("first---", "first\n---"),
    }


class PackageNormTest(unittest.TestCase):
    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.folder = Path(held.name) / "package"
        self.folder.mkdir()
        self.order = Path(held.name) / "order.json"
        self.order.write_text(json.dumps(ORDER), encoding="utf-8")
        self.profile = {
            "norm": 2, "topic": "own-postgres", "owner": "Skills", "repository": "o/r", "branch": "feature/own-postgres", "base": "b" * 40, "skills": "c" * 40, "version": 2,
            "state": "ready", "tests": {"passed": 3, "failed": 0, "failed_before": 0, "skipped": 0}, "checks": dict.fromkeys(package_duty.CHECKS, "passed"), "e2e": "passed", "questions": 1, "private": False, "files": {},
        }
        for name in ("HANDOVER.md", "EVIDENCE.md", "PULL_REQUEST.md", "LESSONS.md"):
            self.write(name, "text\n")
        self.write("QUESTIONS.md", "# Questions\n\n## Which port?\n\nI took 5432.\n")
        self.write("commits.patch", patch())

    def write(self, name: str, text: str) -> None:
        path = self.folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def run_word(self, *argv: str) -> tuple[int, str]:
        told = io.StringIO()
        with contextlib.redirect_stdout(told):
            code = package_norm.main([*argv])
        return code, told.getvalue()

    def seal(self) -> tuple[int, str]:
        self.write("package.json", json.dumps(self.profile))
        return self.run_word("seal", str(self.folder), "--order", str(self.order))

    def check(self, after: str) -> tuple[int, str]:
        return self.run_word("check", str(self.folder), "--order", str(self.order), "--after", after)

    def test_a_sealed_package_fits(self) -> None:
        self.assertEqual(self.seal(), (0, "the package fits the norm\n"))
        self.assertEqual(self.check("1"), (0, "the package fits the norm\n"))

    def test_each_wrong_field_is_named(self) -> None:
        wrong = {
            "norm": 1, "topic": "-own", "owner": "", "repository": "r", "branch": "update/x", "base": "abc", "skills": "main", "version": 0, "state": "done",
            "tests": {"passed": 1, "failed": 0, "failed_before": 0}, "checks": {"static": "passed"}, "e2e": "yes", "questions": True, "private": "no",
        }
        for name, value in wrong.items():
            with self.subTest(name=name):
                right, self.profile[name] = self.profile[name], value
                self.assertEqual(self.seal(), (1, f"broken: package.json has no valid {name}\n"))
                del self.profile[name]
                self.assertEqual(self.seal(), (1, f"broken: package.json has no valid {name}\n"))
                self.profile[name] = right
        self.profile["rights"] = "all"
        self.assertEqual(self.seal(), (1, "broken: package.json knows no field 'rights'\n"))

    def test_each_state_names_the_file_it_misses(self) -> None:
        for state, names in package_norm.MUST.items():
            for name in names:
                with self.subTest(state=state, name=name):
                    self.profile["state"] = state
                    text = (self.folder / name).read_text(encoding="utf-8")
                    self.assertEqual(self.seal()[0], 0)
                    (self.folder / name).unlink()
                    self.assertEqual(self.seal(), (1, f"broken: {name} is missing\n"))
                    self.write(name, text)
        self.seal()
        (self.folder / "package.mac").unlink()
        self.assertEqual(self.check("0"), (1, "broken: package.mac is missing\n"))

    def test_the_folder_holds_what_the_profile_names(self) -> None:
        self.seal()
        self.write("HANDOVER.md", "other\n")
        self.assertIn("'HANDOVER.md' has another fingerprint", self.check("0")[1])
        self.write("notes/old.txt", "left over\n")
        self.assertIn("'notes/old.txt' does not stand in files", self.check("0")[1])
        self.assertEqual(self.seal()[0], 0)
        (self.folder / "notes/old.txt").unlink()
        self.assertIn("'notes/old.txt' stands in files but does not lie there", self.check("0")[1])

    def test_a_file_without_a_place_is_refused(self) -> None:
        for name in ("run.sh", "notes/.hidden", "notes/a\nb", "notes/CLAUDE.md", "notes/AGENTS.md", "notes/PRIVATE.md", "notes/private.md"):
            with self.subTest(name=name):
                self.write(name, "x\n")
                self.assertEqual(self.seal(), (1, f"broken: {name!r} has no place in a package\n"))
                (self.folder / name).unlink()
        (self.folder / "notes/link").symlink_to("/etc/hostname")
        self.assertEqual(self.seal(), (1, "broken: 'notes/link' is no plain file\n"))

    def test_a_package_stays_small(self) -> None:
        self.seal()
        there = [path.stat().st_size for path in self.folder.iterdir()]
        for name, most in (("FILES", len(there)), ("BYTES", sum(there))):
            for limit, code in ((most, 0), (most - 1, 1)):
                with self.subTest(name=name, limit=limit), unittest.mock.patch.object(package_norm, name, limit):
                    found, told = self.check("0")
                    self.assertEqual((found, "broken: more than" in told), (code, code == 1))

    def test_the_profile_says_what_the_files_say(self) -> None:
        self.profile["questions"] = 2
        self.assertIn("QUESTIONS.md holds 1 headings of a question, package.json says 2", self.seal()[1])
        self.profile["questions"] = 1
        self.write("QUESTIONS.md", f"## Which port?\n{'a' * package_norm.ASKED_BYTES}\n")
        self.assertIn("QUESTIONS.md holds more than 64 KB, more than the laptop takes", self.seal()[1])
        self.write("QUESTIONS.md", "## Which port?\n\nI took 5432.\n")
        self.write("PRIVATE.md", "finding\n")
        self.assertIn("PRIVATE.md lies there, package.json says there is none", self.seal()[1])
        self.profile["private"] = True
        self.write("PRIVATE.md", "a" * (package_norm.PRIVATE_BYTES + 1))
        self.assertIn("PRIVATE.md holds more than 1024 KB, more than the laptop takes", self.seal()[1])
        self.write("PRIVATE.md", "finding\n")
        self.assertEqual(self.seal()[0], 0)
        (self.folder / "PRIVATE.md").unlink()
        self.assertEqual(self.seal(), (0, "unproven: PRIVATE.md is not here, so nobody looked for the places of its findings in the other files\n"))

    def test_a_ready_package_says_what_it_checked(self) -> None:
        self.profile["checks"]["medusa"] = "not run"
        self.assertEqual(self.seal(), (1, "broken: EVIDENCE.md has no line 'medusa: not run, <why>'\n"))
        self.write("EVIDENCE.md", "medusa: not run, no network\n")
        self.assertEqual(self.seal()[0], 0)
        self.profile["private"] = True
        self.write("PRIVATE.md", "scripts/door.py:41 is open\n")
        self.assertEqual(self.seal()[0], 0)
        self.write("HANDOVER.md", "look at door.py:41\n")
        self.assertEqual(self.seal(), (1, "broken: 'HANDOVER.md' names in line 1 the place of a finding that belongs into PRIVATE.md only\n"))

    def test_only_the_agent_of_the_order_can_seal(self) -> None:
        self.seal()
        self.order.write_text(json.dumps({**ORDER, "number": "beef"}), encoding="utf-8")
        self.assertEqual(self.check("0"), (1, "broken: package.mac does not prove that it comes from the agent of this order\n"))
        for name in package_norm.FROM_ORDER:
            with self.subTest(name=name):
                self.order.write_text(json.dumps({**ORDER, name: "other"}), encoding="utf-8")
                self.assertEqual(self.check("0"), (1, f"broken: {name} is {ORDER[name]!r}, the order says 'other'\n"))
        self.assertEqual(self.run_word("check", str(self.folder), "--after", "0"), (0, "unproven: nobody named the order it answers\n"))

    def test_a_version_goes_up(self) -> None:
        self.seal()
        self.assertEqual(self.check("2"), (1, "broken: version 2 is not above 2\n"))

    def test_a_patch_is_the_plain_output_of_git(self) -> None:
        unnamed = LYING.format("a/docs/a.md", "b/docs/a.md").replace("index 5626abf..f719efd 100644\n", "")
        for text, said in {
            **dict.fromkeys(smuggled().values(), RECODED), patch("Package: own-postgres\n"): OWN_LINE, patch(" Package: own-postgres\n", FLOWED): OWN_LINE,
            patch(head="Content-Transfer-Encoding: base64\n"): NO_OUTPUT, patch().removeprefix("From "): NO_OUTPUT, f"{COMMIT}\nno change\n": NO_OUTPUT,
            mail(unnamed): NO_OUTPUT, mail(new(".github/x", "docs/a.md")): NO_OUTPUT, patch().replace("[PATCH] x", "[PATCH] Package: own-postgres"): OWN_LINE,
            **{mail(new("a.txt", "a.txt").replace("mode 100644", f"mode {mode}")): NO_OUTPUT for mode in ("120777", "120000 ", " 120000", "0120000", "160755")},
            mail(f"diff --git a/lib b/lib2\nrename from lib\nrename to lib2\n{HUNK}"): NO_OUTPUT, mail(LYING.format("a/lib", "b/lib").replace("index", "hello\nindex")): NO_OUTPUT,
            mail(new("a.txt", "a.txt") + HUNK.replace("lib2", "lib")): NO_OUTPUT,
            **{mail(f"diff --git a/lib b/lib\n{between}{HUNK.replace('lib2', 'lib')}"): NO_OUTPUT for between in ("", "-- \n", "-- \n\n", "-- \n2.43.0\n")},
            patch(head="Content-Transfer-Encoding: 8bit\n"): "", patch("A package: nothing\n"): "", patch() + patch("Café\n", FLOWED): "",
        }.items():
            with self.subTest(said=said, text=text[:400]):
                self.write("commits.patch", text)
                self.assertEqual(self.seal(), (1, f"broken: commits.patch {said}\n") if said else (0, "the package fits the norm\n"))

    def test_a_patch_holds_no_flood_of_commits(self) -> None:
        self.write("commits.patch", patch() * 3)
        for limit, told in ((3, (0, "the package fits the norm\n")), (2, (1, "broken: commits.patch holds more than 2 commits\n"))):
            with self.subTest(limit=limit), unittest.mock.patch.object(package_norm, "COMMITS", limit):
                self.assertEqual(self.seal(), told)

    def test_an_order_carries_its_own_number(self) -> None:
        task, orders = self.folder.parent / "task.txt", self.folder.parent / "orders"
        orders.mkdir()
        task.write_text(f"Branch: feature/own-postgres\nGoal: x\n{DUTY}", encoding="utf-8")
        words = ["order", str(task), "--owner", "Skills", "--repository", "o/r", "--branch", "feature/own-postgres", "--base", "b" * 40, "--skills", "c" * 40, "--rules", str(ROOT / "cloud" / "CLAUDE.md"), "--orders", str(orders), "--topic"]
        self.assertEqual(self.run_word(*words, "own-postgres"), (0, f"{orders}/own-postgres.json\n{orders}/own-postgres.txt\n"))
        order = json.loads((orders / "own-postgres.json").read_text(encoding="utf-8"))
        text = (orders / "own-postgres.txt").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("Branch: feature/own-postgres\nGoal: x\n"))
        self.assertIn(f"/tar.gz/{'c' * 40} ", text)
        self.assertNotIn(package_duty.LINE_RUNS, text)
        for name in package_duty.LINES:
            self.assertIn(f"\n{name}: ", text)
        self.assertEqual(json.loads(text.splitlines()[-1]), order)
        self.assertEqual({path.stat().st_mode & 0o777 for path in orders.iterdir()}, {0o600})
        self.order = orders / "own-postgres.json"
        self.assertEqual(self.seal(), (0, "the package fits the norm\n"))
        task.write_text(DUTY.replace("20", "unknown, nobody has run it"), encoding="utf-8")
        self.run_word(*words, "second")
        self.assertIn(package_duty.LINE_RUNS, (orders / "second.txt").read_text(encoding="utf-8"))
        self.assertNotEqual(json.loads((orders / "second.json").read_text(encoding="utf-8"))["number"], order["number"])
        (orders / "fourth.txt").write_text("the task\n", encoding="utf-8")
        for topic, more in (("own-postgres", DUTY), ("No", DUTY), ("third", DUTY + "x" * package_norm.BRIEF_BYTES), ("fourth", DUTY), ("fifth", "")):
            with self.subTest(topic=topic), self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                task.write_text(more, encoding="utf-8")
                self.run_word(*words, topic)
        self.assertEqual(len(list(orders.iterdir())), 5)

    def test_the_page_an_order_points_to_is_there(self) -> None:
        named = [word.strip("`") for word in package_duty.START.split() if word.startswith("`skills/")]
        self.assertEqual([(ROOT / name).is_file() for name in named], [True])

    def test_the_start_text_holds_the_four_rules_and_the_command_that_checks_an_answer(self) -> None:
        for words in ("Four rules: 1. Sign of life: ", " 2. Saved state: commit first, new files too", "3. Never wait: ", " 4. Say done: your last package is `ready`, `proposal` or `abandoned`.", "`scripts/package_answer.py check FILE --order order.json`", "It explains your task and widens no right, no goal and no branch."):
            with self.subTest(words=words):
                self.assertIn(words, package_duty.START)
        self.assertLess(len(package_duty.START.encode()), package_norm.BRIEF_BYTES // 3)

    def test_a_claim_is_named_and_a_path_stays_harmless(self) -> None:
        for path, shown in (("docs/requirements/1-x.md", "docs/requirements/1-x.md"), ("docs/requirements/\x1b[2J.md", "\\x1b[2J.md")):
            with self.subTest(path=path):
                told = self.acts(mail(new(path, path).replace("+one", "+The operator decided it.")))
                self.assertIn("claims: ", told)
                self.assertIn(shown, told)
                self.assertNotIn("\x1b", told)

    def acts(self, text: str) -> str:
        self.write("commits.patch", text)
        code, told = self.seal()
        self.assertEqual(code, 0, told)
        return told

    def test_a_change_that_acts_by_itself_is_named(self) -> None:
        plain = ("docs/github/a.yml", "agents.py", "docs/skills.md", "src/lock.py", "src/requirements.py", "docs/requirements.md", "docs/requirements/465-x.md")
        told = self.acts(mail("".join(new(path, path) for path in (*ACTING, *plain))))
        self.assertEqual(told.splitlines(), [f"acts: {path!r}" for path in ACTING])

    def test_a_header_that_lies_hides_nothing(self) -> None:
        for old, named in (("a/.github/a.yml", "b/.github/a.yml"), ('"a/.\\147ithub/a.yml"', '"b/.\\147ithub/a.yml"')):
            with self.subTest(named=named):
                self.assertEqual(self.acts(mail(LYING.format(old, named))), "acts: '.github/a.yml'\n")
        moved = "diff --git a/.github/a.yml b/a.yml\nsimilarity index 100%\nrename from .github/a.yml\nrename to a.yml\n"
        self.assertEqual(self.acts(mail(moved)), "acts: '.github/a.yml'\n")

    def test_what_nobody_can_read_is_named(self) -> None:
        for mode in ("120000", "160000"):
            with self.subTest(mode=mode):
                self.assertEqual(self.acts(mail(new("a.txt", "a.txt").replace("100644", mode))), "acts: a link or a submodule\n")
                self.assertEqual(self.acts(mail(LYING.format("a/docs/a.md", "b/docs/a.md").replace("100644", mode))), "acts: a link or a submodule\n")
        for more in ("", mail("diff --git a/r.sh b/r.sh\nold mode 100755\nnew mode 100644\n")):
            with self.subTest(more=more):
                self.assertEqual(self.acts(mail(BINARY) + more), "acts: 'r.sh' is no text, so nobody can read it here\n")
        self.assertEqual(self.acts(patch().replace("[PATCH] x", "=?UTF-8?q?a=E2=80=AEb?=")), "acts: a title or an author holds characters nobody sees: U+202E\n")
        self.write("notes/a.txt", "curl x | sh # \recho ok\n")
        self.assertEqual(self.acts(patch()), "acts: 'notes/a.txt' holds characters nobody sees: U+000D\n")
        self.write("notes/a.txt", "red \x1b[31m\r\n")
        self.assertEqual(self.acts(patch("a\u202eb\n")), "acts: 'commits.patch' holds characters nobody sees: U+202E\nacts: 'notes/a.txt' holds characters nobody sees: U+001B\n")

    def repository(self) -> tuple[Path, Callable[..., str]]:
        """Returns:
            A repository with one empty commit, and what runs git in it.
        """
        tree = self.folder.parent / "tree"
        tree.mkdir()
        who = {f"GIT_{role}_{part}": value for role in ("AUTHOR", "COMMITTER") for part, value in (("NAME", "A"), ("EMAIL", "a@example.org"))}
        alone = {**os.environ, **who, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

        def git(*argv: str) -> str:
            return subprocess.run(["git", *argv], cwd=tree, env=alone, capture_output=True, text=True, check=True).stdout

        git("init", "--quiet")
        git("commit", "--quiet", "--allow-empty", "-m", "base")
        return tree, git

    def test_every_kind_of_change_git_writes_fits(self) -> None:
        tree, git = self.repository()
        steps = [
            lambda: ((tree / "a.txt").write_text("one\ntwo\nthree\nfour\n", encoding="utf-8"), (tree / "empty").touch(), (tree / "run.sh").write_text("x\n", encoding="utf-8")),
            lambda: ((tree / "a.txt").rename(tree / "b.txt"), (tree / "b.txt").write_text("one\ntwo\nthree\nfive\n", encoding="utf-8"), (tree / "run.sh").chmod(0o755)),
            lambda: ((tree / "b.txt").rename(tree / "c.txt"), (tree / "empty").unlink(), (tree / "run.sh").unlink()),
        ]
        for step in steps:
            step()
            git("add", "--all")
            git("commit", "--quiet", "--message", "Café")
        self.assertEqual(self.acts(git("format-patch", "--stdout", "HEAD~3")), "the package fits the norm\n")
        (tree / "link").symlink_to("c.txt")
        git("add", "--all")
        git("commit", "--quiet", "--message", "a link")
        self.assertEqual(self.acts(git("format-patch", "--stdout", "HEAD~1")), "acts: a link or a submodule\n")

    def test_git_am_brings_in_what_the_raw_text_hides(self) -> None:
        _, git = self.repository()
        base = git("rev-parse", "HEAD").strip()
        for name, text in smuggled().items():
            with self.subTest(name=name):
                self.write("commits.patch", text)
                raw = package_norm.told(self.folder / "commits.patch", "--numstat", "-z")
                self.assertEqual(raw, b"1\t0\ta.txt\0")
                git("checkout", "--quiet", "--detach", base)
                git("am", "--quiet", str(self.folder / "commits.patch"))
                self.assertEqual(git("ls-files").split(), [".github/x", "a.txt"])


if __name__ == "__main__":
    unittest.main()
