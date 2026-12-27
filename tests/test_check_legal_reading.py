"""Forms of licences, versions and file parts that legal/scope.py of kvb-check-legal must see."""

from __future__ import annotations

import json
from unittest import TestCase, main

import test_check_legal as legal


class TestEarlierCommits(legal.LegalCase):
    def test_a_part_of_an_earlier_commit_is_listed_also_when_another_of_its_kind_stays(self):
        page = "@font-face { src: url(data:font/woff2;base64,%s) }\n"
        self.commit({"a.css": page % "AAAA", "a.woff2": legal.WOFF, "a.sh": legal.GPL_HEAD, "b.sh": legal.GPL_HEAD + "b\n", "old/c.sh": legal.GPL_HEAD + "c\n" * 9, "p.c": legal.GPL_HEAD + "".join(f"parse{n}\n" for n in range(9))})
        first = f"only in {self.git('rev-parse', 'HEAD')[:10]}"
        self.commit({"a.css": page % "BBBB", "a.woff2": legal.WOFF + b"2", "a.sh": None, "old/c.sh": None, "new/c.sh": legal.GPL_HEAD + "c\n" * 10, "p.c": None, "q.c": legal.GPL_HEAD + "".join(f"crypt{n}\n" for n in range(9))})
        self.assertEqual({row[:3] for row in self.rows() if row[1] == first}, {("font", first, "a.css"), ("font", first, "a.woff2"), ("copyright", first, "a.sh"), ("licence text", first, "a.sh"), ("copyright", first, "p.c"), ("licence text", first, "p.c")})


class TestVersionsAndSources(legal.LegalCase):
    lock, requires = legal.TestPackages.lock, legal.TestPackages.requires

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

    def test_a_word_that_stands_for_no_licence_is_not_read_and_every_stated_one_is_shown(self):
        self.server.held = {"/hidden/1.0.0": {"version": "1.0.0", "license": "UNKNOWN", "licenses": [{}]}, "/two/1.0.0": {"version": "1.0.0", "license": "MIT", "licenses": [{"type": "AGPL-3.0"}, {"name": "ISC"}]}}
        found = self.requires(hidden="1.0.0", two="1.0.0")
        self.assertEqual({name: (row["licence"], bool(row["not_read"])) for name, row in found.items()}, {"hidden": ("", True), "two": ("MIT, AGPL-3.0, ISC", False)})

    def test_another_index_beside_the_public_one_counts_in_requirements_and_pipfile_lock(self):
        other = "https://packages.example/simple"
        cases = {"requirements.in": f"--index-url https://pypi.org/simple --extra-index-url {other}\nd==1.0\n",
                 "Pipfile.lock": json.dumps({"_meta": {"sources": [{"name": "corp", "url": other}]}, "default": {"d": {"version": "==1.0"}}})}
        for path, text in cases.items():
            with self.subTest(path=path):
                self.assertEqual([need.registry for need in legal.scope.manifests.needs(legal.scope.manifests.format_of(path), text)], [other])

    def test_the_index_of_one_install_counts_for_its_files_and_for_no_other(self):
        other = "https://packages.example/simple"
        self.commit({"requirements.txt": f"-i {other}\n-r lists/more.list\n", "lists/more.list": "b==2.0\n",
                     "pyproject.toml": '[tool.setuptools.dynamic]\ndependencies = { file = ["deps.txt"] }\n', "deps.txt": "b==2.0\n",
                     "requirements-dev.txt": "-r lists/more.list  # --index-url was here\nc==1.0\n", "odd/pyproject.toml": "[tool.setuptools.dynamic]\ndependencies = { file = 5 }\n"})
        self.assertEqual({(row["name"], row["registry"], row["where"][0][0]) for row in self.report()["packages"]}, {("b", other, "lists/more.list"), ("b", "pypi", "deps.txt"), ("c", "pypi", "requirements-dev.txt")})

    def test_a_settings_file_names_a_registry_in_quotes_in_a_list_or_with_a_broken_address(self):
        other = "https://packages.example/index"
        self.on_main({"docs/.npmrc": "registry=https://[your-registry]/\n", "old/.yarnrc": f'"@old:registry" "{other}"\n', "old/package.json": "{}",
                      "py/uv.toml": f'index-url = "https://pypi.org/simple"\nextra-index-url = ["https://pypi.org/simple", "{other}"]\n'})
        self.commit({"old/package.json": '{"dependencies": {"@old/h": "1.0.0"}}', "py/requirements.txt": "f==1.0\n"})
        self.assertEqual({name: row["registry"] for name, row in self.packages().items()}, {"@old/h": other, "f": other})

    def test_a_pyproject_nested_too_deeply_says_so(self):
        self.commit({"pyproject.toml": f"a = {'[' * 5000}{']' * 5000}\n"})
        self.assertEqual([bool(row["unread"]) for row in self.report()["rows"]], [True])


class TestForms(TestCase):
    def test_flit_rye_and_pixi_name_their_packages(self):
        text = '[tool.flit.metadata]\nrequires = ["a==1.0"]\n[tool.flit.metadata.requires-extra]\nx = ["b==1.0"]\n[tool.rye]\ndev-dependencies = ["c==1.0"]\n[tool.pixi.dependencies]\nd = "1.*"\n[tool.pixi.feature.y.pypi-dependencies]\ne = "==1.0"\n'
        found = {need.name: need.version for need in legal.scope.manifests.needs(legal.scope.manifests.format_of("pyproject.toml"), text)}
        self.assertEqual(found, {"a": "1.0", "b": "1.0", "c": "1.0", "d": "", "e": "1.0"})

    def test_a_range_lets_in_what_its_own_registry_lets_in(self):
        some, early = ["1.0.0", "1.10.0", "2.0.0", "2.5.0", "3.0.0"], ["1.0.0-alpha.2", "1.0.0-alpha.10"]
        cases = {("npm", "<=1"): "1.10.0", ("npm", "1 - 2"): "2.5.0", ("crates", "<=2"): "2.5.0", ("pypi", "<=2"): "2.0.0", ("npm", "^1.0.0-alpha.1"): "1.0.0-alpha.10"}
        self.assertEqual({(home, asked): legal.scope.ranges.ends(early if "alpha" in asked else some, asked, home)[0] for home, asked in cases}, cases)
        self.assertEqual(legal.scope.ranges.ends(["1.0a1", "1.0a1.dev2", "1.0.dev5"], ">=0.1", "pypi"), ("1.0a1", "1.0.dev5"))
        with self.assertRaises(ValueError):
            legal.scope.ranges.ends(some, "^1" + " " * 3000, "npm")
        fits = {("npm", ">5.0.0-beta.3", "5.0.0-beta.25"): True, ("pypi", "!=1.0b1", "1.0"): True, ("npm", "^1.0.0", "1.0.0-" + "9" * 5000): True, ("npm", "^2.0.0", "1.0.38"): False, ("crates", "0.17.0", "0.18.0"): False}
        self.assertEqual({(home, asked, version): legal.scope.ranges.lets_in(asked, version, home) for home, asked, version in fits}, fits)
        self.assertEqual([legal.scope.ranges.ends(some, ">1", home)[1] for home in ("npm", "pypi")], ["2.0.0", "1.10.0"])


class TestNotes(legal.LegalCase):
    def test_a_holder_below_other_words_of_a_notice_stays_foreign(self):
        self.on_main({"LICENSE": legal.LICENCE, "NOTICE": "Own\nCopyright 2020 Own Company\nAll rights reserved.\nCopyright 2021 Second Own\n\nHolds software of others.\nCopyright 2010 Near One\n"})  # nocheck: legal.foreign-copyright -- invented holders in a throwaway repository of this test
        self.commit({"b.c": "/* Copyright 2010 Near One */\n", "own.c": "// Copyright 2021 Own Company\n// Copyright 2021 Second Own\n", "h.php": "/**\n * @copyright Other GmbH\n */\n"})  # nocheck: legal.foreign-copyright -- invented holders in a throwaway repository of this test
        self.assertEqual({row[2] for row in self.rows()}, {"b.c", "h.php"})

    def test_a_licence_named_in_the_head_of_a_file_is_listed(self):
        heads = {"a.py": "# Author: Jo Other\n# License: BSD 3 clause\n", "b.js": "/** @license MIT */\n", "c.py": '__license__ = "MPL-2.0"\n', "d.c": "/* Released under the GNU GPL */\n", "e.c": "// Distributed under the ISC license.\n", "f.md": "Text of an encyclopedia, CC BY-SA 4.0.\n"}
        self.commit(heads | {"g.go": "// License: House Rules\n", "h.py": '"""A tool.\n\nLicense: MIT\n"""\n',
                             "none.py": "licence: str\nlicense = LICENSES[0]\nlicense: Optional[str] = None\n# the lock is released under load\n# distributed under the License is distributed\n# x\n# distributed under the\n# License is distributed on an AS IS BASIS\n", "i.py": '"""A tool.\n\nLicense: Elastic\n"""\n', "README.md": "License: Business Source License 1.1\n"})
        self.assertEqual({row["path"]: row["detail"] for row in self.report()["rows"] if row["kind"] == "licence text"}, {
            "a.py": "BSD 3 clause", "b.js": "MIT", "c.py": "MPL-2.0", "d.c": "Released under the GNU GPL", "e.c": "Distributed under the ISC", "f.md": "CC BY-SA", "g.go": "House Rules", "h.py": "MIT", "i.py": "Elastic", "README.md": "Business Source License 1.1"})

    def test_a_note_of_the_origin_that_a_change_takes_out_is_listed(self):
        self.on_main({"a.py": "# Adapted from https://stackoverflow.com/a/1\n# https://github.com/x/y/blob/main/z.py\nrun()\n"})
        self.commit({"a.py": "run()\n"})
        self.assertEqual(self.rows(), {("source", "removed", "a.py", 1), ("source", "removed", "a.py", 2)})

    def test_a_deleted_file_that_credits_others_is_listed_whatever_its_common_name(self):
        names = ("THIRD-PARTY.md", "third_party.txt", "CREDITS.md", "docs/AUTHORS", "ATTRIBUTION.md", "Attributions.txt", "ACKNOWLEDGEMENTS")
        others = ("authors.py", "about-authors.md", "web/authors.html")
        self.on_main(dict.fromkeys((*names, *others), "Foreign Writer\n"))
        self.commit(dict.fromkeys((*names, *others)))
        self.assertEqual(self.rows(), {("licence file", "deleted", name, 0) for name in names})

    def test_a_changed_licence_field_is_named_in_every_form_of_a_manifest(self):
        self.on_main({"package.json": '{"license": "MIT", "main": "a.js"}', "pyproject.toml": '[project]\nclassifiers = ["License :: OSI Approved :: MIT License"]\n', "a/package.json": '{"licenses": [{"type": "MIT"}, {"type": "ISC"}]}'})
        self.commit({"package.json": '{"license": "ISC", "main": "b.js"}', "pyproject.toml": '[project]\nclassifiers = ["License :: Other/Proprietary License"]\n', "a/package.json": '{"licenses": [{"type": "MIT"}, {"type": "GPL"}]}'})
        self.assertEqual({row["detail"].split("goes ")[-1] for row in self.report()["rows"]}, {'from "MIT" to "ISC"', 'from [{"type": "MIT"}, {"type": "ISC"}] to [{"type": "MIT"}, {"type": "GPL"}]', "from License :: OSI Approved :: MIT License to License :: Other/Proprietary License"})

    def test_pictures_of_a_document_and_code_in_a_text_file_are_told_apart(self):
        self.commit({"logo.eps": "%!PS-Adobe-3.0\n", "CMakeLists.txt": "FetchContent_Declare(x GIT_REPOSITORY https://github.com/x/x.git)\n",
                     "more.md": "![logo][l], ![one] and [text][t]\n\n[l]: https://a.other.org/a.png\n[one]: https://b.other.org/b.png\n[t]: https://c.other.org/\n"})
        self.assertEqual(self.rows(), {("picture", "added", "logo.eps", 0), ("source", "added", "CMakeLists.txt", 1), ("address", "added", "more.md", 3), ("address", "added", "more.md", 4)})


if __name__ == "__main__":
    main()
