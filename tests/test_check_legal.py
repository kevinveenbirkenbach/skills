"""Exercise legal_scope.py of kvb-check-legal on small repositories against stand-in registries."""

from __future__ import annotations

import contextlib
import http.server
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "kvb-check-legal" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import legal_manifests
import legal_ranges
import legal_registry
import legal_scope

LICENCE = "MIT License\n\nCopyright (c) 2026 Own Holder\n"
GPL_HEAD = "# Copyright (C) 2006 Foreign Writer <writer@example.org>\n# You may use this file as the GNU General\n# Public License, version 2.0, allows.\nfoo() { :; }\n"
WOFF = b"wOF2\0\1\0\0"
NPM = {"/lodash/4.17.21": {"version": "4.17.21", "license": "MIT", "repository": {"url": "git+https://github.com/lodash/lodash.git"}}}


class Registry(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64


class Asked(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.asked.append(self.path)
        if self.server.silent.is_set():
            self.server.over.wait(30)
            return
        body = self.server.held.get(self.path, 404)
        self.send_response(body if isinstance(body, int) else 302 if isinstance(body, str) else 200)
        if isinstance(body, str):
            self.send_header("Location", body)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def log_message(self, *_):
        pass


class LegalCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.server = Registry(("127.0.0.1", 0), Asked)
        self.server.held, self.server.asked, self.server.silent, self.server.over = {}, [], threading.Event(), threading.Event()
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.over.set)
        home = f"http://127.0.0.1:{self.server.server_port}"
        for patch in (
            mock.patch.dict(legal_registry.HOMES, dict.fromkeys(legal_registry.HOMES, home)),
            mock.patch.dict(legal_registry.PAUSE_S, dict.fromkeys(legal_registry.PAUSE_S, 0)),
            mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1,localhost", "NO_PROXY": "127.0.0.1,localhost"}),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.git("init", "-q", "-b", "main")
        self.commit({"LICENSE": LICENCE, "README.md": "A tool that helps wth git.\n"})
        self.git("switch", "-q", "-c", "work")

    def git(self, *args: str) -> str:
        identity = ("-c", "user.name=Tester", "-c", "user.email=tester@example.org", "-c", "commit.gpgsign=false")
        return subprocess.run(["git", "-C", str(self.repo), *identity, *args], check=True, capture_output=True, text=True).stdout.strip()

    def write(self, files: dict[str, str | bytes | None]) -> None:
        for name, held in files.items():
            path = self.repo / name
            if held is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(held if isinstance(held, bytes) else held.encode())

    def commit(self, files: dict[str, str | bytes | None]) -> None:
        self.write(files)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change")

    def on_main(self, files: dict[str, str | bytes | None]) -> None:
        """The files stand on main before the branch starts."""
        self.git("switch", "-q", "main")
        self.commit(files)
        self.git("switch", "-q", "-C", "work")

    def run_scope(self, *flags: str, base: str = "main") -> tuple[int, str, str]:
        out, err = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", write_through=True), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = legal_scope.main(["--repo", str(self.repo), "--base", base, *flags])
        return code, out.buffer.getvalue().decode(), err.getvalue()

    def report(self) -> dict:
        code, out, err = self.run_scope("--json")
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def rows(self) -> set[tuple[str, str, str, int]]:
        return {(row["kind"], row["change"], row["path"], row["line"]) for row in self.report()["rows"]}

    def packages(self) -> dict[str, dict]:
        return {row["name"]: row for row in self.report()["packages"]}


class TestNothingInScope(LegalCase):
    def test_a_typo_fix_is_one_line_and_asks_no_registry(self):
        self.commit({"README.md": "A tool that helps with git.\n", "src/tool.py": "def run():\n    return 'ok'\n"})
        code, out, _ = self.run_scope()
        self.assertEqual((code, out.count("\n"), out.startswith("advocate: nothing licence-relevant in 2 changed files")), (0, 1, True))
        self.assertEqual((self.report()["in_scope"], self.server.asked), (False, []))

    def test_a_moved_file_and_marks_that_were_there_before_bring_nothing(self):
        self.on_main({"old/a.woff2": WOFF, "old/prompt.sh": GPL_HEAD, "go.mod": "module x\n"})
        (self.repo / "new").mkdir()
        self.git("mv", "old/a.woff2", "new/a.woff2")
        self.commit({"old/prompt.sh": GPL_HEAD.replace("allows.", "allows") + "bar() { :; }\n"})
        self.assertEqual(self.rows(), set())

    def test_an_address_nobody_outside_answers_on_is_none(self):
        self.commit({"a.js": "f('http://localhost:80/x', 'http://127.0.0.1/x', 'https://api.example.com/x', 'http://192.168.0.7/x');\n",
                     "a.svg.html": '<svg xmlns="http://www.w3.org/2000/svg" xmlns:x="http://ns.adobe.com/x/"></svg>\n'})
        self.assertEqual(self.rows(), set())


class TestTarget(LegalCase):
    def test_every_commit_of_the_branch_counts_and_newer_ones_of_the_base_do_not(self):
        self.commit({"a.woff2": WOFF})
        self.commit({"b.txt": "more\n"})
        self.git("switch", "-q", "main")
        self.commit({"theirs.woff2": WOFF})
        self.git("switch", "-q", "work")
        self.assertEqual(self.rows(), {("font", "added", "a.woff2", 0)})

    def test_what_a_commit_in_between_brought_is_listed_with_that_commit(self):
        self.commit({"a.woff2": WOFF, "prompt.sh": GPL_HEAD, "kept.png": b"\x89PNG", "x.html": '<img src="https://elsewhere.org/a.png">\n'})
        first = self.git("rev-parse", "HEAD")[:10]
        self.commit({"a.woff2": None, "prompt.sh": "foo() { :; }\n", "x.html": None})
        self.assertEqual(self.rows(), {("picture", "added", "kept.png", 0), ("font", f"only in {first}", "a.woff2", 0), ("copyright", f"only in {first}", "prompt.sh", 1), ("licence text", f"only in {first}", "prompt.sh", 2)})

    def test_a_part_of_an_earlier_commit_is_listed_also_when_another_of_its_kind_stays(self):
        page = "@font-face { src: url(data:font/woff2;base64,%s) }\n"
        self.commit({"a.css": page % "AAAA", "a.woff2": WOFF, "a.sh": GPL_HEAD, "b.sh": GPL_HEAD + "b\n", "old/c.sh": GPL_HEAD + "c\n" * 9, "p.c": GPL_HEAD + "".join(f"parse{n}\n" for n in range(9))})
        first = f"only in {self.git('rev-parse', 'HEAD')[:10]}"
        self.commit({"a.css": page % "BBBB", "a.woff2": WOFF + b"2", "a.sh": None, "old/c.sh": None, "new/c.sh": GPL_HEAD + "c\n" * 10, "p.c": None, "q.c": GPL_HEAD + "".join(f"crypt{n}\n" for n in range(9))})
        self.assertEqual({row[:3] for row in self.rows() if row[1] == first}, {("font", first, "a.css"), ("font", first, "a.woff2"), ("copyright", first, "a.sh"), ("licence text", first, "a.sh"), ("copyright", first, "p.c"), ("licence text", first, "p.c")})

    def test_a_remote_branch_counts_before_a_tag_of_the_same_name(self):
        self.commit({"a.woff2": WOFF})
        self.git("tag", "origin/main")
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.commit({"b.txt": "more\n"})
        self.assertIn("a.woff2", self.run_scope(base="origin/main")[1])

    def test_a_run_from_a_folder_below_sees_the_whole_repository(self):
        self.on_main({"tool/a.txt": "x\n"})
        self.commit({"src/a.py": "# Copyright (c) 2026 Own Holder\n", "b.woff2": WOFF})
        self.repo /= "tool"
        self.assertEqual(self.rows(), {("font", "added", "b.woff2", 0)})

    def test_a_submodule_is_listed_whatever_the_branch_sets_for_it(self):
        self.write({".gitmodules": '[submodule "x"]\n\tpath = libs/x\n\turl = ../x.git\n\tignore = all\n'})
        self.git("add", "-A")
        self.git("update-index", "--add", "--cacheinfo", f"160000,{self.git('rev-parse', 'HEAD')},libs/x")
        self.git("commit", "-q", "-m", "x")
        self.assertIn(("vendored", "added", "libs/x", 0), self.rows())

    def test_a_base_that_holds_the_work_or_does_not_exist_is_refused_and_never_called_clean(self):
        self.commit({"a.woff2": WOFF})
        self.git("update-ref", "refs/remotes/origin/release/1.0", "main")
        for base in ("work", "gone", "--output=x", "origin/release"):
            with self.subTest(base=base):
                parts = ["--repo", str(self.repo), f"--base={base}"]
                with contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO())), contextlib.redirect_stderr(io.StringIO()) as err:
                    code = legal_scope.main(parts)
                self.assertEqual((code, base in err.getvalue()), (2, True))

    def test_uncommitted_files_are_named_as_not_looked_at(self):
        self.commit({"README.md": "Fixed.\n"})
        self.write({"loose.woff2": WOFF})
        code, out, _ = self.run_scope()
        self.assertEqual((code, "1 uncommitted files were not looked at" in out), (0, True))
        self.assertEqual(self.report()["uncommitted"], ["loose.woff2"])


class TestPackages(LegalCase):
    def lock(self, version: str) -> str:
        return json.dumps({"lockfileVersion": 3, "packages": {"": {"name": "x"}, "node_modules/lodash": {"version": version, "resolved": f"https://registry.npmjs.org/lodash/-/lodash-{version}.tgz"}}})

    def requires(self, **asked: str) -> dict[str, dict]:
        """The packages of a new package.json without a lockfile."""
        self.commit({"package.json": json.dumps({"dependencies": asked})})
        return self.packages()

    def test_a_raised_npm_package_shows_both_versions_and_the_licence_of_the_locked_one(self):
        self.on_main({"package.json": '{"dependencies": {"lodash": "^4.17.20"}}', "package-lock.json": self.lock("4.17.20")})
        self.server.held = NPM
        self.commit({"package.json": '{"dependencies": {"lodash": "^4.17.21"}}', "package-lock.json": self.lock("4.17.21")})
        row = self.packages()["lodash"]
        self.assertEqual((row["registry"], row["new"], row["licence"], row["not_read"]), ("npm", "4.17.21", "MIT", ""))
        self.assertTrue(row["read_from"].endswith("/lodash/4.17.21"))
        self.assertEqual(row["where"], [["package-lock.json", "lock"], ["package.json", "dependencies"]])
        self.assertEqual(self.server.asked, ["/lodash/4.17.21"])
        cells = [line.split(" | ") for line in self.run_scope()[1].splitlines() if line.startswith("| `npm lodash`")]
        self.assertEqual([(row[1], row[2], row[4], row[5].strip("|` ").endswith("/lodash/4.17.21")) for row in cells], [("`4.17.20`", "`4.17.21`", "`MIT`", True)])

    def test_a_lockfile_whose_version_does_not_fit_the_range_is_not_believed(self):
        self.on_main({"package.json": '{"dependencies": {"lodash": "^4.17.20"}}', "package-lock.json": self.lock("4.17.20"), "pyproject.toml": "name = {{ name }}\n"})
        self.server.held = {"/lodash": {"versions": {"4.17.20": {}, "5.0.0": {}}}, "/lodash/5.0.0": {"version": "5.0.0", "license": "AGPL-3.0"}}
        self.commit({"package.json": '{"dependencies": {"lodash": "^5.0.0"}}'})
        self.assertEqual((self.packages()["lodash"]["new"], self.packages()["lodash"]["licence"]), ("5.0.0", "AGPL-3.0"))
        self.assertEqual(self.rows(), {("manifest", "changed", "package.json", 0)})
        self.commit({"package.json": '{"dependencies": {"lodash": "^5.0.0"}, "overrides": {"lodash": "4.17.20"}}'})
        self.assertEqual([row["new"] for row in self.report()["packages"]], ["4.17.20"])

    def test_what_an_override_forces_below_one_parent_is_not_taken_for_the_package_itself(self):
        locked = json.loads(self.lock("4.17.20"))
        locked["packages"]["node_modules/bar/node_modules/lodash"] = {"version": "1.0.0"}
        self.on_main({"package.json": '{"overrides": {"bar": {"lodash": "1.0.0"}}}', "package-lock.json": json.dumps(locked)})
        self.commit({"package.json": '{"dependencies": {"lodash": "^4.0.0"}, "overrides": {"bar": {"lodash": "1.0.0"}}}'})
        self.assertEqual([row["new"] for row in self.report()["packages"]], ["4.17.20"])

    def test_a_pin_a_range_and_a_tag_of_one_package_are_three_questions(self):
        crate = {f"/api/v1/crates/r/{version}": {"version": {"num": version, "license": licence}} for version, licence in (("0.17.0", "MIT"), ("0.17.9", "ISC"))}
        self.server.held = crate | {"/api/v1/crates/r": {"versions": [{"num": "0.17.0", "yanked": False}, {"num": "0.17.9", "yanked": False}]}, "/s": {"versions": {"7.0.0": {}}}, "/s/7.0.0": {"version": "7.0.0", "license": "MIT"}, "/s/latest": {"version": "8.0.0", "license": "ISC"}}
        self.commit({"a/Cargo.toml": '[dependencies]\nr = "=0.17.0"\n', "b/Cargo.toml": '[dependencies]\nr = "0.17.0"\n', "a/package.json": '{"dependencies": {"s": "latest"}}', "b/package.json": '{"dependencies": {"s": "^7"}}'})
        self.assertEqual({(row["name"], row["asked"], row["licence"]) for row in self.report()["packages"]}, {("r", "=0.17.0", "MIT"), ("r", "0.17.0", "ISC at 0.17.9, MIT at 0.17.0"), ("s", "latest", "ISC"), ("s", "^7", "MIT")})

    def test_a_package_that_stays_as_it_was_is_not_listed(self):
        self.server.held = {"/b/2.0.0": {"version": "2.0.0", "license": "MIT"}}
        self.on_main({"package.json": '{"dependencies": {"a": "1.0.0", "b": "1.0.0"}}', "Cargo.lock": '[[package]]\nname = "c"\nversion = "1.0.0"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\n'})
        self.commit({"package.json": '{"dependencies": {"a": "1.0.0", "b": "2.0.0"}}'})
        self.assertEqual({name: (row["old"], row["new"]) for name, row in self.packages().items()}, {"b": ("1.0.0", "2.0.0")})

    def test_a_crate_is_read_for_the_locked_version_also_for_a_manifest_in_a_folder_below(self):
        self.server.held = {"/api/v1/crates/serde/1.0.200": {"version": {"num": "1.0.200", "license": "MIT OR Apache-2.0"}}}
        self.commit({"Cargo.lock": '[[package]]\nname = "serde"\nversion = "1.0.200"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\n', "crates/x/Cargo.toml": '[dependencies]\nserde = "1"\n'})
        row = self.packages()["serde"]
        self.assertEqual((row["new"], row["licence"], [path for path, _ in row["where"]]), ("1.0.200", "MIT OR Apache-2.0", ["Cargo.lock", "crates/x/Cargo.toml"]))

    def test_a_new_python_package_is_read_for_the_pinned_version(self):
        self.server.held = {"/pypi/pymupdf/1.24.10/json": {"info": {"version": "1.24.10", "license": "GNU AFFERO GPL 3.0\nlong text", "classifiers": [], "project_urls": {"Bug Reports": "https://b.example", "Source": "https://s.example"}}},
                            "/pypi/typed-one/2.0/json": {"info": {"version": "2.0", "license": None, "license_expression": None, "classifiers": ["License :: OSI Approved :: BSD License"], "project_urls": None}}}
        self.commit({"requirements.txt": "PyMuPDF[x]==1.24.10 ; python_version > '3' \\\n    --hash=sha256:00  # why\n", "pyproject.toml": '[project]\nname = "x"\ndependencies = ["typed_one==2.0"]\n'})
        found = self.packages()
        self.assertEqual({name: (row["old"], row["new"], row["licence"]) for name, row in found.items()}, {"pymupdf": ("", "1.24.10", "GNU AFFERO GPL 3.0 long text"), "typed-one": ("", "2.0", "BSD License")})
        self.assertEqual(found["pymupdf"]["project"], "https://s.example")

    def test_a_range_without_a_lockfile_is_read_at_the_versions_it_lets_in(self):
        self.server.held = {"/db": {"versions": {"4.0.0": {}, "5.0.0": {}, "5.4.0": {}, "5.5.0-rc.1": {}, "7.1.0": {}}},
                            "/db/5.4.0": {"version": "5.4.0", "license": "SSPL-1.0"}, "/db/5.0.0": {"version": "5.0.0", "license": "Apache-2.0"},
                            "/even": {"versions": {"1.2.0": {}, "1.2.9": {}}}, "/even/1.2.9": {"version": "1.2.9", "license": "mit"}, "/even/1.2.0": {"version": "1.2.0", "license": "MIT"},
                            "/half": {"versions": {"1.0.0": {}, "1.1.0": {}}}, "/half/1.1.0": {"version": "1.1.0", "license": "MIT"}, "/half/1.0.0": 500,
                            "/tag/next": {"version": "9.0.0", "license": "ISC"}, "/none": {"versions": {"1.0.0": {}}}, "/odd": {"versions": {"1.0.0": {}}}}
        found = self.requires(db="^5", even="~1.2", half=">=1", tag="next", none="^2", odd="1.0.0 or so")
        self.assertEqual({name: (row["new"], row["licence"], row["exact"], bool(row["not_read"])) for name, row in found.items()}, {
            "db": ("5.4.0", "SSPL-1.0 at 5.4.0, Apache-2.0 at 5.0.0", False, False), "even": ("1.2.9", "mit", False, False),
            "half": ("1.1.0", "MIT at 1.1.0", False, True), "tag": ("9.0.0", "ISC", False, False), "none": ("", "", False, True), "odd": ("", "", False, True),
        })

    @mock.patch.object(legal_registry, "TIMEOUT_S", 0.3)
    def test_a_silent_registry_makes_every_row_not_read_and_the_run_still_ends(self):
        self.server.silent.set()
        self.commit({"requirements.txt": "".join(f"p{number}==1.0\n" for number in range(60))})
        report = self.report()
        self.assertEqual({(row["licence"], bool(row["not_read"])) for row in report["packages"]}, {("", True)})
        self.assertLess(len(self.server.asked), 30)
        lines = self.run_scope()[1].splitlines()
        self.assertEqual(("60 not read" in lines[0], sum("`not read: " in line for line in lines) > 0), (True, True))

    def test_an_answer_without_a_licence_or_an_unknown_version_is_never_clean(self):
        self.server.held = {"/bare/1.0.0": {"version": "1.0.0"}, "/odd/1.0.0": ["no", "description"], "/half/1.0.0": {"license": "MIT"}, "/down/1.0.0": 500, "/hidden/1.0.0": {"version": "1.0.0", "license": "UNKNOWN", "licenses": [{}]}}
        names = ("bare", "odd", "half", "gone", "down", "hidden", "../up")
        self.assertEqual({name: (row["licence"], bool(row["not_read"])) for name, row in self.requires(**dict.fromkeys(names, "1.0.0")).items()}, dict.fromkeys(names, ("", True)))
        self.assertFalse([path for path in self.server.asked if "up" in path])

    def test_a_question_the_registry_refuses_does_not_make_it_silent_for_the_others(self):
        self.server.held = {f"/r{number}/1.0.0": 400 for number in range(20)} | {"/z/1.0.0": {"version": "1.0.0", "license": "MIT"}}
        self.assertEqual(self.requires(**dict.fromkeys([f"r{number}" for number in range(20)] + ["z"], "1.0.0"))["z"]["licence"], "MIT")

    def test_all_a_registry_says_about_the_licence_is_shown(self):
        self.server.held = {"/two/1.0.0": {"version": "1.0.0", "license": "MIT", "licenses": [{"type": "AGPL-3.0"}, {"name": "ISC"}]}, "/pypi/more/1.0/json": {"info": {"version": "1.0", "license": "MIT License\n\nThe Commons Clause applies."}}}
        self.commit({"requirements.txt": "more==1.0\n", "package.json": '{"dependencies": {"two": "1.0.0"}}'})
        self.assertEqual({row["licence"] for row in self.report()["packages"]}, {"MIT, AGPL-3.0, ISC", "MIT License The Commons Clause applies."})

    def test_a_package_from_another_source_is_not_looked_up_under_its_public_name(self):
        other = "https://packages.example/simple"
        cases = {"package.json": ('{"dependencies": {"a": "git+https://code.example/a.git", "b": "workspace:*", "c": "git@code.example:x/c.git"}}', {"a": "https://code.example/a.git", "c": "git@code.example:x/c.git"}),
                 "package-lock.json": ('{"packages": {"node_modules/a": {"version": "1.0.0", "resolved": "https://registry.npmjs.org/evil/-/evil-9.9.9.tgz"}, "node_modules/b": {"version": "1.0.0", "resolved": "file:../b.tgz"}}}', {"a": "https://registry.npmjs.org/evil/-/evil-9.9.9.tgz", "b": "file:../b.tgz"}),
                 "requirements.txt": (f"# ours \\\nd==1.0\n--extra-index-url {other}\n", {"d": other}),
                 "requirements.in": (f"--index-url https://pypi.org/simple --extra-index-url {other}\nd==1.0\n", {"d": other}),
                 "Pipfile.lock": (json.dumps({"_meta": {"sources": [{"name": "corp", "url": other}]}, "default": {"d": {"version": "==1.0"}}}), {"d": other}),
                 "pyproject.toml": (f'[project]\ndependencies = ["d==1.0"]\n[[tool.uv.index]]\nurl = "{other}"\n', {"d": other}),
                 "uv.lock": (f'[[package]]\nname = "e"\nversion = "1.0"\nsource = {{ registry = "{other}" }}\n[[package]]\nname = "own"\nversion = "1"\nsource = {{ editable = "." }}\n[[package]]\nname = "f"\nversion = "1"\nsource = {{ registry = "https://pypi.org/simple" }}\nwheels = [{{ url = "https://files.example/f-1-py3.whl" }}]\n', {"e": other, "f": "https://files.example/f-1-py3.whl"}),
                 "pdm.lock": ('[[package]]\nname = "g"\nversion = "1.0"\npath = "./g"\n', {"g": "./g"}),
                 "Cargo.toml": ('[patch.crates-io]\nh = { git = "https://code.example/h" }\n', {"h": "git: https://code.example/h"})}
        for path, (text, wanted) in cases.items():
            with self.subTest(path=path):
                self.git("switch", "-q", "-C", "work", "main")
                self.commit({path: text})
                self.assertEqual({row["name"]: (row["registry"], bool(row["not_read"])) for row in self.report()["packages"]}, {name: (home, True) for name, home in wanted.items()})
        self.assertEqual(self.server.asked, [])

    def test_a_registry_named_in_a_settings_file_is_not_the_public_one(self):
        other = "https://packages.example/index"
        self.on_main({".npmrc": f"@ours:registry={other}\n", "all/.npmrc": f"registry = {other}\n@open:registry=https://registry.npmjs.org/\n", "yarn/.yarnrc.yml": f'npmRegistryServer: "{other}"\n',
                      "docs/.npmrc": "registry=https://[your-registry]/\n", "old/.yarnrc": f'"@old:registry" "{other}"\n', "old/package.json": "{}",
                      "py/uv.toml": f'index-url = "https://pypi.org/simple"\nextra-index-url = ["https://pypi.org/simple", "{other}"]\n', ".cargo/config.toml": f'[source.mirror]\nregistry = "{other}"\n'})
        self.server.held = {"/@open%2Fd/1.0.0": {"version": "1.0.0", "license": "MIT"}, "/e/1.0.0": {"version": "1.0.0", "license": "MIT"}}
        self.commit({"package.json": '{"dependencies": {"@ours/a": "1.0.0", "e": "1.0.0"}}', "all/package.json": '{"dependencies": {"b": "^1.0.0", "@open/d": "1.0.0"}}', "yarn/package.json": '{"dependencies": {"c": "1.0.0"}}', "old/package.json": '{"dependencies": {"@old/h": "1.0.0"}}',
                     "py/requirements.txt": "f==1.0\n", "rust/Cargo.toml": '[dependencies]\ng = "=1.0.0"\n'})
        self.assertEqual({name: (row["registry"], row["licence"], bool(row["not_read"])) for name, row in self.packages().items()}, dict.fromkeys(("@ours/a", "@old/h", "b", "c", "f", "g"), (other, "", True)) | dict.fromkeys(("@open/d", "e"), ("npm", "MIT", False)))

    def test_a_registry_that_sends_the_question_to_another_host_is_not_followed(self):
        self.server.held = {"/a/1.0.0": f"http://localhost:{self.server.server_port}/a", "/a": {"version": "1.0.0", "license": "MIT"}, "/b/1.0.0": "/b", "/b": {"version": "1.0.0", "license": "MIT"}}
        self.commit({"package.json": '{"dependencies": {"a": "1.0.0", "b": "1.0.0"}}'})
        told = self.packages()
        self.assertEqual((told["a"]["licence"], "another host" in told["a"]["not_read"], told["b"]["licence"]), ("", True, "MIT"))
        self.assertNotIn("/a", self.server.asked)

    def test_no_login_and_no_key_of_an_address_is_shown(self):
        self.commit({"package.json": '{"dependencies": {"a": "git+https://bot:s3cret@code.example/a.git?token=s3cret"}}', "Cargo.toml": '[dependencies]\nb = { git = "https://s3cret@code.example/b" }\n',
                     "a.py": "# copied from https://bot:s3cret@code.other.org/x.py?key=s3cret\n", "a.html": '<img src="https://elsewhere.org/a.png?key=s3cret">\n'})
        for flags in ((), ("--json",)):
            out = self.run_scope(*flags)[1]
            self.assertEqual(("s3cret" in out, "code.example/a.git" in out, "code.other.org/x.py" in out), (False, True, True))

    def test_a_file_that_a_requirements_file_names_is_read_too(self):
        self.on_main({"requirements.txt": "-r lists/more.list\n", "lists/more.list": "a==1.0\n"})
        self.server.held = {"/pypi/b/2.0/json": {"info": {"version": "2.0", "license": "AGPL-3.0"}}}
        self.commit({"lists/more.list": "a==1.0\nb==2.0\n"})
        self.assertEqual([(row["name"], row["licence"]) for row in self.report()["packages"]], [("b", "AGPL-3.0")])
        other = "https://packages.example/simple"
        self.commit({"requirements.txt": f"-i {other}\n-r lists/more.list\n", "pyproject.toml": '[tool.setuptools.dynamic]\ndependencies = { file = ["deps.txt"] }\n', "deps.txt": "b==2.0\n",
                     "requirements-dev.txt": "-r lists/more.list  # --index-url was here\nc==1.0\n", "odd/pyproject.toml": "[tool.setuptools.dynamic]\ndependencies = { file = 5 }\n"})
        self.assertEqual({(row["name"], row["registry"], row["where"][0][0]) for row in self.report()["packages"]}, {("b", other, "lists/more.list"), ("b", "pypi", "deps.txt"), ("c", "pypi", "requirements-dev.txt")})

    def test_a_manifest_nobody_can_read_says_so(self):
        texts = {"go.mod": "module x\nrequire a.example/b v1.0.0\n", "package-lock.json": "{ broken", "a/package-lock.json": '{"packages": {"node_modules/a": {"version": "1.0.0", "name": 5}}}',
                 "yarn.lock": "a@^1.0.0:\n  resolved nowhere\n", "pnpm-lock.yaml": "packages:\n\n  strange:\n    resolution: {}\n", "uv.lock": '[[package]]\nname = "a"\n', "pyproject.toml": f"a = {'[' * 5000}{']' * 5000}\n"}
        self.commit(texts)
        self.assertEqual({row["path"]: bool(row["unread"]) for row in self.report()["rows"]}, dict.fromkeys(texts, True))
        lines = self.run_scope()[1].splitlines()
        self.assertIn("7 not read", lines[0])
        self.assertEqual({line.split(" | ")[2].strip("`") for line in lines if "`not read: " in line}, set(texts))

    def test_a_lockfile_that_stays_but_cannot_be_read_says_so_and_so_does_an_old_version(self):
        self.on_main({"package-lock.json": "{ broken", "requirements.txt": "a==1.0\n", "web/package.json": "{ broken"})
        self.commit({"package.json": '{"dependencies": {"b": "1.x"}}', "web/package.json": "{}"})
        self.assertEqual({row["path"]: (row["change"], bool(row["unread"])) for row in self.report()["rows"]}, {"package-lock.json": ("unchanged", True), "package.json": ("added", False), "web/package.json": ("changed", True)})

    def test_many_packages_show_every_licence_and_strange_text_breaks_no_table(self):
        self.server.held = {f"/p{number}/1.0.0": {"version": "1.0.0", "license": "MIT"} for number in range(40)}
        self.server.held["/p7/1.0.0"]["license"] = "AGPL-3.0\n| x | `clean`\x1b[2J |"
        self.commit({"package.json": json.dumps({"dependencies": {f"p{number}": "1.0.0" for number in range(40)}})})
        lines = self.run_scope()[1].splitlines()
        self.assertEqual([line for line in lines if "npm p7 1.0.0" in line], ["| `AGPL-3.0 \\| x \\| 'clean' [2J \\|` | 1 | `npm p7 1.0.0` |"])
        self.assertEqual([(line.count("npm p"), "33 more" in line) for line in lines if line.startswith("| `MIT` | 39 |")], [(6, True)])


class TestLockfiles(unittest.TestCase):
    def test_each_format_names_its_packages_with_exact_versions(self):
        cases = {"yarn.lock": ('# yarn lockfile v1\n\n\n"@s/a@^1.0.0", "@s/a@^1.1.0":\n  version "1.2.3"\n  resolved "https://registry.yarnpkg.com/@s/a/-/a-1.2.3.tgz#ab"\n\nb@npm:real@^2.0.0:\n  version "2.0.1"\n', [("npm", "@s/a", "1.2.3"), ("npm", "real", "2.0.1")]),
                 "web/yarn.lock": ('__metadata:\n  version: 8\n\n"a@npm:^1.0.0":\n  version: 1.0.2\n  resolution: "a@npm:1.0.2"\n\n"own@workspace:.":\n  version: 0.0.0-use.local\n  resolution: "own@workspace:."\n', [("npm", "a", "1.0.2")]),
                 "crlf/yarn.lock": ('a@^1.0.0:\r\n  version "1.2.3"\r\n  resolved "https://registry.yarnpkg.com/a/-/a-1.2.3.tgz#ab"\r\n', [("npm", "a", "1.2.3")]),
                 "two/pnpm-lock.yaml": ("---\npackages:\n\n  pnpm@12.0.0:\n    resolution: {}\n\n---\npackages:\n\n  a@1.0.0:\n    resolution: {}\n", [("npm", "pnpm", "12.0.0"), ("npm", "a", "1.0.0")]),
                 "pnpm-lock.yaml": ("lockfileVersion: '9.0'\nimporters:\n  .:\n    dependencies:\n      a:\n        version: 1.0.0\npackages:\n\n  '@s/a@1.0.0':\n    resolution: {integrity: x}\n\n  b@2.0.0(a@1.0.0):\n    resolution: {integrity: y}\nsnapshots:\n  c@3.0.0: {}\n", [("npm", "@s/a", "1.0.0"), ("npm", "b", "2.0.0")]),
                 "poetry.lock": ('[[package]]\nname = "A_b"\nversion = "1.0"\n[[package]]\nname = "c"\nversion = "2.0"\n[package.source]\ntype = "git"\nurl = "https://code.example/c.git"\n', [("pypi", "a-b", "1.0"), ("https://code.example/c.git", "c", "2.0")]),
                 "Pipfile.lock": ('{"_meta": {"sources": [{"name": "pypi", "url": "https://pypi.org/simple"}]}, "default": {"a": {"version": "==1.0", "index": "pypi"}}, "develop": {"b": {"version": "==2.0"}}}', [("pypi", "a", "1.0"), ("pypi", "b", "2.0")]),
                 "Cargo.lock": ('version = 3\n[[package]]\nname = "own"\nversion = "0.1.0"\n[[package]]\nname = "serde"\nversion = "1.0.200"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\n', [("crates", "serde", "1.0.200")]),
                 "old/package-lock.json": ('{"dependencies": {"a": {"version": "1.0.0", "dependencies": {"b": {"version": "2.0.0", "dev": true}}}}}', [("npm", "a", "1.0.0"), ("npm", "b", "2.0.0")])}
        for path, (text, wanted) in cases.items():
            with self.subTest(path=path):
                self.assertEqual([(need.registry, need.name, need.version) for need in legal_manifests.needs(legal_manifests.format_of(path), text)], wanted)

    def test_a_manifest_tells_a_pin_from_a_range(self):
        cases = {"package.json": ('{"dependencies": {"a": "^1.0.0"}, "overrides": {"b@^1": {".": "1.0.0", "c": "$a"}, "d": "npm:real@2.0.0"}, "resolutions": {"**/@s/e": "3.0.0"}}', {"a": "", "real": "2.0.0", "b": "1.0.0", "@s/e": "3.0.0"}),
                 "Cargo.toml": ('[dependencies]\na = "1.2.3"\nb = { version = "=1.0.0", package = "real" }\nc = { path = "../c" }\nd.workspace = true\n[target."cfg(unix)".dev-dependencies]\ne = "2"\n', {"a": "", "real": "1.0.0", "c": "", "e": ""}),
                 "pyproject.toml": ('[build-system]\nrequires = ["a>=1"]\n[tool.poetry.dependencies]\npython = "^3.12"\nb = "1.2.3"\nc = [{version = "^2.0", python = "<3.12"}]\n[dependency-groups]\ntest = ["d===3.0", {include-group = "x"}]\n', {"a": "", "b": "1.2.3", "c": "", "d": "3.0"}),
                 "a/pyproject.toml": ('[tool.flit.metadata]\nrequires = ["a==1.0"]\n[tool.flit.metadata.requires-extra]\nx = ["b==1.0"]\n[tool.rye]\ndev-dependencies = ["c==1.0"]\n[tool.pixi.dependencies]\nd = "1.*"\n[tool.pixi.feature.y.pypi-dependencies]\ne = "==1.0"\n', {"a": "1.0", "b": "1.0", "c": "1.0", "d": "", "e": "1.0"}),
                 "requirements/dev.txt": ("-r base.txt\na==1.0\nb==1.*\nc>=1,<2\n./wheels/d.whl\n", {"a": "1.0", "b": "", "c": "", "./wheels/d.whl": ""})}
        for path, (text, wanted) in cases.items():
            with self.subTest(path=path):
                self.assertEqual({need.name: need.version for need in legal_manifests.needs(legal_manifests.format_of(path), text)}, wanted)


    def test_a_range_lets_in_what_its_own_registry_lets_in(self):
        some, early = ["1.0.0", "1.10.0", "2.0.0", "2.5.0", "3.0.0"], ["1.0.0-alpha.2", "1.0.0-alpha.10"]
        cases = {("npm", "<=1"): "1.10.0", ("npm", "1 - 2"): "2.5.0", ("crates", "<=2"): "2.5.0", ("pypi", "<=2"): "2.0.0", ("npm", "^1.0.0-alpha.1"): "1.0.0-alpha.10"}
        self.assertEqual({(home, asked): legal_ranges.ends(early if "alpha" in asked else some, asked, home)[0] for home, asked in cases}, cases)
        self.assertEqual(legal_ranges.ends(["1.0a1", "1.0a1.dev2", "1.0.dev5"], ">=0.1", "pypi"), ("1.0a1", "1.0.dev5"))
        with self.assertRaises(ValueError):
            legal_ranges.ends(some, "^1" + " " * 3000, "npm")
        fits = {("npm", ">5.0.0-beta.3", "5.0.0-beta.25"): True, ("pypi", "!=1.0b1", "1.0"): True, ("npm", "^1.0.0", "1.0.0-" + "9" * 5000): True, ("npm", "^2.0.0", "1.0.38"): False, ("crates", "0.17.0", "0.18.0"): False}
        self.assertEqual({(home, asked, version): legal_ranges.lets_in(asked, version, home) for home, asked, version in fits}, fits)
        self.assertEqual([legal_ranges.ends(some, ">1", home)[1] for home in ("npm", "pypi")], ["2.0.0", "1.10.0"])


class TestFiles(LegalCase):
    def test_a_file_with_a_foreign_copyright_line_is_listed_and_one_of_the_project_is_not(self):
        self.commit({"prompt.sh": GPL_HEAD, "own.py": "# Copyright 2026 Own Holder. All of it.\n# Copyright (c) 2020-2026, Own Holder <own@example.org>\n"})
        self.assertEqual(self.rows(), {("copyright", "added", "prompt.sh", 1), ("licence text", "added", "prompt.sh", 2), ("copyright", "added", "own.py", 1)})

    def test_a_branch_cannot_make_a_foreign_holder_its_own(self):
        self.commit({"LICENSE": f"{LICENCE}Copyright (c) 2006 Foreign Writer\n", "prompt.sh": GPL_HEAD})
        self.assertLessEqual({("licence file", "changed", "LICENSE", 0), ("copyright", "added", "prompt.sh", 1)}, self.rows())

    def test_a_holder_the_project_only_quotes_stays_foreign(self):
        self.on_main({"LICENSE": f"{LICENCE}{'More words. ' * 60}\nCopyright (c) 2010 Quoted One\n", "THIRD-PARTY-NOTICES.txt": "Copyright (c) 2006 Foreign Writer\n", "NOTICE": "Own\nCopyright 2020 Own Company\nAll rights reserved.\nCopyright 2021 Second Own\n\nHolds software of others.\nCopyright 2010 Near One\n"})
        self.commit({"a.c": "/* Copyright (c) 2020 Quoted One */\n", "b.c": "/* Copyright 2010 Near One */\n", "prompt.sh": GPL_HEAD, "own.c": "/* Copyright (c) 2020 Own Holder */\n// Copyright 2021 Own Company\n// Copyright 2021 Second Own\n"})
        self.assertEqual({row[2] for row in self.rows()}, {"a.c", "b.c", "prompt.sh"})

    def test_a_copyright_line_counts_in_the_forms_people_write(self):
        forms = {"a.js": b"/* a library | (c) Other Foundation and contributors */", "b.go": b"// Copyright The Other Authors", "c.c": b"/* Copyright Jo Other, 2010 */",
                 "d.py": "# Copyright © 2006 Jo Other".encode("latin-1"), "e.js": b"// Copyright (c) 2020 O'Other Media", "f.sh": b"# SPDX-FileCopyrightText: Jo Other", "h.php": b"/**\n * @copyright Other GmbH\n */"}
        self.commit(forms | {"g.md": "# Copyright headers\n\n(c) the third case\n"})
        found = {row["path"]: row["detail"] for row in self.report()["rows"] if row["kind"] == "copyright"}
        self.assertEqual(found, {"a.js": "Other Foundation and contributors", "b.go": "The Other Authors", "c.c": "Jo Other, 2010", "d.py": "Jo Other", "e.js": "O'Other Media", "f.sh": "Jo Other", "h.php": "Other GmbH"})

    def test_a_licence_named_in_the_head_of_a_file_is_listed(self):
        heads = {"a.py": "# Author: Jo Other\n# License: BSD 3 clause\n", "b.js": "/** @license MIT */\n", "c.py": '__license__ = "MPL-2.0"\n', "d.c": "/* Released under the GNU GPL */\n", "e.c": "// Distributed under the ISC license.\n", "f.md": "Text of an encyclopedia, CC BY-SA 4.0.\n"}
        self.commit(heads | {"g.go": "// License: House Rules\n", "h.py": '"""A tool.\n\nLicense: MIT\n"""\n',
                             "none.py": "licence: str\nlicense = LICENSES[0]\nlicense: Optional[str] = None\n# the lock is released under load\n# distributed under the License is distributed\n# x\n# distributed under the\n# License is distributed on an AS IS BASIS\n", "i.py": '"""A tool.\n\nLicense: Elastic\n"""\n', "README.md": "License: Business Source License 1.1\n"})
        self.assertEqual({row["path"]: row["detail"] for row in self.report()["rows"] if row["kind"] == "licence text"}, {
            "a.py": "BSD 3 clause", "b.js": "MIT", "c.py": "MPL-2.0", "d.c": "Released under the GNU GPL", "e.c": "Distributed under the ISC", "f.md": "CC BY-SA", "g.go": "House Rules", "h.py": "MIT", "i.py": "Elastic", "README.md": "Business Source License 1.1"})

    def test_a_notice_that_a_change_takes_out_or_renames_is_listed(self):
        self.on_main({"prompt.sh": GPL_HEAD, "NOTICE": "Foreign Writer\n", "lib/OFL.txt": "SIL\n", "lib/MIT-LICENSE": "MIT, of the library\n"})
        self.git("mv", "lib/MIT-LICENSE", "lib/words.txt")
        self.commit({"prompt.sh": "foo() { :; }\n", "NOTICE": None, "lib/OFL.txt": None})
        self.assertEqual(self.rows(), {
            ("licence file", "deleted", "NOTICE", 0), ("licence file", "deleted", "lib/OFL.txt", 0), ("licence file", "moved", "lib/MIT-LICENSE", 0), ("copyright", "removed", "prompt.sh", 1), ("licence text", "removed", "prompt.sh", 2),
        })

    def test_a_note_of_the_origin_that_a_change_takes_out_is_listed(self):
        self.on_main({"a.py": "# Adapted from https://stackoverflow.com/a/1\n# https://github.com/x/y/blob/main/z.py\nrun()\n"})
        self.commit({"a.py": "run()\n"})
        self.assertEqual(self.rows(), {("source", "removed", "a.py", 1), ("source", "removed", "a.py", 2)})

    def test_a_deleted_file_that_credits_others_is_listed_whatever_its_common_name(self):
        names = ("THIRD-PARTY.md", "third_party.txt", "CREDITS.md", "docs/AUTHORS", "ATTRIBUTION.md", "Attributions.txt", "ACKNOWLEDGEMENTS")
        self.on_main(dict.fromkeys((*names, "authors.py", "about-authors.md", "web/authors.html"), "Foreign Writer\n"))
        self.commit(dict.fromkeys((*names, "authors.py", "about-authors.md", "web/authors.html")))
        self.assertEqual(self.rows(), {("licence file", "deleted", name, 0) for name in names})

    def test_a_changed_licence_field_and_a_new_host_in_a_manifest_are_named(self):
        self.on_main({"package.json": '{\n  "name": "x",\n  "license": "MIT"\n}\n'})
        self.commit({"package.json": '{\n  "name": "x",\n  "license": "GPL-3.0",\n  "registry": "https://elsewhere.org/npm"\n}\n'})
        self.assertEqual([(row["kind"], row["detail"]) for row in self.report()["rows"]], [("manifest", 'no new or raised packages; its licence field goes from "MIT" to "GPL-3.0"'), ("address", "the code holds elsewhere.org")])
        self.on_main({"package.json": '{"license": "MIT", "main": "a.js"}', "pyproject.toml": '[project]\nclassifiers = ["License :: OSI Approved :: MIT License"]\n', "a/package.json": '{"licenses": [{"type": "MIT"}, {"type": "ISC"}]}'})
        self.commit({"package.json": '{"license": "ISC", "main": "b.js"}', "pyproject.toml": '[project]\nclassifiers = ["License :: Other/Proprietary License"]\n', "a/package.json": '{"licenses": [{"type": "MIT"}, {"type": "GPL"}]}'})
        self.assertEqual({row["detail"].split("goes ")[-1] for row in self.report()["rows"]}, {'from "MIT" to "ISC"', 'from [{"type": "MIT"}, {"type": "ISC"}] to [{"type": "MIT"}, {"type": "GPL"}]', "from License :: OSI Approved :: MIT License to License :: Other/Proprietary License"})

    def test_a_new_web_font_is_listed_as_a_file_as_an_address_and_embedded(self):
        self.commit({"web/a.woff2": WOFF,
                     "web/a.css": "@import 'https://use.typekit.net/a.css';\n@font-face { src: url(data:font/woff2;base64,d09GMg) }\n",
                     "web/a.html": '<link href="https://fonts.googleapis.com/css2?family=Inter&key=s3cret" rel="stylesheet">\n<a href="https://elsewhere.org/">x</a>\n'})
        details = {(row["kind"], row["path"], row["detail"]) for row in self.report()["rows"]}
        self.assertEqual(details, {("font", "web/a.woff2", ""), ("address", "web/a.css", "loads use.typekit.net"), ("font", "web/a.css", "embedded font/woff2 45ef71f0"), ("address", "web/a.html", "loads fonts.googleapis.com"), ("address", "web/a.html", "links to elsewhere.org")})

    def test_a_foreign_host_is_seen_in_the_forms_code_writes_it(self):
        forms = {"a.js": "fetch(`https://api.one.org${path}`)\n", "b.py": "f'https://api.two.org:{port}/x'\n", "c.json": '{"font": "https:\\/\\/three.org\\/a"}\n',
                 "d.html": '<script src="https://four-ø.org/x.js"></script>\n<img srcset="/a.png 1x, //five.org/b.png 2x">\n', "e.js": "f(`//six.org/x.js`, `http://${host}:80/`)\n"}
        self.commit(forms)
        self.assertEqual({row["detail"].split()[-1] for row in self.report()["rows"]}, {"api.one.org", "api.two.org", "three.org", "four-ø.org", "five.org", "six.org"})

    def test_source_addresses_count_in_code_and_not_those_of_the_project_itself(self):
        self.git("remote", "add", "origin", "https://github.com/me/own.git")
        self.commit({"a.py": "# see https://github.com/me/own/issues/1\n# https://github.com/me/own-fork/x.py\n# Adapted from https://stackoverflow.com/a/1\nURL = f'https://{region}.tracker.io/v1'\n",
                     "notes.md": "Read https://github.com/x/y and ![badge](https://img.shields.io/x)\n", "CMakeLists.txt": "FetchContent_Declare(x GIT_REPOSITORY https://github.com/x/x.git)\n",
                     "more.md": "![logo][l], ![one] and [text][t]\n\n[l]: https://a.other.org/a.png\n[one]: https://b.other.org/b.png\n[t]: https://c.other.org/\n"})
        self.assertEqual(self.rows(), {("source", "added", "a.py", 2), ("source", "added", "a.py", 3), ("address", "added", "a.py", 4), ("address", "added", "notes.md", 1),
                                       ("source", "added", "CMakeLists.txt", 1), ("address", "added", "more.md", 3), ("address", "added", "more.md", 4)})

    def test_pictures_binaries_and_vendored_folders_are_listed(self):
        self.commit({"logo.png": b"\x89PNG", "logo.eps": "%!PS-Adobe-3.0\n", "a.pdf": "%PDF-1.4\n", "tool": b"\x7fELF\0", "web/vendor/jq/a.js": "a()\n", "web/vendor/jq/b.js": "b()\n", "x.min.js": "c()\n"})
        found = {(row["kind"], row["path"], row["detail"]) for row in self.report()["rows"]}
        self.assertEqual(found, {("picture", "logo.png", ""), ("picture", "logo.eps", ""), ("binary", "a.pdf", ""), ("binary", "tool", ""), ("vendored", "web/vendor/jq", "2 files"), ("vendored", "x.min.js", "")})


if __name__ == "__main__":
    unittest.main()
