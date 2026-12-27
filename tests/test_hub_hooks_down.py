from __future__ import annotations

import json
import time
import unittest

from hub_case import HubCase
from hub_support import signing
from kvb_orchestrator.hookhealth import HOOK_SILENCE, HookSeen, hooks_down
from kvb_orchestrator.presence import BUSY, IDLE

HOOKED = {"hooks": {"PermissionRequest": [{"matcher": "*", "hooks": [{"type": "command", "command": "python3 /home/u/.local/share/kvb-orchestrator/client/permission_hook.py --port 8737"}]}]}}
NOW = 1_800_000_000.0
LONG_AGO = NOW - 6 * 3600


def record(name: str, status: str = BUSY, changed: float = LONG_AGO, running: bool = True) -> dict:
    return {"name": name, "status": status, "statusUpdatedAt": int(changed * 1000), "running": running}


class TestAskHook(unittest.TestCase):
    def test_only_a_star_matcher_running_the_hub_client_counts(self):
        self.assertTrue(signing.ask_hook(HOOKED))
        entry = HOOKED["hooks"]["PermissionRequest"][0]
        for name, settings in (
            ("no hooks", {}),
            ("hooks not a dict", {"hooks": []}),
            ("other event", {"hooks": {"PreToolUse": [entry]}}),
            ("narrow matcher", {"hooks": {"PermissionRequest": [{**entry, "matcher": "Bash"}]}}),
            ("other command", {"hooks": {"PermissionRequest": [{**entry, "hooks": [{"type": "command", "command": "echo hi"}]}]}}),
            ("hooks not a list", {"hooks": {"PermissionRequest": [{**entry, "hooks": "x"}]}}),
        ):
            with self.subTest(name=name):
                self.assertFalse(signing.ask_hook(settings))


class TestHooksDown(unittest.TestCase):
    def test_a_busy_session_without_a_report_for_ten_minutes_is_flagged_alone(self):
        sessions = {"s1": record("Store session"), "s2": record("Stage 2.0"), "s3": record("Main 2.0")}
        seen = HookSeen(since=LONG_AGO, at={"s2": NOW - 30, "s3": NOW - HOOK_SILENCE + 5})
        self.assertEqual(hooks_down(sessions, seen, NOW), [{"agent": "Store", "session": "s1"}])

    def test_a_report_clears_the_flag(self):
        sessions = {"s1": record("Store")}
        seen = HookSeen(since=LONG_AGO, at={"s1": NOW - HOOK_SILENCE - 1})
        self.assertEqual(hooks_down(sessions, seen, NOW), [{"agent": "Store", "session": "s1"}])
        seen.see("s1", NOW)
        self.assertEqual(hooks_down(sessions, seen, NOW), [])

    def test_sessions_in_auto_mode_without_any_ask_for_hours_stay_quiet_while_their_hooks_report(self):
        sessions = {f"s{number}": record(f"Agent {number}") for number in range(12)}
        seen = HookSeen(since=LONG_AGO, at={sid: NOW - 60 for sid in sessions})
        self.assertEqual(hooks_down(sessions, seen, NOW), [])

    def test_idle_ended_and_freshly_busy_sessions_and_a_fresh_hub_flag_nobody(self):
        for name, sessions, since in (
            ("idle", {"s1": record("A", status=IDLE)}, LONG_AGO),
            ("not running", {"s1": record("A", running=False)}, LONG_AGO),
            ("busy for nine minutes", {"s1": record("A", changed=NOW - HOOK_SILENCE + 60)}, LONG_AGO),
            ("hub started nine minutes ago", {"s1": record("A")}, NOW - HOOK_SILENCE + 60),
        ):
            with self.subTest(name=name):
                self.assertEqual(hooks_down(sessions, HookSeen(since=since, at={}), NOW), [])

    def test_a_session_without_a_name_is_named_by_its_id_and_the_list_is_sorted(self):
        sessions = {"s9": {"status": BUSY, "running": True}, "s1": record("Zeta"), "s2": record("Alpha")}
        self.assertEqual(hooks_down(sessions, HookSeen(since=LONG_AGO, at={}), NOW), [
            {"agent": "Alpha", "session": "s2"}, {"agent": "Zeta", "session": "s1"}, {"agent": "s9", "session": "s9"},
        ])

    def test_see_keeps_only_reports_that_still_clear_a_session(self):
        seen = HookSeen(since=LONG_AGO, at={"old": NOW - HOOK_SILENCE - 1, "young": NOW - 10})
        held = seen.at
        seen.see("new", NOW)
        self.assertEqual(seen.at, {"young": NOW - 10, "new": NOW})
        self.assertEqual(held, {"old": NOW - HOOK_SILENCE - 1, "young": NOW - 10})


class TestHooksDownInTheState(HubCase):
    def test_the_state_names_the_silent_busy_session_and_its_hook_report_clears_it(self):
        now = time.time()
        stamp = int((now - 3 * HOOK_SILENCE) * 1000)
        sessions = {"s1": {"name": "Store session", "status": BUSY, "statusUpdatedAt": stamp, "running": True},
                    "s2": {"name": "Idle", "status": IDLE, "statusUpdatedAt": stamp, "running": True}}
        self.httpd.hub.agent_sessions.write_text(json.dumps({"written": now, "sessions": sessions}), encoding="utf-8")
        self.httpd.hub.hook_seen.since = now - 3 * HOOK_SILENCE
        self.assertEqual(self.snapshot()["hooks_down"], [{"agent": "Store", "session": "s1"}])
        status, _, body = self.post_json("/api/asks/ran", {"event": "Stop", "session": "s1"}, self.local())
        self.assertEqual(status, 200, body)
        self.assertEqual(self.snapshot()["hooks_down"], [])


if __name__ == "__main__":
    unittest.main()
