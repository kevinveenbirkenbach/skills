from __future__ import annotations

import hashlib
import shlex
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from hub_support import files_read
from kvb_orchestrator import payloads, scriptpins
from test_hub_match import MatchCase

shown_files = payloads.shown_files
ROW = "operator/ship"
CARD = f"operator:{ROW}"
TEXT = "echo pinned\n"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def pinned_run(script: Path, digest: str) -> str:
    return f"/usr/bin/python3 -I /opt/skills/pins.py run --pin {shlex.quote(str(script))} {digest} -- bash {shlex.quote(str(script))}"


class RootsCase(unittest.TestCase):
    """Two folders stand in for those a card reads from; closed lies in none of them."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.folders = {name: self.base / name for name in ("rows", "tmp", "closed")}
        for folder in self.folders.values():
            folder.mkdir()
        roots = unittest.mock.patch.object(shown_files, "SHOWN_ROOTS", tuple(str(self.folders[name]) for name in ("rows", "tmp")))
        roots.start()
        self.addCleanup(roots.stop)

    def script(self, folder: str, text: str) -> Path:
        path = self.folders[folder] / "x.sh"
        path.write_text(text, encoding="utf-8")
        return path

    def pages(self, command: str, denied: tuple[Path, ...] = ()) -> dict[str, dict]:
        files = payloads.valid_listing(shown_files.listed(command, str(self.base), [str(path) for path in denied]))
        return {page["path"]: page for page in scriptpins.pages(command, files)}


class TestPinOperand(RootsCase):
    def test_a_pin_operand_names_its_path_and_keeps_its_sha256(self):
        path = "/srv/rows/x.sh"
        for command in (f"tool --pin {path}={sha(TEXT)}", f"pins.py run --pin {path}={sha(TEXT)} -- bash {path}", f"pins.py run --pin {path} {sha(TEXT)} -- bash {path}"):
            with self.subTest(command=command):
                self.assertIn(path, payloads.commandpaths.named_paths(command, "/"))
                self.assertEqual(scriptpins.pins_of(command), [(path, sha(TEXT))])

    def test_a_pin_operand_is_split_at_its_last_equals_sign(self):
        path = "/srv/rows/a=b.sh"
        self.assertEqual(scriptpins.pins_of(f"tool --pin {path}={sha(TEXT)}"), [(path, sha(TEXT))])

    def test_two_words_are_a_pin_only_before_a_separator(self):
        self.assertEqual(scriptpins.pins_of(f"tool --pin /x.sh {sha(TEXT)}"), [])
        self.assertEqual(scriptpins.pins_of("tool run -- bash /x.sh --pin /y.sh abc"), [])
        for command in ("uv add --pin foo bar -- baz", f"bash /o/run.sh --pin tools/x.sh={sha(TEXT)}", f"tool run --pin ~/x.sh {sha(TEXT)} -- true", "tool run --pin /x.sh abc -- true"):
            with self.subTest(command=command):
                self.assertEqual(scriptpins.pins_of(command), [])


class TestReadScripts(RootsCase):
    def test_a_pinned_script_under_each_root_is_read_with_its_sha256(self):
        for folder in ("rows", "tmp"):
            with self.subTest(folder=folder):
                script = self.script(folder, TEXT)
                page = self.pages(f"bash {script} --pin {script}={sha(TEXT)}")[str(script)]
                self.assertEqual((page["state"], page["content"], page["sha256"], page["pinned"], page["pin"]), ("read", TEXT, sha(TEXT), sha(TEXT), ""))

    def test_a_script_outside_the_roots_is_refused_and_its_proven_pin_blocks_nothing(self):
        script = self.script("closed", TEXT)
        page = self.pages(pinned_run(script, sha(TEXT)))[str(script)]
        self.assertEqual((page["state"], page["content"], page["sha256"], page["pin"]), ("refused", "", sha(TEXT), ""))
        self.assertIn("outside", page["reason"])
        self.assertEqual(scriptpins.blocks([page]), "")

    def test_a_denied_script_shows_no_content_and_blocks_since_its_pin_is_unproven(self):
        script = self.script("rows", TEXT)
        page = self.pages(pinned_run(script, sha(TEXT)), (self.folders["rows"],))[str(script)]
        self.assertEqual((page["state"], page["content"], page["sha256"], page["pin"]), ("refused", "", "", "unproven"))
        self.assertEqual(scriptpins.blocks([page]), f"the pinned script cannot be held against its pin: {script}")


class TestPinCheck(RootsCase):
    def test_a_script_that_differs_from_its_pin_is_a_mismatch_with_its_text(self):
        for folder, content in (("rows", "echo other\n"), ("closed", "")):
            with self.subTest(folder=folder):
                script = self.script(folder, "echo other\n")
                page = self.pages(pinned_run(script, sha(TEXT)))[str(script)]
                self.assertEqual((page["state"], page["content"], page["sha256"], page["pinned"]), ("mismatch", content, sha("echo other\n"), sha(TEXT)))
                self.assertEqual(scriptpins.blocks([page]), f"script differs from its pin: {script}")

    def test_a_missing_pinned_script_is_missing(self):
        for script in (self.folders["rows"] / "gone.sh", self.folders["closed"]):
            with self.subTest(script=script):
                page = self.pages(pinned_run(script, sha(TEXT)))[str(script)]
                self.assertEqual((page["state"], page["content"], page["pinned"]), ("missing", "", sha(TEXT)))
                self.assertEqual(scriptpins.blocks([page]), f"the pinned script is missing: {script}")

    def test_a_pinned_script_the_host_did_not_look_at_is_unproven_and_not_missing(self):
        script = self.folders["rows"] / "a=b.sh"
        script.write_text(TEXT, encoding="utf-8")
        page = self.pages(f"tool --pin {script}={sha(TEXT)}")[str(script)]
        self.assertEqual((page["state"], page["content"], page["pin"]), ("refused", "", "unproven"))
        self.assertEqual(scriptpins.blocks([page]), f"the pinned script cannot be held against its pin: {script}")

    def test_a_file_without_a_pin_keeps_its_page_and_an_absent_one_has_none(self):
        script = self.script("rows", TEXT)
        pages = self.pages(f"bash {script} /nowhere/y.sh")
        self.assertEqual(pages[str(script)], payloads.drawn(shown_files.listed(f"bash {script}", str(self.base), []))[-1])
        self.assertNotIn("/nowhere/y.sh", pages)


class TestPinnedCard(MatchCase):
    def setUp(self):
        super().setUp()
        self.sandbox_view([])
        self.script = self.work / "x.sh"
        self.script.write_text(TEXT, encoding="utf-8")

    def accept(self, card: dict, **bound: str) -> tuple[int, bytes]:
        entry = {"kind": "operator", "id": ROW, "verb": "approve", "label": "", "sha256": card["sha256"], **bound}
        status, _, body = self.post_json("/api/sign", {"items": [entry]}, self.guard(self.host))
        return status, body

    def page(self, card: dict) -> dict:
        return next(page for page in card["files"] if page["path"] == str(self.script))

    def test_a_pinned_script_is_a_page_of_the_card_and_can_be_accepted(self):
        self.operator_row(ROW, pinned_run(self.script, sha(TEXT)), str(self.work))
        card = self.card(CARD)
        page = self.page(card)
        self.assertEqual((page["state"], page["content"], page["sha256"], page["pinned"]), ("read", TEXT, sha(TEXT), sha(TEXT)))
        self.assertEqual((card["blocked"], card["pin_blocks"]), ("", ""))
        self.assertIn(str(self.script), card["hunks"])
        status, body = self.accept(card, payload=card["hash"])
        self.assertEqual(status, 200, body)

    def test_a_pin_the_script_differs_from_or_that_is_missing_refuses_the_accept(self):
        self.operator_row(ROW, pinned_run(self.script, sha(TEXT)), str(self.work))
        for state, words in (("mismatch", "script differs from its pin"), ("missing", "the pinned script is missing")):
            with self.subTest(state=state):
                if state == "missing":
                    self.script.unlink()
                else:
                    self.script.write_text("echo other\n", encoding="utf-8")
                self.httpd.hub.match_snapshots.remove(CARD)
                card = self.card(CARD)
                self.assertEqual((self.page(card)["state"], card["pin_blocks"]), (state, f"{words}: {self.script}"))
                for bound in ({"payload": card["hash"]}, {}):
                    status, body = self.accept(card, **bound)
                    self.assertEqual((status, words in body.decode()), (400, True), body)

    def test_a_script_changed_after_the_card_was_drawn_takes_another_hash_and_page_mark(self):
        self.operator_row(ROW, f"bash {self.script}", str(self.work))
        before = self.card(CARD)
        self.script.write_text("echo later\n", encoding="utf-8")
        files_read(self)
        self.assertTrue(self.card(CARD)["stale"])
        self.httpd.hub.match_snapshots.remove(CARD)
        after = self.card(CARD)
        self.assertNotEqual(before["hash"], after["hash"])
        self.assertNotEqual(before["hunks"][str(self.script)], after["hunks"][str(self.script)])


if __name__ == "__main__":
    unittest.main()
