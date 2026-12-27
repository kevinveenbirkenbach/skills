from __future__ import annotations

import json
import threading
import time
from unittest import mock

import queue_fake
from hub_case import HubCase
from kvb_orchestrator import limiting
from test_hub_limits_board import BALANCED, CALM, TOTALS, changed, load_limits

SIGN = "/api/limits/sign"
SAVE = "/api/limits"
MACHINE_SIGN = "/api/machine/sign"
MACHINE_SAVE = "/api/machine"
LOOSER = changed(CALM, "cpu", "upper", 75)
LOOSEST = changed(CALM, "cpu", "upper", 80)
TIGHTER = changed(CALM, "cpu", "upper", 65)
HUGE = {**BALANCED, "disk": {level: {"value": value, "unit": "GB"} for level, value in zip(("lower", "upper", "stop", "mayday"), (5000, 4000, 3000, 2000), strict=True)}}
PUT_BACK = 0.5
ENTERING = 30


class TestLimitsBase(HubCase):
    def setUp(self):
        super().setUp()
        self.limits = load_limits()
        queue_fake.install(self, time.time())

    def view(self) -> dict:
        status, _, body = self.get(SAVE)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def stored(self) -> object:
        return json.loads((self.council / "limits.json").read_text(encoding="utf-8"))

    def post(self, path: str, body: dict) -> tuple[int, object]:
        status, _, answer = self.post_json(path, body, self.guard(self.host))
        return status, json.loads(answer) if status in (200, 409) else answer

    def proof(self, signer: object, path: str, body: dict) -> dict:
        """Args:
            signer: the pinned key (self.pin()).
            path: the sign route.
            body: what the route takes.

        Returns:
            The passkey proof over the payload the route offers.
        """
        status, answer = self.post(path, body)
        self.assertEqual(status, 200, answer)
        return signer.proof(answer["payload"], self.origin)

    def outrun(self, signer: object, base: str) -> str:
        """Args:
            signer: the pinned key (self.pin()).
            base: the base the operator's own save was built on.

        Returns:
            The base after another signed save on base wrote LOOSEST, against which LOOSER loosens nothing.
        """
        proof = self.proof(signer, SIGN, {"limits": LOOSEST, "base": base})
        self.assertEqual(self.post(SAVE, {"limits": LOOSEST, "base": base, "proof": proof})[0], 200)
        return self.view()["base"]

    def test_a_409_where_nothing_loosens_any_more_still_spends_the_proof(self):
        self.write_council({"limits.json": CALM})
        base = self.view()["base"]
        signer = self.pin()
        proof = self.proof(signer, SIGN, {"limits": LOOSER, "base": base})
        fresh = self.outrun(signer, base)
        self.assertEqual(self.post(SAVE, {"limits": LOOSER, "base": base, "proof": proof})[0], 409)
        self.assertEqual(self.post(SAVE, {"limits": LOOSER, "base": fresh, "proof": proof})[0], 400)
        self.assertEqual(self.stored(), LOOSEST)

    def test_negative_control_an_unspent_proof_where_nothing_loosens_saves_on_the_base_in_force(self):
        self.write_council({"limits.json": CALM})
        base = self.view()["base"]
        signer = self.pin()
        proof = self.proof(signer, SIGN, {"limits": LOOSER, "base": base})
        fresh = self.outrun(signer, base)
        self.assertEqual(self.post(SAVE, {"limits": LOOSER, "base": fresh, "proof": proof})[0], 200)
        self.assertEqual(self.stored(), LOOSER)

    def test_a_machine_409_where_no_band_loosens_any_more_still_spends_the_proof(self):
        self.write_council({"limits.json": CALM})
        band = {"limits": LOOSER, "base": self.view()["base"], "config": {}, "epp": None, "inotify": None}
        signer = self.pin()
        proof = self.proof(signer, MACHINE_SIGN, band)
        fresh = {**band, "base": self.outrun(signer, band["base"])}
        self.assertEqual(self.post(MACHINE_SAVE, {**band, "proof": proof})[0], 409)
        self.assertEqual(self.post(MACHINE_SAVE, {**fresh, "proof": proof})[0], 400)
        self.assertEqual(self.stored(), LOOSEST)

    def test_negative_control_an_unspent_machine_proof_where_no_band_loosens_saves_on_the_base_in_force(self):
        self.write_council({"limits.json": CALM})
        band = {"limits": LOOSER, "base": self.view()["base"], "config": {}, "epp": None, "inotify": None}
        signer = self.pin()
        proof = self.proof(signer, MACHINE_SIGN, band)
        fresh = {**band, "base": self.outrun(signer, band["base"])}
        self.assertEqual(self.post(MACHINE_SAVE, {**fresh, "proof": proof})[0], 200)
        self.assertEqual(self.stored(), LOOSER)

    def test_a_signed_save_on_a_replaced_base_is_refused_at_sign_and_at_save_and_writes_nothing(self):
        self.write_council({"limits.json": CALM})
        base = self.view()["base"]
        proof = self.proof(self.pin(), SIGN, {"limits": LOOSER, "base": base})
        self.assertEqual(self.post(SAVE, {"limits": TIGHTER, "base": base, "proof": None})[0], 200)
        self.assertEqual(self.post(SAVE, {"limits": LOOSER, "base": base, "proof": proof})[0], 409)
        self.assertEqual(self.post(SIGN, {"limits": LOOSER, "base": base})[0], 409)
        self.assertEqual(self.stored(), TIGHTER)

    def test_a_proof_refused_with_409_is_spent_and_saves_nothing_on_the_fresh_base_either(self):
        self.write_council({"limits.json": CALM})
        base = self.view()["base"]
        proof = self.proof(self.pin(), SIGN, {"limits": LOOSER, "base": base})
        self.post(SAVE, {"limits": TIGHTER, "base": base, "proof": None})
        fresh = self.view()["base"]
        self.assertEqual(self.post(SAVE, {"limits": LOOSER, "base": base, "proof": proof})[0], 409)
        self.assertEqual(self.post(SAVE, {"limits": LOOSER, "base": fresh, "proof": proof})[0], 400)
        self.assertEqual(self.stored(), TIGHTER)

    def test_negative_control_an_unspent_proof_on_the_base_in_force_saves(self):
        self.write_council({"limits.json": CALM})
        self.post(SAVE, {"limits": TIGHTER, "base": self.view()["base"], "proof": None})
        fresh = self.view()["base"]
        proof = self.proof(self.pin(), SIGN, {"limits": LOOSER, "base": fresh})
        self.assertEqual(self.post(SAVE, {"limits": LOOSER, "base": fresh, "proof": proof})[0], 200)
        self.assertEqual(self.stored(), LOOSER)

    def test_a_machine_proof_refused_with_409_is_spent_and_only_a_fresh_proof_saves_on_the_fresh_base(self):
        self.write_council({"limits.json": CALM})
        band = {"limits": LOOSER, "base": self.view()["base"], "config": {}, "epp": None, "inotify": None}
        signer = self.pin()
        proof = self.proof(signer, MACHINE_SIGN, band)
        self.post(SAVE, {"limits": TIGHTER, "base": band["base"], "proof": None})
        fresh = {**band, "base": self.view()["base"]}
        self.assertEqual(self.post(MACHINE_SAVE, {**band, "proof": proof})[0], 409)
        self.assertEqual(self.post(MACHINE_SIGN, band)[0], 409)
        self.assertEqual(self.post(MACHINE_SAVE, {**fresh, "proof": proof})[0], 400)
        self.assertEqual(self.stored(), TIGHTER)
        self.assertEqual(self.post(MACHINE_SAVE, {**fresh, "proof": self.proof(signer, MACHINE_SIGN, fresh)})[0], 200)
        self.assertEqual(self.stored(), LOOSER)

    def test_a_file_written_after_the_proof_is_caught_by_the_check_right_before_the_write(self):
        self.write_council({"limits.json": CALM})
        base = self.view()["base"]
        proof = self.proof(self.pin(), SIGN, {"limits": LOOSER, "base": base})
        spend = self.httpd.hub.operator_proven

        def landed(*args: object) -> object:
            spent = spend(*args)
            self.write_council({"limits.json": TIGHTER})
            return spent

        with mock.patch.object(type(self.httpd.hub), "operator_proven", side_effect=landed):
            self.assertEqual(self.post(SAVE, {"limits": LOOSER, "base": base, "proof": proof})[0], 409)
        self.assertEqual(self.stored(), TIGHTER)

    def test_a_band_judged_on_looser_limits_another_save_then_puts_back_is_refused_and_never_written(self):
        self.write_council({"limits.json": CALM})
        base = self.view()["base"]
        self.write_council({"limits.json": LOOSEST})
        hub = self.httpd.hub
        back = threading.Thread(target=hub.save_limits, args=(json.dumps({"limits": CALM, "base": self.view()["base"], "proof": None}).encode(),))
        entering = threading.Event()
        blocked = []
        check, prove = limiting.checked, hub.proven

        def checked(*args: object) -> object:
            try:
                return check(*args)
            finally:
                if threading.current_thread() is back:
                    entering.set()

        def judged(*args: object) -> object:
            back.start()
            entering.wait(ENTERING)
            back.join(PUT_BACK)
            blocked.append(back.is_alive())
            return prove(*args)

        with mock.patch.object(limiting, "checked", side_effect=checked), mock.patch.object(type(hub), "proven", side_effect=judged):
            status = self.post(MACHINE_SAVE, {"limits": LOOSER, "base": base, "config": {}, "epp": None, "inotify": None, "proof": None})[0]
        back.join()
        self.assertEqual((status, blocked, self.stored()), (409, [True], CALM))

    def test_negative_control_a_proofless_band_tighter_than_the_limits_in_force_saves(self):
        self.write_council({"limits.json": LOOSEST})
        band = {"limits": LOOSER, "base": self.view()["base"], "config": {}, "epp": None, "inotify": None, "proof": None}
        self.assertEqual((self.post(MACHINE_SAVE, band)[0], self.stored()), (200, LOOSER))

    def test_a_totals_file_an_agent_rewrites_changes_the_view_but_never_refuses_a_save_on_the_file_in_force(self):
        self.write_council({"limits.json": HUGE})
        before = self.view()
        self.limits.publish(self.council, TOTALS)
        after = self.view()
        self.assertEqual((before["limits"], after["limits"], after["base"]), (HUGE, None, before["base"]))
        proof = self.proof(self.pin(), SIGN, {"limits": BALANCED, "base": before["base"]})
        self.assertEqual(self.post(SAVE, {"limits": BALANCED, "base": before["base"], "proof": proof})[0], 200)
        self.assertEqual(self.stored(), BALANCED)

    def test_a_level_above_2_53_is_refused_when_read_and_a_save_on_its_base_replaces_it(self):
        beyond = changed(BALANCED, "disk", "stop", {"value": 2**53 + 1, "unit": "GB"})
        self.write_council({"limits.json": beyond})
        found = self.view()
        self.assertEqual((found["limits"], found["why"] is None), (None, False))
        proof = self.proof(self.pin(), SIGN, {"limits": BALANCED, "base": found["base"]})
        self.assertEqual(self.post(SAVE, {"limits": BALANCED, "base": found["base"], "proof": proof})[0], 200)
        self.assertEqual(self.stored(), BALANCED)

    def test_negative_control_a_level_of_exactly_2_53_is_served_as_the_file_holds_it(self):
        exact = changed(BALANCED, "disk", "stop", {"value": 2**53, "unit": "GB"})
        self.write_council({"limits.json": exact})
        found = self.view()
        self.assertEqual((found["limits"], found["why"], found["unverified"]), (exact, None, ["disk"]))
