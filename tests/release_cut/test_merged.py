from __future__ import annotations

import re
import unittest

from release_cut.fixture import CUT, load

MESSAGE = "# Fixed\n\n- App: `%build` shows 100 %\n- none"
RELEASE = ("1.1.0", "1.0.0", MESSAGE)
SPEC_STANZA = "* Sun Dec 27 2026 A B <a@b> - 1.1.0-1\n- ### Fixed\n\n- - App: *%build* shows 100 %\n- - none\n\n"
DEBIAN_STANZA = "app (1.1.0-1) unstable; urgency=medium\n\n  ### Fixed\n\n  - App: *%build* shows 100 %\n  - none\n\n -- A B <a@b>  Sun, 27 Dec 2026 18:48:25 +0000\n\n"
MARKDOWN_ENTRY = "## [1.1.0] - 2026-12-27\n\n### Fixed\n\n- App: *%build* shows 100 %\n- none\n\n"
DYNAMIC = '[project]\nname = "app"\ndynamic = ["version"]\n[tool.setuptools.dynamic]\nversion = {attr = "app.__version__"}\n'
WRITTEN = (
    ("pyproject.toml", '[project]\nversion = "1.0.0"\n[tool.x]\nversion = "1.0.0"\n', '[project]\nversion = "1.1.0"\n[tool.x]\nversion = "1.0.0"\n'),
    ("pyproject.toml", '[project]\nversion = "1.0.0"\n\n[tool.y]\n', '[project]\nversion = "1.1.0"\n[tool.y]\n'),
    ("pyproject.toml", '[project]\nversion = "1.0.0"\n', '[project]\nversion = "1.1.0"'),
    ("Cargo.toml", '[package]\nname = "app"\nversion = "1.0.0" # c\n[dependencies.x]\nversion = "0.3"\n', '[package]\nname = "app"\nversion = "1.1.0" # c\n[dependencies.x]\nversion = "0.3"\n'),
    ("Cargo.lock", '[[package]]\nname = "app"\nversion = "1.0.0"\n\n[[package]]\nname = "x"\nversion = "1.0.0"\n', '[[package]]\nname = "app"\nversion = "1.1.0"\n\n[[package]]\nname = "x"\nversion = "1.0.0"\n'),
    ("flake.nix", '{ version = "1.0.0"; x = { pname = "x"; version = "0.3"; }; }\n', '{ version = "1.1.0"; x = { pname = "x"; version = "0.3"; }; }\n'),
    ("PKGBUILD", "pkgver='1.0.0' # n\npkgrel='2'\ndepends=(x)\n", "pkgver=1.1.0\npkgrel=1\ndepends=(x)\n"),
    ("src/app/__init__.py", "__version__ = '1.0.0'\nNAME = 'app'\n", "__version__ = '1.1.0'\nNAME = 'app'\n"),
    ("app.spec", "Version: 1.0.0\nRelease: 3%{?dist} \n\n%changelog\n* old\n", f"Version: 1.1.0\nRelease: 1%{{?dist}}\n\n%changelog\n{SPEC_STANZA}* old\n"),
    ("app.spec", "Version: 1.0.0\nRelease: %autorelease\n\n%build\nmake\n", f"Version: 1.1.0\nRelease: 1\n\n%build\nmake\n\n%changelog\n{SPEC_STANZA}"),
    ("debian/changelog", "app (1.0.0-1) unstable; urgency=medium\n", f"{DEBIAN_STANZA}app (1.0.0-1) unstable; urgency=medium\n"),
    ("CHANGELOG.md", "# Changelog\n\n## [1.0.0] - 2026-01-01\n\n- old\n", f"# Changelog\n\n{MARKDOWN_ENTRY}## [1.0.0] - 2026-01-01\n\n- old\n"),
    ("CHANGELOG.md", "", f"# Changelog\n\n{MARKDOWN_ENTRY}"),
)
FORGED = (
    ("PKGBUILD", "depends=(x)\n", "depends=(x)\n%changelog\ntouch /tmp/x\n"), ("PKGBUILD", "pkgver=1.1.0", 'pkgver="1.1.0'), ("PKGBUILD", "pkgver=1.1.0\n", "pkgver=1.1.0\r"),
    ("PKGBUILD", "pkgrel=1", "pkgrel=1 # note"), ("app.spec", "%changelog\n", "%changelogx\n"), ("app.spec", "%changelog\n", "%changelog\ntouch /tmp/x\n"),
    ("app.spec", "- - none\n", "- - none\n%post\ntouch /tmp/x\n"), ("app.spec", "- - App: *%build* shows 100 %\n", "%build\n- - shows 100 %\n"),
    ("app.spec", "shows 100 %\n", "shows 100 %(touch /tmp/x)\n"), ("app.spec", "100 %\n- - none", "100 %- none"), ("app.spec", "A B <", "%(touch /tmp/x) <"), ("app.spec", "- 1.1.0-1", "- 1.2.0-1"),
    ("app.spec", "* old\n", "* older\n"), ("debian/changelog", "(1.1.0-1)", "(9.1.0-1)"), ("debian/changelog", "(1.0.0-1)", "(0.9.0-1)"), ("debian/changelog", "  - none", "  - more"),
    ("Cargo.lock", 'name = "x"\nversion = "1.0.0"', 'name = "x"\nversion = "1.1.0"'), ("flake.nix", '"0.3"', '"1.1.0"'), ("flake.nix", 'pname = "x"', 'pname = "y"'),
    ("pyproject.toml", '[tool.x]\nversion = "1.0.0"', '[tool.x]\nversion = "1.1.0"'), ("pyproject.toml", "\n[tool.x]", "[tool.x]"), ("Cargo.toml", '"0.3"', '"1.1.0"'), ("src/app/__init__.py", "'app'", "'1.1.0'"),
    ("CHANGELOG.md", "- old", "- older"), ("CHANGELOG.md", "2026-12-27", "today"), ("CHANGELOG.md", "- none", "# none\n- none"),
)


class TestMerged(unittest.TestCase):
    def setUp(self):
        self.module = load(CUT)

    def written(self, name: str, was: str, now: bytes, message: str) -> bool:
        attested = {"Cargo.toml": '[package]\nname = "app"\nversion = "1.0.0"\n', "pyproject.toml": DYNAMIC}
        return self.module.as_written(name, (was.encode(), now), (*RELEASE[:2], message), attested.get)

    def test_what_pkgmgr_writes_is_the_release_with_either_line_end(self):
        for name, was, now in WRITTEN:
            with self.subTest(name=name, was=was):
                self.assertTrue(self.written(name, was, now.encode(), MESSAGE))
                if was:
                    self.assertTrue(self.written(name, was.replace("\n", "\r\n"), now.replace("\n", "\r\n").encode(), MESSAGE))
                    self.assertFalse(self.written(name, was, now.replace("\n", "\r\n").encode(), MESSAGE))

    def test_anything_beside_it_is_not(self):
        for name, part, other in FORGED:
            for was, now in ((was, now) for written, was, now in WRITTEN if written == name and part in now):
                with self.subTest(name=name, other=other):
                    self.assertFalse(self.written(name, was, now.replace(part, other, 1).encode(), MESSAGE))
        self.assertEqual([part for name, part, _ in FORGED if not any(written == name and part in now for written, _, now in WRITTEN)], [])

    def test_the_entry_holds_the_message_of_the_row(self):
        for name, was, now in WRITTEN:
            with self.subTest(name=name, was=was):
                logged = bool(re.search(r"spec$|changelog", name, re.IGNORECASE))
                self.assertEqual(self.written(name, was, now.encode(), f"{MESSAGE}\n- more"), not logged)

    def test_a_first_release_may_raise_any_version_of_the_flake(self):
        text = '{{ version = "{0}"; }}\n'
        for last, expected in ((None, True), ("1.0.0", False)):
            with self.subTest(last=last):
                self.assertEqual(self.module.as_written("flake.nix", (text.format("0.0.1").encode(), text.format("1.1.0").encode()), ("1.1.0", last, MESSAGE), {}.get), expected)


if __name__ == "__main__":
    unittest.main()
