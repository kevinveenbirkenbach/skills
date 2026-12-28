from __future__ import annotations

import datetime
import json
import stat
import subprocess
import time
import unittest

from _account_support import ACCOUNT, REPO, STATE
from hub_case import HubCase
from kvb_orchestrator import accounts, calibration, settings


class TestAccountsApi(HubCase):
    def post(self, path: str, payload: object) -> tuple[int, bytes]:
        status, _, body = self.post_json(path, payload, self.guard(self.host))
        return status, body

    def test_add_edit_and_remove_keep_the_file_0600_outside_the_repo_and_refuse_bad_input(self):
        status, body = self.post("/api/accounts", {"id": "", "account": ACCOUNT})
        self.assertEqual(status, 200, body)
        added = json.loads(body)
        file = self.state / accounts.ACCOUNTS
        self.assertEqual(stat.S_IMODE(file.stat().st_mode), 0o600)
        status, body = self.post("/api/accounts", {"id": added["id"], "account": {**ACCOUNT, "limit": None}})
        self.assertEqual((status, json.loads(body)["limit"]), (200, None))
        for payload in ({"id": "", "account": {**ACCOUNT, "email": "x"}}, {"id": "", "account": {**ACCOUNT, "limit": -5}}, {"id": "zz", "account": ACCOUNT}, {"account": ACCOUNT}):
            with self.subTest(payload=str(payload)[:60]):
                self.assertEqual(self.post("/api/accounts", payload)[0], 400)
        self.assertEqual(self.post("/api/accounts", {"id": "0" * 16, "account": ACCOUNT})[0], 404)
        status, _, body = self.get("/api/accounts")
        self.assertEqual(status, 200, body)
        view = json.loads(body)
        self.assertEqual(([row["email"] for row in view["accounts"]], view["active"], view["usage"]), (["one@example.org"], None, {}))
        self.assertEqual(self.post(f"/api/accounts/{added['id']}/delete", {})[0], 200)
        self.assertEqual(self.post(f"/api/accounts/{added['id']}/delete", {})[0], 404)
        view_file = self.state / "view.json"
        self.assertNotIn("example.org", view_file.read_text(encoding="utf-8") if view_file.exists() else "")
        self.assertFalse(str(file).startswith(str(REPO)))

    def test_a_single_cell_save_through_the_save_api_keeps_every_other_field(self):
        added = json.loads(self.post("/api/accounts", {"id": "", "account": ACCOUNT})[1])
        stored = json.loads(self.get("/api/accounts")[2])["accounts"][0]
        script = "const A = require(process.argv[1]); const [account, field, value] = JSON.parse(process.argv[2]); console.log(JSON.stringify(A.withField(account, field, value)));"
        changes = (("note", "edited"), ("limit", None), ("autorenew", False), ("reset", {"day": 2, "time": "07:15"}), ("resubscribe", ""))
        expected = dict(ACCOUNT)
        for field, value in changes:
            with self.subTest(field=field):
                done = subprocess.run(["node", "-e", script, str(STATE), json.dumps([stored, field, value])], capture_output=True, text=True, timeout=60, check=False)
                self.assertEqual(done.returncode, 0, done.stderr)
                status, body = self.post("/api/accounts", {"id": added["id"], "account": json.loads(done.stdout)})
                self.assertEqual(status, 200, body)
                expected[field] = value
                stored = json.loads(self.get("/api/accounts")[2])["accounts"][0]
                self.assertEqual({key: stored[key] for key in accounts.KEYS}, expected)
                self.assertEqual((stored["id"], stored["created"]), (added["id"], added["created"]))

    def test_negative_control_a_save_of_the_changed_field_alone_is_refused_and_changes_nothing(self):
        added = json.loads(self.post("/api/accounts", {"id": "", "account": ACCOUNT})[1])
        status, body = self.post("/api/accounts", {"id": added["id"], "account": {"note": "edited"}})
        self.assertEqual(status, 400, body)
        stored = json.loads(self.get("/api/accounts")[2])["accounts"][0]
        self.assertEqual({key: stored[key] for key in accounts.KEYS}, ACCOUNT)

    def test_an_account_stored_with_a_renewal_loses_it_on_read_and_the_next_write_stores_it_without(self):
        legacy = {"a" * 16: {**ACCOUNT, "renewal": {"day": 1, "time": "09:00"}, "id": "a" * 16, "created": "2026-11-01T00:00:00Z"}}
        file = self.state / accounts.ACCOUNTS
        file.write_text(json.dumps(legacy), encoding="utf-8")
        self.httpd.hub.accounts.ledger = accounts.AccountLedger(file)
        status, _, body = self.get("/api/accounts")
        self.assertEqual(status, 200, body)
        listed = json.loads(body)["accounts"]
        self.assertEqual([row["email"] for row in listed], ["one@example.org"])
        self.assertNotIn("renewal", listed[0])
        status, body = self.post("/api/accounts", {"id": "a" * 16, "account": {**ACCOUNT, "note": "edited"}})
        self.assertEqual(status, 200, body)
        self.assertNotIn("renewal", json.loads(body))
        self.assertNotIn("renewal", json.loads(file.read_text(encoding="utf-8"))["a" * 16])

    def test_the_view_maps_usage_and_the_active_account_from_the_hook_and_the_sampler_rows(self):
        self.post("/api/accounts", {"id": "", "account": ACCOUNT})
        self.council.mkdir(parents=True, exist_ok=True)
        (self.council / accounts.SESSION_ACCOUNTS).write_text('{"session": "s1", "email": "one@example.org"}\n', encoding="utf-8")
        folder = self.kept / "resources"
        folder.mkdir(parents=True, exist_ok=True)
        hour = int(time.time() // 3600 * 3600)
        rows = [{"t": hour, "agent": "A", "model": "m", "input": 40, "output": 2, "cache_read": 0, "cache_write": 0, "account": "one@example.org"}, {"t": hour, "agent": "B", "model": "m", "input": 3, "output": 0, "cache_read": 0, "cache_write": 0}]
        (folder / "tokens.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        status, _, body = self.get("/api/accounts")
        self.assertEqual(status, 200, body)
        view = json.loads(body)
        self.assertEqual(view["active"], "one@example.org")
        self.assertEqual(view["usage"], {"one@example.org": {"total": 42, "hours": [[hour, 42]]}, "": {"total": 3, "hours": [[hour, 3]]}})

    def test_the_calibrate_route_stores_share_and_time_0600_refuses_bad_input_and_guards_like_the_other_account_routes(self):
        added = json.loads(self.post("/api/accounts", {"id": "", "account": ACCOUNT})[1])
        route = f"/api/accounts/{added['id']}/calibrate"
        before = int(time.time())
        status, body = self.post(route, {"share": 40})
        self.assertEqual(status, 200, body)
        stored = json.loads(body)
        self.assertEqual(stored["share"], 40.0)
        self.assertTrue(before <= stored["at"] <= time.time())
        file = self.state / calibration.CALIBRATION
        self.assertEqual(stat.S_IMODE(file.stat().st_mode), 0o600)
        self.assertEqual(json.loads(self.get("/api/accounts")[2])["calibrations"], {added["id"]: stored})
        for payload in ({"share": 100.5}, {"share": -1}, {"share": "40"}, {}, {"share": 40, "extra": 1}):
            with self.subTest(payload=payload):
                self.assertEqual(self.post(route, payload)[0], 400)
        self.assertEqual(self.post(f"/api/accounts/{'0' * 16}/calibrate", {"share": 40})[0], 404)
        self.assertEqual(self.post("/api/accounts/zz/calibrate", {"share": 40})[0], 404)
        self.assertEqual(self.post_json(route, {"share": 50}, {"Host": self.host, "X-Kvb-Orchestrator": "1"})[0], 403)
        self.assertEqual(self.post_json(route, {"share": 50}, {**self.guard(self.host), "Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.get(route)[0], 405)
        self.assertEqual(json.loads(self.get("/api/accounts")[2])["calibrations"], {added["id"]: stored})

    def test_the_payload_drops_a_calibration_older_than_the_last_reset_and_one_of_a_removed_account(self):
        added = json.loads(self.post("/api/accounts", {"id": "", "account": ACCOUNT})[1])
        other = json.loads(self.post("/api/accounts", {"id": "", "account": {**ACCOUNT, "email": "two@example.org"}})[1])
        hub = self.httpd.hub.accounts
        hub.calibrations.put(added["id"], 30.0, time.time() - 8 * 86400)
        self.assertEqual(self.post(f"/api/accounts/{other['id']}/calibrate", {"share": 12.5})[0], 200)
        calibrations = json.loads(self.get("/api/accounts")[2])["calibrations"]
        self.assertEqual(list(calibrations), [other["id"]])
        self.assertEqual(list(json.loads((self.state / calibration.CALIBRATION).read_text(encoding="utf-8"))), [other["id"]])
        self.assertEqual(self.post(f"/api/accounts/{other['id']}/delete", {})[0], 200)
        self.assertEqual(json.loads(self.get("/api/accounts")[2])["calibrations"], {})

    def test_the_payload_carries_the_estimated_limit_after_a_calibration_without_one_and_an_explicit_limit_wins(self):
        earlier = datetime.datetime.fromtimestamp(time.time() - 3 * 3600)
        reset = {"day": earlier.isoweekday() % 7, "time": earlier.strftime("%H:%M")}
        bare = json.loads(self.post("/api/accounts", {"id": "", "account": {**ACCOUNT, "reset": reset, "limit": None}})[1])
        capped = json.loads(self.post("/api/accounts", {"id": "", "account": {**ACCOUNT, "email": "two@example.org", "reset": reset}})[1])
        folder = self.kept / "resources"
        folder.mkdir(parents=True, exist_ok=True)
        hour = int((time.time() - 2 * 3600) // 3600 * 3600)
        rows = [{"t": hour, "agent": "A", "model": "m", "input": 500, "output": 0, "cache_read": 0, "cache_write": 0, "account": email} for email in ("one@example.org", "two@example.org")]
        (folder / "tokens.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        self.assertEqual(json.loads(self.get("/api/accounts")[2])["estimates"], {})
        for account in (bare, capped):
            self.assertEqual(self.post(f"/api/accounts/{account['id']}/calibrate", {"share": 25})[0], 200)
        view = json.loads(self.get("/api/accounts")[2])
        self.assertEqual(view["estimates"], {bare["id"]: 2000})
        self.assertEqual(set(view["calibrations"][bare["id"]]), {"share", "at"})

    def test_the_accounts_settings_pick_used_by_default_keep_the_chip_off_and_refuse_other_values(self):
        guard = self.guard(self.host)
        self.assertEqual(settings.SETTINGS["accounts"], {"show": "used", "chip": False, "view": "table", "span": "month"})
        status, _, body = self.post_json("/api/settings", {**settings.SETTINGS, "accounts": {"show": "remaining", "chip": True}}, guard)
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["settings"]["accounts"], {"show": "remaining", "chip": True, "view": "table", "span": "month"})
        older = {key: value for key, value in settings.SETTINGS.items() if key != "accounts"}
        status, _, body = self.post_json("/api/settings", older, guard)
        self.assertEqual((status, json.loads(body)["settings"]["accounts"]), (200, {"show": "remaining", "chip": True, "view": "table", "span": "month"}))
        for bad in ({"show": "left", "chip": False}, {"show": "used", "chip": "yes"}, {"show": "used"}):
            with self.subTest(bad=bad):
                self.assertEqual(self.post_json("/api/settings", {**settings.SETTINGS, "accounts": bad}, guard)[0], 400)

    def test_the_table_or_calendar_pick_and_the_span_are_hub_settings_that_survive_a_reload_and_refuse_other_values(self):
        guard = self.guard(self.host)
        picked = {"show": "used", "chip": False, "view": "calendar", "span": "quarter"}
        status, _, body = self.post_json("/api/settings", {**settings.SETTINGS, "accounts": picked}, guard)
        self.assertEqual((status, json.loads(body)["settings"]["accounts"]), (200, picked), body)
        self.assertEqual(json.loads((self.state / "settings.json").read_text(encoding="utf-8"))["accounts"], picked)
        self.assertEqual(settings.Settings(self.state / "settings.json").get()["accounts"], picked)
        for bad in ({**picked, "view": "grid"}, {**picked, "span": "week"}, {**picked, "span": 3}, {**picked, "extra": 1}):
            with self.subTest(bad=bad):
                self.assertEqual(self.post_json("/api/settings", {**settings.SETTINGS, "accounts": bad}, guard)[0], 400)
        stored = self.state / "older-settings.json"
        stored.write_text(json.dumps({**settings.SETTINGS, "accounts": {"show": "remaining", "chip": True}}), encoding="utf-8")
        self.assertEqual(settings.Settings(stored).get()["accounts"], {"show": "remaining", "chip": True, "view": "table", "span": "month"})

    def test_the_forecast_toggle_is_a_hub_setting_that_needs_no_passkey_and_survives_a_page_that_omits_it(self):
        guard = self.guard(self.host)
        status, _, body = self.post_json("/api/settings", {**settings.SETTINGS, "forecast": True}, guard)
        self.assertEqual(status, 200, body)
        self.assertTrue(json.loads(body)["settings"]["forecast"])
        older = {key: value for key, value in settings.SETTINGS.items() if key != "forecast"}
        status, _, body = self.post_json("/api/settings", older, guard)
        self.assertEqual(status, 200, body)
        self.assertTrue(json.loads(body)["settings"]["forecast"])
        self.assertEqual(self.post_json("/api/settings", {**settings.SETTINGS, "forecast": "yes"}, guard)[0], 400)
        self.assertTrue(json.loads((self.state / "settings.json").read_text(encoding="utf-8"))["forecast"])


if __name__ == "__main__":
    unittest.main()
