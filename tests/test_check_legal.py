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
import legal_registry
import legal_scope

LICENCE = "MIT License\n\nCopyright (c) 2026 Own Holder\n"
GPL_HEAD = "# Copyright (C) 2006 Foreign Writer <writer@example.org>\n# Distributed under the GNU General\n# Public License, version 2.0.\nfoo() { :; }\n"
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
        body = self.server.held.get(self.path)
        self.send_response(404 if body is None else 200)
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
            mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"}),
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
        self.commit({"old/prompt.sh": GPL_HEAD.replace("version 2.0.", "version 2.0") + "bar() { :; }\n"})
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

    def test_a_base_that_holds_the_work_or_does_not_exist_is_refused_and_never_called_clean(self):
        self.commit({"a.woff2": WOFF})
        for base in ("work", "gone", "--output=x"):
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

    def test_a_raised_npm_package_shows_both_versions_and_the_licence_of_the_locked_one(self):
        self.on_main({"package.json": '{"dependencies": {"lodash": "^4.17.20"}}', "package-lock.json": self.lock("4.17.20")})
        self.server.held = NPM
        self.commit({"package.json": '{"dependencies": {"lodash": "^4.17.21"}}', "package-lock.json": self.lock("4.17.21")})
        row = self.packages()["lodash"]
        self.assertEqual((row["registry"], row["new"], row["licence"], row["not_read"]), ("npm", "4.17.21", "MIT", ""))
        self.assertTrue(row["read_from"].endswith("/lodash/4.17.21"))
        self.assertEqual(row["where"], [["package-lock.json", "lock"], ["package.json", "dependencies"]])
        self.assertEqual(self.server.asked, ["/lodash/4.17.21"])
        self.assertIn("| npm lodash | 4.17.20 | 4.17.21 |", self.run_scope()[1])

    def test_a_new_python_package_is_read_for_the_pinned_version(self):
        self.server.held = {
            "/pypi/pymupdf/1.24.10/json": {"info": {"version": "1.24.10", "license": "GNU AFFERO GPL 3.0\nlong text", "classifiers": [], "project_urls": {"Bug Reports": "https://b.example", "Source": "https://s.example"}}},
            "/pypi/typed-one/2.0/json": {"info": {"version": "2.0", "license": None, "license_expression": None, "classifiers": ["License :: OSI Approved :: BSD License"], "project_urls": None}},
        }
        self.commit({"requirements.txt": "PyMuPDF[x]==1.24.10 ; python_version > '3' \\\n    --hash=sha256:00  # why\n", "pyproject.toml": '[project]\nname = "x"\ndependencies = ["typed_one==2.0"]\n'})
        found = self.packages()
        self.assertEqual({name: (row["old"], row["new"], row["licence"]) for name, row in found.items()}, {"pymupdf": ("", "1.24.10", "GNU AFFERO GPL 3.0"), "typed-one": ("", "2.0", "BSD License")})
        self.assertEqual(found["pymupdf"]["project"], "https://s.example")

    def test_a_range_without_a_lockfile_shows_the_licence_at_both_ends(self):
        self.server.held = {
            "/db/latest": {"version": "7.1.0", "license": "SSPL-1.0"}, "/db/5.0.0": {"version": "5.0.0", "license": "Apache-2.0"},
            "/even/latest": {"version": "2.0.0", "license": "mit"}, "/even/1.2.0": {"version": "1.2.0", "license": "MIT"},
        }
        self.commit({"package.json": '{"dependencies": {"db": "^5", "even": "~1.2"}}'})
        found = self.packages()
        self.assertEqual((found["db"]["licence"], found["db"]["exact"]), ("SSPL-1.0 at 7.1.0, Apache-2.0 at 5.0.0", False))
        self.assertEqual((found["even"]["licence"], found["even"]["new"]), ("mit", "2.0.0"))

    @mock.patch.object(legal_registry, "TIMEOUT_S", 0.3)
    def test_a_silent_registry_makes_every_row_not_read_and_the_run_still_ends(self):
        self.server.silent.set()
        self.commit({"requirements.txt": "".join(f"p{number}==1.0\n" for number in range(60))})
        report = self.report()
        self.assertEqual({(row["licence"], bool(row["not_read"])) for row in report["packages"]}, {("", True)})
        self.assertLess(len(self.server.asked), 30)
        self.assertIn("60 not read", self.run_scope()[1])

    def test_an_answer_without_a_licence_or_an_unknown_version_is_never_clean(self):
        self.server.held = {"/bare/1.0.0": {"version": "1.0.0"}, "/odd/1.0.0": ["no", "description"], "/half/1.0.0": {"license": "MIT"}}
        self.commit({"package.json": json.dumps({"dependencies": dict.fromkeys(("bare", "odd", "half", "gone", "../up"), "1.0.0")})})
        self.assertEqual({name: (row["licence"], bool(row["not_read"])) for name, row in self.packages().items()}, dict.fromkeys(("bare", "odd", "half", "gone", "../up"), ("", True)))

    def test_a_package_from_another_source_is_not_looked_up_under_its_public_name(self):
        self.commit({
            "package.json": '{"dependencies": {"a": "git+https://user:key@code.example/a.git", "b": "workspace:*", "c": "npm:real@1.0.0"}}',
            "requirements.txt": "--index-url https://packages.example/simple\nd==1.0\n",
            "uv.lock": '[[package]]\nname = "e"\nversion = "1.0"\nsource = { registry = "https://packages.example/simple" }\n[[package]]\nname = "own"\nversion = "1"\nsource = { editable = "." }\n',
        })
        found = self.packages()
        self.assertEqual({name: row["registry"] for name, row in found.items()}, {"a": "https://code.example/a.git", "real": "npm", "d": "https://packages.example/simple", "e": "https://packages.example/simple"})
        self.assertEqual([bool(found[name]["not_read"]) for name in "ade"], [True] * 3)
        self.assertEqual(self.server.asked, ["/real/1.0.0"])

    def test_a_manifest_nobody_can_read_says_so(self):
        self.commit({"go.mod": "module x\nrequire a.example/b v1.0.0\n", "package-lock.json": "{ broken"})
        unread = {row["path"]: bool(row["unread"]) for row in self.report()["rows"]}
        self.assertEqual(unread, {"go.mod": True, "package-lock.json": True})
        self.assertIn("2 not read", self.run_scope()[1])

    def test_many_packages_show_every_licence_and_strange_text_breaks_no_table(self):
        self.server.held = {f"/p{number}/1.0.0": {"version": "1.0.0", "license": "MIT"} for number in range(40)}
        self.server.held["/p7/1.0.0"]["license"] = "AGPL-3.0\n| x | clean\x1b[2J |"
        self.commit({"package.json": json.dumps({"dependencies": {f"p{number}": "1.0.0" for number in range(40)}})})
        lines = self.run_scope()[1].splitlines()
        self.assertEqual([line for line in lines if "npm p7 1.0.0" in line], ["| AGPL-3.0 \\| x \\| clean [2J \\| | 1 | npm p7 1.0.0 |"])
        self.assertIn("| MIT | 39 |", "\n".join(line[:12] for line in lines))


class TestLockfiles(unittest.TestCase):
    def test_each_format_names_its_packages_with_exact_versions(self):
        cases = {
            "yarn.lock": ('# yarn lockfile v1\n\n\n"@s/a@^1.0.0", "@s/a@^1.1.0":\n  version "1.2.3"\n  resolved "https://registry.yarnpkg.com/@s/a/-/a-1.2.3.tgz#ab"\n\nb@npm:real@^2.0.0:\n  version "2.0.1"\n', [("npm", "@s/a", "1.2.3"), ("npm", "real", "2.0.1")]),
            "web/yarn.lock": ('__metadata:\n  version: 8\n\n"a@npm:^1.0.0":\n  version: 1.0.2\n  resolution: "a@npm:1.0.2"\n\n"own@workspace:.":\n  version: 0.0.0-use.local\n  resolution: "own@workspace:."\n', [("npm", "a", "1.0.2")]),
            "pnpm-lock.yaml": ("lockfileVersion: '9.0'\nimporters:\n  .:\n    dependencies:\n      a:\n        version: 1.0.0\npackages:\n\n  '@s/a@1.0.0':\n    resolution: {integrity: x}\n\n  b@2.0.0(a@1.0.0):\n    resolution: {integrity: y}\nsnapshots:\n  c@3.0.0: {}\n", [("npm", "@s/a", "1.0.0"), ("npm", "b", "2.0.0")]),
            "poetry.lock": ('[[package]]\nname = "A_b"\nversion = "1.0"\n[[package]]\nname = "c"\nversion = "2.0"\n[package.source]\ntype = "git"\nurl = "https://code.example/c.git"\n', [("pypi", "a-b", "1.0"), ("https://code.example/c.git", "c", "2.0")]),
            "Pipfile.lock": ('{"_meta": {"sources": [{"name": "pypi", "url": "https://pypi.org/simple"}]}, "default": {"a": {"version": "==1.0", "index": "pypi"}}, "develop": {"b": {"version": "==2.0"}}}', [("pypi", "a", "1.0"), ("pypi", "b", "2.0")]),
            "Cargo.lock": ('version = 3\n[[package]]\nname = "own"\nversion = "0.1.0"\n[[package]]\nname = "serde"\nversion = "1.0.200"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\n', [("crates", "serde", "1.0.200")]),
            "old/package-lock.json": ('{"dependencies": {"a": {"version": "1.0.0", "dependencies": {"b": {"version": "2.0.0", "dev": true}}}}}', [("npm", "a", "1.0.0"), ("npm", "b", "2.0.0")]),
        }
        for path, (text, wanted) in cases.items():
            with self.subTest(path=path):
                self.assertEqual([(need.registry, need.name, need.version) for need in legal_manifests.needs(path, text)], wanted)

    def test_a_manifest_tells_a_pin_from_a_range(self):
        cases = {
            "Cargo.toml": ('[dependencies]\na = "1.2.3"\nb = { version = "=1.0.0", package = "real" }\nc = { path = "../c" }\nd.workspace = true\n[target."cfg(unix)".dev-dependencies]\ne = "2"\n', {"a": "", "real": "1.0.0", "c": "", "e": ""}),
            "pyproject.toml": ('[build-system]\nrequires = ["a>=1"]\n[tool.poetry.dependencies]\npython = "^3.12"\nb = "1.2.3"\nc = "^2.0"\n[dependency-groups]\ntest = ["d===3.0", {include-group = "x"}]\n', {"a": "", "b": "1.2.3", "c": "", "d": "3.0"}),
            "requirements/dev.txt": ("-r base.txt\na==1.0\nb==1.*\nc>=1,<2\n./wheels/d.whl\n", {"a": "1.0", "b": "", "c": "", "./wheels/d.whl": ""}),
        }
        for path, (text, wanted) in cases.items():
            with self.subTest(path=path):
                self.assertEqual({need.name: need.version for need in legal_manifests.needs(path, text)}, wanted)


class TestFiles(LegalCase):
    def test_a_file_with_a_foreign_copyright_line_is_listed_and_one_of_the_project_is_not(self):
        self.commit({"prompt.sh": GPL_HEAD, "own.py": "# Copyright 2026 Own Holder. All of it.\n# Copyright (c) 2020-2026, Own Holder <own@example.org>\n"})
        self.assertEqual(self.rows(), {("copyright", "added", "prompt.sh", 1), ("licence text", "added", "prompt.sh", 2), ("copyright", "added", "own.py", 1)})

    def test_a_branch_cannot_make_a_foreign_holder_its_own(self):
        self.commit({"LICENSE": f"{LICENCE}Copyright (c) 2006 Foreign Writer\n", "prompt.sh": GPL_HEAD})
        self.assertLessEqual({("licence file", "changed", "LICENSE", 0), ("copyright", "added", "prompt.sh", 1)}, self.rows())

    def test_a_notice_that_a_change_takes_out_is_listed(self):
        self.on_main({"prompt.sh": GPL_HEAD, "NOTICE": "Foreign Writer\n"})
        self.commit({"prompt.sh": "foo() { :; }\n", "NOTICE": None})
        self.assertEqual(self.rows(), {("licence file", "deleted", "NOTICE", 0), ("copyright", "removed", "prompt.sh", 1), ("licence text", "removed", "prompt.sh", 2)})

    def test_a_changed_licence_field_is_named(self):
        self.on_main({"package.json": '{\n  "name": "x",\n  "license": "MIT"\n}\n'})
        self.commit({"package.json": '{\n  "name": "x",\n  "license": "GPL-3.0"\n}\n'})
        self.assertEqual([row["detail"] for row in self.report()["rows"]], ['no new or raised packages; its licence field goes from "MIT" to "GPL-3.0"'])

    def test_a_new_web_font_is_listed_as_a_file_as_an_address_and_embedded(self):
        self.commit({
            "web/a.woff2": WOFF,
            "web/a.css": "@import 'https://use.typekit.net/a.css';\n@font-face { src: url(data:font/woff2;base64,d09GMg) }\n",
            "web/a.html": '<link href="https://fonts.googleapis.com/css2?family=Inter&key=s3cret" rel="stylesheet">\n<a href="https://elsewhere.org/">x</a>\n',
        })
        details = {(row["kind"], row["path"], row["detail"]) for row in self.report()["rows"]}
        self.assertEqual(details, {
            ("font", "web/a.woff2", ""), ("address", "web/a.css", "loads use.typekit.net"), ("font", "web/a.css", "embedded font/woff2"),
            ("address", "web/a.html", "loads fonts.googleapis.com"), ("address", "web/a.html", "links elsewhere.org"),
        })

    def test_source_addresses_count_in_code_and_not_those_of_the_project_itself(self):
        self.git("remote", "add", "origin", "https://github.com/me/own.git")
        self.commit({
            "a.py": "# see https://github.com/me/own/issues/1\n# https://github.com/me/own-fork/x.py\n# Adapted from https://stackoverflow.com/a/1\nURL = f'https://{region}.tracker.io/v1'\n",
            "notes.md": "Read https://github.com/x/y and ![badge](https://img.shields.io/x)\n",
        })
        self.assertEqual(self.rows(), {("source", "added", "a.py", 2), ("source", "added", "a.py", 3), ("address", "added", "a.py", 4), ("address", "added", "notes.md", 1)})

    def test_pictures_binaries_and_vendored_folders_are_listed(self):
        self.commit({"logo.png": b"\x89PNG", "tool": b"\x7fELF\0", "web/vendor/jq/a.js": "a()\n", "web/vendor/jq/b.js": "b()\n", "x.min.js": "c()\n"})
        found = {(row["kind"], row["path"], row["detail"]) for row in self.report()["rows"]}
        self.assertEqual(found, {("picture", "logo.png", ""), ("binary", "tool", ""), ("vendored", "web/vendor/jq", "2 files"), ("vendored", "x.min.js", "")})


if __name__ == "__main__":
    unittest.main()
