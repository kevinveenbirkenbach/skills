from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import hub_support  # nocheck: coding.unused-import -- puts the hub on sys.path
from kvb_orchestrator import council


class TestClaimsCache(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.council = Path(tmp.name) / "council"
        held = mock.patch.dict(council.CLAIMS, {"held": {}, "busy": set()})
        held.start()
        self.addCleanup(held.stop)

    def claim(self, office: str) -> None:
        folder = self.council / office
        folder.mkdir(parents=True)
        (folder / "claim.json").write_text(json.dumps({"session": "s1", "agent": "Skills", "since": "2026-12-21T10:00:00+00:00", "work": office}), encoding="utf-8")

    def offices(self) -> list[str]:
        return [row["office"] for row in council.read_claims(self.council)]

    def test_a_claim_made_within_the_ttl_shows_once_the_ttl_ran_out(self):
        self.claim("work/a")
        clock = mock.Mock(return_value=100.0)
        with mock.patch.object(council.time, "monotonic", clock):
            self.assertEqual(self.offices(), ["work/a"])
            self.claim("work/b")
            clock.return_value = 100.0 + council.CLAIMS_TTL / 2
            self.assertEqual(self.offices(), ["work/a"])
            clock.return_value = 100.0 + council.CLAIMS_TTL
            self.assertEqual(self.offices(), ["work/a", "work/b"])

    def test_while_one_caller_rescans_the_others_get_the_previous_list_without_scanning(self):
        self.claim("work/a")
        self.assertEqual(self.offices(), ["work/a"])
        self.claim("work/b")
        council.CLAIMS["busy"].add(str(self.council))
        with mock.patch.object(council, "scan_claims", side_effect=AssertionError("scanned twice")), mock.patch.object(council.time, "monotonic", return_value=10**9):
            self.assertEqual(self.offices(), ["work/a"])

    def test_without_a_ttl_every_read_scans(self):
        self.claim("work/a")
        with mock.patch.object(council, "CLAIMS_TTL", 0):
            self.assertEqual(self.offices(), ["work/a"])
            self.claim("work/b")
            self.assertEqual(self.offices(), ["work/a", "work/b"])


if __name__ == "__main__":
    unittest.main()
