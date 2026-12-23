"""Exercise the scans of kvb-code-clean on files git calls binary."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest

from code_clean_cloud_support import (
    CLEAN,
    COMMENT,
    COMMENTS,
    DEFAULT,
    DEFAULTS,
    MODES,
    PRINCIPLES,
    CloudCase,
)

FEW_ARGUMENTS = ("/bin/sh", "-c", 'ulimit -S -s 512 && exec "$@"', "sh")


class TestBinary(CloudCase):
    def test_a_huge_binary_is_named_and_the_rest_is_read(self):
        dump, huge, small = self.repo / "dump.js", bytes(17 * 1024**2), b"\0"
        self._write({"cart.py": COMMENT})
        for staged, on_disk in ((huge, huge), (huge, small), (small, huge)):
            dump.write_bytes(staged)
            self._git("add", ".")
            dump.write_bytes(on_disk)
            for mode, read in zip(MODES, (on_disk, staged, on_disk), strict=True):
                with self.subTest(mode=mode, staged=len(staged), on_disk=len(on_disk)):
                    done = self._run(COMMENTS, *mode)
                    self.assertEqual(done.stdout.split("\t")[0], "cart.py:2")
                    self.assertEqual("dump.js" in done.stderr, read is huge)

    def test_a_huge_binary_that_shrinks_or_moves_is_not_read_either(self):
        (self.up / "dump.js").write_bytes(bytes(17 * 1024**2))
        self._commit({"cart.py": "x = 1\n"}, cwd=self.up)
        self._git("fetch", "-q")
        dump = self.repo / "dump.js"
        changes = {
            "moved.js": lambda: self._git("mv", "dump.js", "moved.js"),
            "dump.js": lambda: dump.write_text("// now\n", encoding="utf-8"),
            "": lambda: self._git("rm", "-q", "dump.js"),
        }
        for named, change in changes.items():
            self._git("reset", "-q", "--hard", "origin/main")
            change()
            self._git("add", ".")
            for mode in MODES:
                with self.subTest(mode=mode, named=named):
                    done = self._run(COMMENTS, *mode)
                    self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (0, "", 1 if named else 0))
                    self.assertIn(named, done.stderr)

    def test_a_binary_no_script_reads_needs_no_tool(self):
        (self.bin / "jscpd").unlink()
        (self.repo / "logo.png").write_bytes(b"\0logo")
        self._git("add", ".")
        for mode in MODES:
            with self.subTest(mode=mode):
                self.assertEqual(self._places(PRINCIPLES, *mode), [])

    def test_a_binary_that_became_a_link_to_nothing_ends_no_scan_unexplained(self):
        for name in ("logo.png", "logo.js"):
            (self.repo / name).write_bytes(b"\0logo")
            self._git("add", ".")
            self._git("commit", "-q", "-m", "logo")
            (self.repo / name).unlink()
            (self.repo / name).symlink_to("missing")
            done = self._run(COMMENTS)
            with self.subTest(name=name):
                self.assertEqual((done.returncode, len(done.stderr.splitlines())), (2, 1) if name == "logo.js" else (0, 0))

    def test_bytes_that_are_no_text_are_named_and_the_rest_is_read(self):
        video = bytes(range(256)) * 4 + b"// \0 \xff\rnoise\n"
        self._write({"cart.py": COMMENT + DEFAULT})
        for name, data in (("clip.ts", video), ("clip.py", video), ("dump.sql", "-- one\r\nselect 1\r\n".encode("utf-16"))):
            (self.repo / name).write_bytes(data)
            self._git("add", ".")
            for mode in MODES:
                for script, place in ((COMMENTS, "cart.py:2"), (DEFAULTS, "cart.py:4")):
                    with self.subTest(name=name, mode=mode, script=script.name):
                        done = self._run(script, *mode)
                        self.assertEqual([line.split("\t")[0] for line in done.stdout.splitlines()], [place], done.stderr)
                        self.assertIn(name, done.stderr)
            self._git("rm", "-q", "--cached", name)
            (self.repo / name).unlink()

    def test_each_mode_judges_the_bytes_of_its_own_side(self):
        clip, video = self.repo / "clip.js", b"\0\xff\r// noise\n"
        for text in (b"// caf\xe9\n", b"// caf\xc3\xa9 \0\n"):
            self._write({".gitattributes": "clip.js -diff\n"})
            for staged, on_disk in ((video, text), (text, video)):
                clip.write_bytes(staged)
                self._git("add", ".")
                clip.write_bytes(on_disk)
                for mode, read in zip(MODES, (on_disk, staged, on_disk), strict=True):
                    with self.subTest(mode=mode, staged=staged, on_disk=on_disk):
                        done = self._run(COMMENTS, *mode)
                        self.assertEqual((done.returncode, "clip.js" in done.stderr), (0, True) if read is video else (1, False))

    def test_an_attribute_hides_no_text_from_jscpd(self):
        names = [f"a{suffix}" for suffix in (".cts", ".dart", ".mts", ".svelte", ".yml", ".zsh")]
        self._write({".gitattributes": "a.* -diff\n", **{name: "jscpd" + ":ignore-start\n" for name in names}})
        self._git("add", ".")
        for mode in MODES:
            with self.subTest(mode=mode):
                self.assertEqual(self._places(PRINCIPLES, *mode), [f"{name}:1" for name in names])

    def test_more_hidden_files_than_one_command_line_holds(self):
        names = [f"{number:03}{'x' * 240}.js" for number in range(300)]
        self._write({".gitattributes": "*.js -diff\n", **dict.fromkeys(names, "// now\n")})
        self._git("add", ".")
        command = [*FEW_ARGUMENTS, sys.executable, str(COMMENTS), "--repo", str(self.repo), "--staged"]
        done = subprocess.run(command, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual([line.split("\t")[0] for line in done.stdout.splitlines()], [f"{name}:1" for name in names], done.stderr[-300:])

    def test_a_file_quality_could_not_parse_is_named(self):
        keys = ("findings", "nocheck", "ignored", "notes", "unchecked")
        self.env["QUALITY_PRINTS"] = json.dumps({**{key: [] for key in keys}, "parse_incomplete": ["half.sh"]})
        self._commit({"half.sh": "echo\n"})
        done = self._run(CLEAN, "--base", "origin/main")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stdout, r"(?m)^quality\tnote\t.*half\.sh$")


if __name__ == "__main__":
    unittest.main()
