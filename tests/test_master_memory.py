from __future__ import annotations

import importlib.util
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
MASTER = REPO_ROOT / "skills" / "kvb-cleanup" / "scripts" / "master.py"
spec = importlib.util.spec_from_file_location("kvb_master_memory", MASTER)
master = importlib.util.module_from_spec(spec)
spec.loader.exec_module(master)
MB = 1 << 20


def info(swap_used_mb: int, available_mb: int) -> dict[str, int]:
    return {"SwapTotal": 60000 * MB, "SwapFree": (60000 - swap_used_mb) * MB, "MemAvailable": available_mb * MB}


class TestSwap(unittest.TestCase):
    def test_meminfo_reads_kibibyte_fields_as_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "meminfo"
            path.write_text("MemAvailable:    2048 kB\nSwapTotal:       4096 kB\nHugePages_Total:       0\n", encoding="utf-8")
            self.assertEqual(master.meminfo(path), {"MemAvailable": 2048 << 10, "SwapTotal": 4096 << 10, "HugePages_Total": 0})
            self.assertEqual(master.meminfo(Path(folder) / "missing"), {})

    def test_swap_relief_is_offered_only_when_ram_takes_swap_plus_headroom(self):
        [offered], said = master.swap_items(info(20000, 20000 + master.SWAP_HEADROOM_MB), [])
        self.assertEqual(said, [])
        self.assertEqual((offered["area"], offered["command"], offered["operator"], offered["script"], offered["size_bytes"]),
                         ("memory", ["swap_relief", f"headroom_mb={master.SWAP_HEADROOM_MB}"], True, True, 20000 * MB))
        items, [warning] = master.swap_items(info(20000, 20000 + master.SWAP_HEADROOM_MB - 1), ["editor 18.0 GB"])
        self.assertEqual(items, [])
        self.assertIn("20000 MB", warning)
        self.assertIn(" 1 MB too little", warning)
        self.assertIn("editor 18.0 GB", warning)
        self.assertEqual(master.swap_items(info(0, 100), []), ([], []))
        items, [unread] = master.swap_items({}, [])
        self.assertEqual(items, [])
        self.assertIn("SwapTotal, SwapFree, MemAvailable", unread)

    def test_a_picked_swap_item_adds_the_operator_script_row(self):
        [offered], _ = master.swap_items(info(100, 100000), [])
        with mock.patch.object(master, "ran", return_value=(0, "", "")) as ran:
            self.assertEqual(master.executed(offered), (0, "operator row added"))
        words = ran.call_args.args[0]
        self.assertEqual(words[2:7], ["add", "master-swap", "--script", "swap_relief", "--param"])
        self.assertIn(f"headroom_mb={master.SWAP_HEADROOM_MB}", words)
        self.assertNotIn("--cli", words)
        self.assertNotIn("--command", words)


class TestScratchOnTheRamDisk(unittest.TestCase):
    def test_only_entries_that_may_go_are_offered_and_expire_deletes_them(self):
        old = [master.ramswap.Entry(Path("/scratch/big"), 9 * MB, 0.0, ""), master.ramswap.Entry(Path("/scratch/kept"), 5 * MB, 0.0, "holds a socket"), master.ramswap.Entry(Path("/scratch/small"), 2 * MB, 0.0, "")]
        with mock.patch.object(master.ramswap, "old", return_value=old):
            [offered], said = master.scratch_items(master.ramswap.host())
        self.assertEqual(said, [])
        self.assertEqual((offered["area"], offered["risk"], offered["size_bytes"], offered["operator"]), ("memory", master.MEDIUM, 11 * MB, False))
        self.assertEqual(offered["command"][1:], [str(MASTER.with_name("ramswap.py")), "expire"])
        self.assertIn("2 scratch entries", offered["breaks"])
        self.assertNotIn("kept", offered["breaks"])
        with mock.patch.object(master.ramswap, "old", return_value=[*old, old[0]._replace(path=Path("/scratch/more"))]):
            [more], _ = master.scratch_items(master.ramswap.host())
        self.assertNotEqual(more["fingerprint"], offered["fingerprint"])

    def test_nothing_is_offered_without_old_entries_or_without_the_register(self):
        with mock.patch.object(master.ramswap, "old", return_value=[]):
            self.assertEqual(master.scratch_items(master.ramswap.host()), ([], []))
        with mock.patch.object(master.ramswap, "old", side_effect=FileNotFoundError("rasci.json")):
            items, [warning] = master.scratch_items(master.ramswap.host())
        self.assertEqual(items, [])
        self.assertIn("rasci.json", warning)


class TestPreparedCalls(unittest.TestCase):
    def test_only_calls_older_than_a_day_are_offered_and_removed(self):
        with tempfile.TemporaryDirectory() as base:
            folder = Path(base) / "tmp"
            folder.mkdir()
            old, fresh, other = (folder / name for name in ("kvb-call-old.json", "kvb-call-new.json", "keep.json"))
            for path in (old, fresh, other):
                path.write_text("{}", encoding="utf-8")
            past = time.time() - master.CALL_AGE_MINUTES * 60 - 60
            os.utime(old, (past, past))
            os.utime(other, (past, past))
            with mock.patch.object(master.tempfile, "gettempdir", return_value=str(folder)), mock.patch.object(master, "SCRATCH", f"{base}/"):
                [offered] = master.call_items()
                self.assertEqual((offered["area"], offered["risk"], offered["size_bytes"], offered["signed"]), ("scratch", master.LOW, 2, False))
                self.assertEqual(master.executed(offered)[0], 0)
            self.assertEqual(sorted(path.name for path in folder.iterdir()), ["keep.json", "kvb-call-new.json"])


if __name__ == "__main__":
    unittest.main()
