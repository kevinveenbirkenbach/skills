"""Exercise requirement 143: the active account from the SessionStart hook or a signed pin, and the row tint by remaining budget."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import hub_support
from hub_case import HubCase
from hub_support import key
from kvb_orchestrator import accounts, accountuse
from kvb_orchestrator.resources import RESOURCES

STATE = hub_support.HUB / "templates" / "accountstate.js"
ACCOUNT = {"provider": "Anthropic", "reset": {"day": 4, "time": "18:30"}, "resubscribe": "", "autorenew": True, "limit": 1000, "note": ""}
LISTED = ({"id": "a" * 16, "email": "pinned@example.org"}, {"id": "b" * 16, "email": "hooked@example.org"})
TINTS = r"""
const S = require(process.argv[1]);
const remaining = [9.9, 10, 50, 50.1, 0, 100];
console.log(JSON.stringify({
  active: remaining.map((left) => S.tint(100 - left, "active")),
  exhausted: S.tint(0, "exhausted"),
  inactive: S.tint(0, "inactive"),
  over: S.tint(130, "active"),
}));
"""


def tints(module: Path) -> dict:
    done = subprocess.run(["node", "-e", TINTS, str(module)], capture_output=True, text=True, timeout=30, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestTint(unittest.TestCase):
    def test_green_above_50_amber_from_10_to_50_and_none_below_10_or_when_not_active(self):
        found = tints(STATE)
        self.assertEqual(found["active"], [None, "amber", "amber", "green", None, "green"])
        self.assertEqual((found["exhausted"], found["inactive"], found["over"]), (None, None, None))

    def test_negative_control_a_shifted_boundary_is_caught(self):
        source = STATE.read_text(encoding="utf-8")
        for before, after in (("remaining < AMBER_FROM", "remaining <= AMBER_FROM"), ("remaining > GREEN_ABOVE", "remaining >= GREEN_ABOVE")):
            with self.subTest(mutation=after), tempfile.TemporaryDirectory() as folder:
                self.assertIn(before, source)
                mutated = Path(folder) / "accountstate.js"
                mutated.write_text(source.replace(before, after), encoding="utf-8")
                self.assertNotEqual(tints(mutated)["active"], tints(STATE)["active"])


class TestResolve(unittest.TestCase):

    def test_the_hook_names_the_active_account_without_a_pin(self):
        self.assertEqual(accounts.resolve(LISTED, "hooked@example.org", None), "hooked@example.org")
        self.assertIsNone(accounts.resolve(LISTED, None, None))

    def test_a_pin_overrides_the_hook_and_an_unpin_hands_it_back(self):
        self.assertEqual(accounts.resolve(LISTED, "hooked@example.org", "a" * 16), "pinned@example.org")
        self.assertEqual(accounts.resolve(LISTED, "hooked@example.org", None), "hooked@example.org")

    def test_negative_control_a_pin_on_no_stored_account_is_ignored(self):
        self.assertNotEqual(accounts.resolve(LISTED, "hooked@example.org", "a" * 16), "hooked@example.org")
        self.assertEqual(accounts.resolve(LISTED, "hooked@example.org", "c" * 16), "hooked@example.org")
        self.assertEqual(accounts.resolve([], "hooked@example.org", "a" * 16), "hooked@example.org")

    def test_the_pin_item_names_its_target_and_no_executor_kind(self):
        self.assertEqual(accounts.pin_item("a" * 16), {"kind": "account-pin", "id": "a" * 16})
        self.assertNotEqual(accounts.pin_item(""), accounts.pin_item("a" * 16))


class TestPinApi(HubCase):
    def post(self, path: str, payload: object) -> tuple[int, dict]:
        status, _, body = self.post_json(path, payload, self.guard(self.host))
        return status, json.loads(body) if body.startswith(b"{") else {"text": body.decode()}

    def view(self) -> dict:
        status, _, body = self.get("/api/accounts")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def proof(self, account_id: str, signer) -> dict:
        status, challenge = self.post("/api/accounts/pin/sign", {"id": account_id})
        self.assertEqual(status, 200, challenge)
        return signer.proof(challenge["payload"], self.origin)

    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        self.account_ids = {}
        for name in ("pinned", "hooked"):
            status, added = self.post("/api/accounts", {"id": "", "account": {**ACCOUNT, "email": f"{name}@example.org"}})
            self.assertEqual(status, 200, added)
            self.account_ids[name] = added["id"]
        self.council.mkdir(parents=True, exist_ok=True)
        (self.council / accounts.SESSION_ACCOUNTS).write_text('{"session": "s1", "email": "pinned@example.org"}\n{"session": "s2", "email": "hooked@example.org"}\n', encoding="utf-8")

    def test_the_pin_is_signed_stored_and_served_until_unpinned(self):
        before = self.view()
        self.assertEqual((before["active"], before["hooked"], before["pinned"]), ("hooked@example.org", "hooked@example.org", None))
        target = self.account_ids["pinned"]
        status, pinned = self.post("/api/accounts/pin", {"id": target, "proof": self.proof(target, self.signer)})
        self.assertEqual(status, 200, pinned)
        self.assertEqual(json.loads((self.state / accounts.ACCOUNT_PIN).read_text(encoding="utf-8"))["id"], target)
        served = self.view()
        self.assertEqual((served["active"], served["hooked"], served["pinned"]), ("pinned@example.org", "hooked@example.org", target))
        self.assertEqual(pinned["pinned"], target)
        status, unpinned = self.post("/api/accounts/pin", {"id": "", "proof": self.proof("", self.signer)})
        self.assertEqual(status, 200, unpinned)
        after = self.view()
        self.assertEqual((after["active"], after["pinned"]), ("hooked@example.org", None))

    def test_a_pin_from_before_the_sign_in_was_kept_ends_at_the_first_read(self):
        kept = self.state / accounts.ACCOUNT_PIN
        kept.write_text(json.dumps({"id": self.account_ids["pinned"], "at": 1}), encoding="utf-8")
        self.look("hooked", (self.council / accounts.SESSION_ACCOUNTS).stat().st_mtime + 60)
        self.assertEqual((self.view()["active"], self.view()["pinned"]), ("hooked@example.org", None))
        self.assertFalse(kept.exists())

    def look(self, name: str, at: float) -> None:
        folder = self.kept / RESOURCES
        folder.mkdir(parents=True, exist_ok=True)
        account = accountuse.key_of(f"{name}@example.org") if name else ""
        (folder / accountuse.ACCOUNT_USE).write_text(json.dumps({"version": accountuse.VERSION, "checked": at, "account": account, "error": "", "until": 0, "accounts": {}}), encoding="utf-8")

    def test_a_sign_in_during_a_session_moves_the_active_account_and_ends_the_pin_for_good(self):
        started = (self.council / accounts.SESSION_ACCOUNTS).stat().st_mtime
        self.look("pinned", started - 60)
        self.assertEqual(self.view()["active"], "hooked@example.org")
        self.look("pinned", started + 60)
        self.assertEqual(self.view()["active"], "pinned@example.org")
        target = self.account_ids["hooked"]
        self.assertEqual(self.post("/api/accounts/pin", {"id": target, "proof": self.proof(target, self.signer)})[0], 200)
        self.assertEqual((self.view()["active"], self.view()["pinned"]), ("hooked@example.org", target))
        with (self.council / accounts.SESSION_ACCOUNTS).open("a", encoding="utf-8") as sessions:
            sessions.write('{"session": "s3", "email": "nobody@example.org"}\n')
        os.utime(self.council / accounts.SESSION_ACCOUNTS, (started + 80,) * 2)
        self.assertEqual(self.view()["pinned"], target)
        self.look("", started + 90)
        self.assertEqual((self.view()["hooked"], self.view()["pinned"]), (None, target))
        self.look("nobody", started + 120)
        self.assertEqual((self.view()["active"], self.view()["pinned"]), ("nobody@example.org", None))
        self.look("pinned", started + 180)
        self.assertEqual((self.view()["active"], self.view()["pinned"]), ("pinned@example.org", None))

    def test_negative_control_an_unsigned_or_mismatched_pin_stores_nothing(self):
        target = self.account_ids["pinned"]
        stranger = key(-7, "stranger")
        stranger_proof = stranger.proof(self.post("/api/accounts/pin/sign", {"id": target})[1]["payload"], self.origin)
        for name, payload in (
            ("no proof", {"id": target, "proof": None}),
            ("unpinned key", {"id": target, "proof": stranger_proof}),
            ("signed for the other account", {"id": target, "proof": self.proof(self.account_ids["hooked"], self.signer)}),
        ):
            with self.subTest(name):
                status, _ = self.post("/api/accounts/pin", payload)
                self.assertEqual(status, 400)
                self.assertFalse((self.state / accounts.ACCOUNT_PIN).exists())
                self.assertEqual(self.view()["active"], "hooked@example.org")

    def test_a_pin_on_an_unknown_account_is_refused_and_a_removed_account_drops_the_pin(self):
        self.assertEqual(self.post("/api/accounts/pin/sign", {"id": "0" * 16})[0], 404)
        self.assertEqual(self.post("/api/accounts/pin/sign", {"id": "../x"})[0], 400)
        target = self.account_ids["pinned"]
        self.assertEqual(self.post("/api/accounts/pin", {"id": target, "proof": self.proof(target, self.signer)})[0], 200)
        self.assertEqual(self.post(f"/api/accounts/{target}/delete", {})[0], 200)
        view = self.view()
        self.assertEqual((view["active"], view["pinned"]), ("hooked@example.org", None))


if __name__ == "__main__":
    unittest.main()
