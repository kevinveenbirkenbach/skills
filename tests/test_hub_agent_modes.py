from __future__ import annotations

import json
import shlex
import time
import unittest

from hub_case import HubCase
from kvb_orchestrator.agentmode import (
    FREE,
    GUARDED,
    PARTLY,
    UNKNOWN,
    agent_modes,
    mode_view,
    worst,
)
from kvb_orchestrator.hookhealth import HOOK_SILENCE, HookSeen
from kvb_orchestrator.presence import BUSY

NOW = 1_800_000_000.0
SCRIPT = "~/.local/share/kvb-orchestrator/client/connect.py"


def running(name: str) -> dict:
    return {"name": name, "status": BUSY, "statusUpdatedAt": int(NOW * 1000), "running": True}


def seen_with(modes: dict[str, tuple[str, float]]) -> HookSeen:
    seen = HookSeen(since=NOW - 3600, at={})
    for sid, (mode, at) in modes.items():
        seen.see(sid, at, {"mode": mode, "probe": "blocked" if mode == GUARDED else "writable"})
    return seen


class TestWorstCase(unittest.TestCase):
    def tones(self, modes: list[str]) -> str:
        sessions = {f"s{number}": running(f"Agent {number}") for number in range(len(modes))}
        seen = seen_with({f"s{number}": (mode, NOW - 5) for number, mode in enumerate(modes)})
        return worst(agent_modes(sessions, seen, NOW))

    def test_all_guarded_is_green(self):
        self.assertEqual(self.tones([GUARDED, GUARDED, GUARDED]), "green")

    def test_one_partly_guarded_or_unknown_agent_is_orange(self):
        self.assertEqual(self.tones([GUARDED, PARTLY, GUARDED]), "orange")
        self.assertEqual(self.tones([GUARDED, UNKNOWN]), "orange")

    def test_one_free_agent_is_red_whatever_the_others(self):
        self.assertEqual(self.tones([GUARDED, PARTLY, FREE]), "red")
        self.assertEqual(self.tones([FREE]), "red")

    def test_no_running_agent_shows_no_colour(self):
        self.assertEqual(worst([]), "none")


class TestUnknownAfterSilence(unittest.TestCase):
    def test_a_session_without_a_report_for_ten_minutes_is_unknown(self):
        sessions = {"s1": running("Store"), "s2": running("Stage 2.0")}
        seen = seen_with({"s1": (GUARDED, NOW - HOOK_SILENCE - 1), "s2": (GUARDED, NOW - HOOK_SILENCE + 30)})
        rows = {row["session"]: row for row in agent_modes(sessions, seen, NOW)}
        self.assertEqual((rows["s1"]["mode"], rows["s1"]["tone"]), (UNKNOWN, "orange"))
        self.assertEqual((rows["s2"]["mode"], rows["s2"]["tone"]), (GUARDED, "green"))

    def test_a_session_whose_hook_never_sent_a_mode_is_unknown(self):
        seen = HookSeen(since=NOW - 3600, at={})
        seen.see("s1", NOW - 5)
        self.assertEqual(mode_view({"s1": running("Store")}, seen, NOW)["agents"][0]["mode"], UNKNOWN)

    def test_a_report_without_a_mode_keeps_the_last_one(self):
        seen = seen_with({"s1": (FREE, NOW - 20)})
        seen.see("s1", NOW - 5)
        self.assertEqual(mode_view({"s1": running("Store")}, seen, NOW)["worst"], "red")


class TestBeatsDriveTheState(HubCase):
    def sessions(self, records: dict[str, dict]) -> None:
        self.httpd.hub.agent_sessions.write_text(json.dumps({"written": time.time(), "sessions": records}), encoding="utf-8")

    def beat(self, session: str, mode: dict | None) -> tuple[int, bytes]:
        payload = {"event": "Stop", "session": session, **({"mode": mode} if mode is not None else {})}
        status, _, body = self.post_json("/api/asks/ran", payload, self.local())
        return status, body

    def test_three_fake_sessions_guarded_free_and_unknown_turn_the_symbol_red(self):
        now = time.time()
        stamp = int(now * 1000)
        self.sessions({sid: {"name": name, "status": BUSY, "statusUpdatedAt": stamp, "running": True} for sid, name in (("g1", "Guarded one"), ("f1", "Free one"), ("u1", "Silent one"))})
        self.assertEqual(self.beat("g1", {"mode": GUARDED, "probe": "blocked"})[0], 200)
        self.assertEqual(self.beat("f1", {"mode": FREE, "probe": "writable"})[0], 200)
        view = self.snapshot()["agent_modes"]
        self.assertEqual({row["session"]: row["mode"] for row in view["agents"]}, {"g1": GUARDED, "f1": FREE, "u1": UNKNOWN})
        self.assertEqual(view["worst"], "red")
        self.assertEqual(self.beat("f1", {"mode": GUARDED, "probe": "blocked"})[0], 200)
        self.assertEqual(self.snapshot()["agent_modes"]["worst"], "orange")

    def test_the_reported_isolation_reaches_the_state_and_a_beat_without_one_takes_its_mode(self):
        stamp = int(time.time() * 1000)
        self.sessions({sid: {"name": sid, "status": BUSY, "statusUpdatedAt": stamp, "running": True} for sid in ("v1", "g1", "f1", "p1", "u1")})
        for sid, mode in (("v1", {"mode": FREE, "probe": "writable", "isolation": "vm"}), ("g1", {"mode": GUARDED, "probe": "blocked"}), ("f1", {"mode": FREE, "probe": "writable"}),
                          ("p1", {"mode": PARTLY, "probe": "writable", "isolation": "sandbox"})):
            self.assertEqual(self.beat(sid, mode)[0], 200)
        rows = {row["session"]: row["isolation"] for row in self.snapshot()["agent_modes"]["agents"]}
        self.assertEqual(rows, {"v1": "vm", "g1": "sandbox", "f1": "none", "p1": "partly", "u1": "unknown"})

    def test_negative_control_an_unknown_isolation_is_refused(self):
        self.sessions({"s1": {"name": "Store", "status": BUSY, "statusUpdatedAt": int(time.time() * 1000), "running": True}})
        self.assertEqual(self.beat("s1", {"mode": GUARDED, "probe": "blocked", "isolation": "cloud"})[0], 400)

    def test_a_beat_with_a_malformed_mode_is_refused_and_changes_nothing(self):
        self.sessions({"s1": {"name": "Store", "status": BUSY, "statusUpdatedAt": int(time.time() * 1000), "running": True}})
        for name, mode in (
            ("unknown mode", {"mode": "root", "probe": "blocked"}),
            ("unknown probe", {"mode": GUARDED, "probe": "maybe"}),
            ("extra key", {"mode": GUARDED, "probe": "blocked", "x": 1}),
            ("not an object", GUARDED),
        ):
            with self.subTest(name=name):
                self.assertEqual(self.beat("s1", mode)[0], 400)
        self.assertEqual(self.snapshot()["agent_modes"]["agents"][0]["mode"], UNKNOWN)


class TestModeSetupRow(HubCase):
    def test_each_mode_button_adds_one_cli_row_running_the_make_target(self):
        for mode in ("guarded", "free"):
            with self.subTest(mode=mode):
                status, _, body = self.post_json("/api/operator/connect", {"kind": f"mode-{mode}", "url": ""}, self.guard(self.host))
                self.assertEqual((status, json.loads(body)), (201, {"task": f"operator/agent-mode-{mode}", "status": "queued"}))
                script, args = self.scripts.calls.pop()
                self.assertEqual(script, "kvb-org-operator/scripts/operator.py")
                self.assertEqual(args[-1], "--cli")
                self.assertEqual(shlex.split(args[args.index("--command") + 1]), ["python3", SCRIPT, f"mode-{mode}", "</dev/tty"])


if __name__ == "__main__":
    unittest.main()
