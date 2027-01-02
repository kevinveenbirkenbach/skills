from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

import test_security_trivydb

trivyfetch = test_security_trivydb.trivydb.trivyfetch
ECR, GCR, GHCR = trivyfetch.SERVERS


class TestLoad(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bin = Path(tmp.name) / "bin"
        self.staging = Path(tmp.name) / "staging"
        self.bin.mkdir()
        self.staging.mkdir()
        test_security_trivydb.planted(self.bin / "curl", f"#!{sys.executable}", test_security_trivydb.CURL)
        for name, value in (("PIECE_BYTES", 40), ("WAIT_SECONDS", 0.001), ("PAUSE_SECONDS", 0), ("LATE_SECONDS", 0.5)):
            patch = unittest.mock.patch.object(trivyfetch, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.client = trivyfetch.Client({"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}, None)

    def servers(self, **modes: str) -> None:
        """Args:
            modes: how the servers named ecr, gcr and ghcr behave.
        """
        hosts = {"ecr": "public.ecr.aws", "gcr": "mirror.gcr.io", "ghcr": "ghcr.io"}
        (self.bin / "servers.json").write_text(json.dumps({hosts[name]: mode for name, mode in modes.items()}), encoding="utf-8")

    def load(self) -> bool:
        return trivyfetch.loaded(self.client, self.client.offered(), self.staging, 30)

    def gave(self) -> set[str]:
        rows = map(json.loads, (self.bin / "trivy.log").read_text(encoding="utf-8").splitlines())
        return {row[1] for row in rows if row[0] == "download"}

    def test_the_pieces_of_all_servers_make_one_whole_database(self):
        self.assertTrue(self.load())
        self.assertEqual((self.staging / "db" / "trivy.db").read_text(encoding="utf-8"), "db 1")
        self.assertEqual(self.gave(), {"public.ecr.aws", "mirror.gcr.io", "ghcr.io"})
        self.assertEqual([path.name for path in self.staging.iterdir()], ["db"])

    def test_a_server_that_gives_nothing_or_too_little_is_left_out_and_the_others_finish(self):
        for mode in ("broken", "short"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory(dir=self.staging) as folder:
                self.servers(ecr=mode)
                offer = self.client.offered()
                load = trivyfetch.Load(self.client, offer, Path(folder))
                self.assertTrue(load.gathered(time.monotonic() + 30))
                self.assertEqual(sum(piece.stat().st_size for piece in load.pieces), offer.size)

    def test_only_servers_that_name_the_same_database_as_another_one_load_it(self):
        for modes, expected in (({"ecr": "other"}, (GCR, GHCR)), ({"gcr": "down"}, (ECR, GHCR)), ({}, (ECR, GCR, GHCR))):
            with self.subTest(modes=modes):
                self.servers(**modes)
                self.assertEqual(self.client.offered().servers, expected)

    def test_one_server_alone_or_servers_that_disagree_are_not_believed(self):
        for modes in ({"ecr": "down", "gcr": "down"}, {"ecr": "other", "gcr": "down"}):
            with self.subTest(modes=modes):
                self.servers(**modes)
                self.assertIsNone(self.client.offered())

    def test_a_server_that_sends_other_bytes_than_it_named_does_not_spoil_the_load(self):
        self.servers(gcr="wrong")
        self.assertTrue(self.load())
        self.assertEqual((self.staging / "db" / "trivy.db").read_text(encoding="utf-8"), "db 1")

    def test_bytes_that_never_have_the_named_digest_are_not_unpacked(self):
        self.servers(ecr="wrong", gcr="wrong", ghcr="wrong")
        with self.assertRaisesRegex(trivyfetch.Broken, "digest"):
            self.load()
        self.assertFalse((self.staging / "db").exists())

    def test_the_others_take_over_the_piece_a_slow_server_has_at_work(self):
        self.servers(gcr="slow")
        begun = time.monotonic()
        self.assertTrue(self.load())
        self.assertLess(time.monotonic() - begun, 20)
        self.assertIn("mirror.gcr.io", self.gave())

    def test_a_server_that_fails_rests_before_it_is_asked_again(self):
        offer = self.client.offered()
        self.servers(ecr="broken", gcr="broken", ghcr="broken")
        begun = time.monotonic()
        with unittest.mock.patch.object(trivyfetch, "PAUSE_SECONDS", 0.3):
            self.assertFalse(trivyfetch.loaded(self.client, offer, self.staging, 30))
        self.assertGreater(time.monotonic() - begun, 0.9)

    def test_servers_that_all_stop_or_take_too_long_end_the_load(self):
        offer = self.client.offered()
        self.servers(ecr="broken", gcr="broken", ghcr="broken")
        self.assertFalse(trivyfetch.loaded(self.client, offer, self.staging, 30))
        self.servers()
        self.assertFalse(trivyfetch.loaded(self.client, offer, self.staging, -1))

    def test_a_layer_with_another_file_is_not_unpacked(self):
        (self.bin / "files.json").write_text(json.dumps({"trivy.db": "db", "metadata.json": "{}", "more": "x"}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "other files"):
            self.load()

    def test_a_computer_without_curl_is_told_to_install_it(self):
        with self.assertRaisesRegex(FileNotFoundError, "install"):
            trivyfetch.Client({"PATH": str(self.staging)}, None)


if __name__ == "__main__":
    unittest.main()
