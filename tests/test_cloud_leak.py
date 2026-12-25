from __future__ import annotations

import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud" / "agent"))
import door
import leak
import memory

SHARE = "https://files.example/public.php/dav/files/Ab3dE6gH9jK2mN5"


class TestTheAddressForPackages(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for patch in (unittest.mock.patch.object(memory, "SETTINGS", Path(tmp.name) / "config.json"), unittest.mock.patch.dict(os.environ, {memory.UPLOAD: SHARE})):
            patch.start()
            self.addCleanup(patch.stop)

    def refused(self, text: str) -> bool:
        try:
            leak.checked(text)
        except door.Refused as why:
            self.assertNotIn("Ab3dE6gH9jK2mN5", str(why))
            return True
        return False

    def test_neither_the_address_nor_its_key_alone_leaves_and_plain_words_of_it_do(self) -> None:
        for text, wanted in ((f"I hand over to {SHARE}/", True), ("the token is Ab3dE6gH9jK2mN5.", True), ("public.php serves the files of files.example", False)):
            with self.subTest(text=text):
                self.assertEqual(self.refused(text), wanted)

    def test_an_address_of_the_settings_and_one_with_a_login_count_too(self) -> None:
        memory.SETTINGS.write_text('{"upload": "https://Zz9yX8wV7u:s3cretWord@files.example/public.php/webdav"}', encoding="utf-8")
        for text in ("Zz9yX8wV7u", "s3cretWord"):
            with self.subTest(text=text):
                self.assertTrue(self.refused(f"it is {text}"))

    def test_without_an_address_every_clean_text_leaves(self) -> None:
        with unittest.mock.patch.dict(os.environ, {memory.UPLOAD: ""}):
            self.assertFalse(self.refused("Ab3dE6gH9jK2mN5 is only a word"))


if __name__ == "__main__":
    unittest.main()
