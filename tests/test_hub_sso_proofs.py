from __future__ import annotations

import json
import unittest
from unittest import mock

from kvb_orchestrator import handedits, modelmap, settings, sso
from kvb_orchestrator.errors import Conflict, ToolError
from kvb_orchestrator.signed import signing
from oidc_fake import CLIENT_ID
from test_hub_sso import SUBJECT, SsoCase

MOVED = "moved"


def keyed(config: dict) -> str:
    return signing.item_hash(signing.sso_item(config))


class TestSsoProofs(SsoCase):
    def setUp(self):
        super().setUp()
        self.configure()
        self.principal("Kevin", "internal", ["operator"], SUBJECT)

    def enforced(self) -> tuple[str | None, int]:
        return (self.hub.sso_config() or {}).get("client_id"), self.read("/api/state", None)

    def moved(self, view: dict) -> dict:
        return {**view, "sso": {**view["sso"], "client_id": MOVED}}

    def signed(self, wanted: dict, view: dict) -> dict:
        return self.signer.proof(self.hub.sign_settings(json.dumps({**wanted, "base": view}).encode())["payload"], self.origin)

    def save(self, wanted: dict, base: dict, proof: object) -> dict:
        return self.hub.save_settings(json.dumps({**wanted, "base": base, "proof": proof}).encode())

    def land(self) -> None:
        held = self.hub.settings.get()
        self.hub.settings.put({**held, "bubbles": not held["bubbles"]}, held)

    def test_a_failed_proof_or_settings_write_keeps_sso_enforced_with_the_old_client_and_a_whole_save_moves_it(self):
        for module in (sso, handedits):
            with self.subTest(failing=module.__name__):
                with mock.patch.object(module, "write_atomic", side_effect=OSError("disk full")), self.assertRaises(OSError):
                    self.configure(MOVED)
                self.assertEqual(self.enforced(), (CLIENT_ID, 401))
        self.configure(MOVED)
        self.assertEqual(self.enforced(), (MOVED, 401))

    def test_an_sso_change_keeps_both_proofs_answers_with_the_new_config_and_writes_the_mirrors(self):
        before = self.hub.settings.get()["sso"]
        mirrors = [self.council / settings.NOTIFY, self.council / settings.FEEDBACK, self.council / modelmap.MODELS]
        for mirror in mirrors:
            mirror.unlink(missing_ok=True)
        with mock.patch.object(handedits, "write_atomic", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.configure(MOVED)
        self.assertEqual([mirror.exists() for mirror in mirrors], [False, False, False])
        self.configure(MOVED)
        stored = json.loads(self.hub.sso_proof_file().read_text(encoding="utf-8"))
        self.assertEqual(sorted(stored), sorted([keyed(before), keyed(self.hub.settings.get()["sso"])]))
        self.assertEqual((self.enforced(), [mirror.exists() for mirror in mirrors]), ((MOVED, 401), [True, True, True]))

    def test_a_keyed_proof_file_without_the_held_key_holds_no_proof_and_a_bare_proof_counts_for_its_config(self):
        held = self.hub.settings.get()["sso"]
        file = self.hub.sso_proof_file()
        proof = json.loads(file.read_text(encoding="utf-8"))[keyed(held)]
        for stored, expected in (({keyed({**held, "client_id": MOVED}): proof}, (True, (None, 200))), (proof, (False, (CLIENT_ID, 401)))):
            with self.subTest(bare=stored is proof):
                file.write_text(json.dumps(stored), encoding="utf-8")
                self.assertEqual((self.hub.sso_proof(held) is None, self.enforced()), expected)

    def test_a_mixed_save_spends_its_listed_sso_item_before_the_409_or_the_400_for_a_change_it_does_not_list(self):
        for stale, refusal in ((True, Conflict), (False, ToolError)):
            with self.subTest(stale=stale):
                view = self.hub.settings.get()
                proof = self.signed(self.moved(view), view)
                toggled = {**view, "popups": {**view["popups"], "resources": {"on": not view["popups"]["resources"]["on"], "until": 0}}}
                self.save(toggled, view, self.signed(toggled, view))
                fresh = self.hub.settings.get()
                with self.assertRaises(refusal):
                    self.save(self.moved(view), view if stale else fresh, proof)
                with self.assertRaises(ToolError):
                    self.save(self.moved(fresh), fresh, proof)
                self.assertEqual(self.enforced(), (CLIENT_ID, 401))
        fresh = self.hub.settings.get()
        self.save(self.moved(fresh), fresh, self.signed(self.moved(fresh), fresh))
        self.assertEqual(self.enforced(), (MOVED, 401))

    def test_a_save_landing_while_an_sso_save_runs_refuses_it_before_any_proof_is_written(self):
        hub = type(self.hub)
        for step, flipped, refusal in (("operator_proven", True, ToolError), ("resolved", False, Conflict)):
            with self.subTest(step=step):
                real = getattr(hub, step)

                def landing(*args: object, real: object = real) -> object:
                    self.land()
                    return real(*args)

                view = self.hub.settings.get()
                proofs = self.hub.sso_proof_file().read_bytes()
                proof = self.signed(self.moved(view), view)
                with mock.patch.object(hub, step, landing), self.assertRaises(refusal):
                    self.save(self.moved(view), {**view, "bubbles": not view["bubbles"]} if flipped else view, proof)
                self.assertEqual((self.hub.sso_proof_file().read_bytes(), self.enforced()), (proofs, (CLIENT_ID, 401)))
        view = self.hub.settings.get()
        self.save(self.moved(view), view, self.signed(self.moved(view), view))
        self.assertEqual(self.enforced(), (MOVED, 401))


if __name__ == "__main__":
    unittest.main()
