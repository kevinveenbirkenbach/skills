from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import time
import unittest

from hub_case import HubCase
from hub_support import Key, b64, hostkey, key
from kvb_orchestrator import agentaccess, agentkeys
from kvb_orchestrator.externalagents import AccessDesk
from kvb_orchestrator.hostpair import BEFORE_START, HostDesk

CLOSED = dict.fromkeys(agentaccess.AREAS, "none")
SETTLED = agentkeys.WINDOW + 1
WIDE_MAIN = "\U0000ff2d\U0000ff41\U0000ff49\U0000ff4e"


def raw_text(signer: Key) -> str:
    return b64(signer.spki[-32:])


class ExternalCase(HubCase):
    """Args:
        agent: an external principal with its own Ed25519 key pair, agent_key.
    """

    def setUp(self):
        super().setUp()
        self.restart(SETTLED)
        self.sessions({})
        self.signer = self.pin()
        self.agent_key = key(-8, "external-agent")
        self.agent = self.person("Ext Agent", "external", ["guest"])

    def person(self, name: str, scope: str, roles: list[str]) -> str:
        return self.httpd.hub.humans.add({"name": name, "github": "", "openproject": "", "matrix": "", "proof": None, "created_ts": time.time(), "scope": scope, "roles": roles})["id"]

    def sheet_signed(self, path: str, fields: dict) -> tuple[int, bytes]:
        status, _, body = self.post_json(f"{path}/sign", fields, self.guard(self.host))
        if status != 200:
            return status, body
        proof = self.signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json(path, {**fields, "proof": proof}, self.guard(self.host))
        return status, body

    def access_fields(self, principal: str, signer: Key, channels: tuple[list[str], list[str]], scopes: dict, assignable: bool, name: str = "") -> dict:
        """Args:
            name: the radio name; "" for the principal's own name.
        """
        return {"principal": principal, "name": name or self.httpd.hub.humans.get(principal)["name"], "key": raw_text(signer), "read": channels[0], "post": channels[1], "scopes": {**CLOSED, **scopes}, "assignable": assignable}

    def access(self, principal: str, signer: Key, channels: tuple[list[str], list[str]], scopes: dict, assignable: bool, name: str = "") -> None:
        status, body = self.sheet_signed("/api/externals/access", self.access_fields(principal, signer, channels, scopes, assignable, name))
        self.assertEqual(status, 200, body)

    def issue(self, principal: str) -> str:
        token = b64(os.urandom(32))
        status, body = self.sheet_signed("/api/externals/token", {"principal": principal, "token": hashlib.sha256(token.encode("ascii")).hexdigest()})
        self.assertEqual(status, 200, body)
        return token

    def grant(self, principal: str, signer: Key, channels: tuple[list[str], list[str]], scopes: dict, assignable: bool) -> tuple[str, str, Key]:
        """Returns:
            (principal, token, signer): what the principal holds to call.
        """
        self.access(principal, signer, channels, scopes, assignable)
        return principal, self.issue(principal), signer

    def headers(self, path: str, body: bytes, auth: tuple, stamp: str, nonce: str) -> dict[str, str]:
        """Args:
            auth: (principal, token, signer); a None token or signer sends
                no Authorization or no signature headers.

        Returns:
            The headers of a principal request; the signature covers method,
            target, principal, time and nonce, one per line, then the exact
            body bytes.
        """
        principal, token, signer = auth
        found = {"Host": self.host, "Content-Type": "application/json", "X-Kvb-Principal": principal}
        if token:
            found["Authorization"] = f"Bearer {token}"
        if signer:
            data = f"POST\n{path}\n{principal}\n{stamp}\n{nonce}\n".encode("ascii") + body
            found.update({"X-Kvb-Principal-Time": stamp, "X-Kvb-Principal-Nonce": nonce, "X-Kvb-Principal-Signature": b64(signer.sign(data))})
        return found

    def send(self, path: str, payload: object, auth: tuple) -> tuple[int, dict, bytes]:
        body = json.dumps(payload).encode()
        return self.call("POST", path, body, self.headers(path, body, auth, str(int(time.time())), b64(os.urandom(16))))

    def rest(self, name: str, arguments: dict, auth: tuple) -> tuple[int, object]:
        status, _, body = self.send(f"/principal/api/{name}", arguments, auth)
        return status, json.loads(body) if status == 200 else body.decode().strip()

    def mcp(self, method: str, params: dict, auth: tuple) -> dict:
        status, _, body = self.send("/principal/mcp", {"jsonrpc": "2.0", "id": next(self.ids), "method": method, "params": params}, auth)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def tool_call(self, name: str, arguments: dict, auth: tuple) -> dict:
        return self.mcp("tools/call", {"name": name, "arguments": arguments}, auth)["result"]

    def row(self, principal: str) -> dict:
        status, _, body = self.get("/api/externals")
        self.assertEqual(status, 200, body)
        return next(entry for entry in json.loads(body)["principals"] if entry["id"] == principal)

    def restart(self, ago: int) -> None:
        """Args:
            ago: how many seconds before now the restarted hub started.
        """
        self.httpd.hub = dataclasses.replace(self.httpd.hub, access_desk=AccessDesk(started=int(time.time()) - ago))

    def sessions(self, records: dict | None, age: float = 0) -> None:
        """Args:
            records: the session records of the host snapshot by session id;
                None removes the snapshot.
            age: how many seconds before now the host wrote it.
        """
        path = self.httpd.hub.agent_sessions
        if records is None:
            path.unlink(missing_ok=True)
            return
        path.write_text(json.dumps({"written": time.time() - age, "sessions": records}), encoding="utf-8")

    def acl_principals(self) -> set[str]:
        path = self.council / self.httpd.hub.radio_acl().FILE
        return set(json.loads(path.read_text(encoding="utf-8"))["principals"]) if path.exists() else set()

    def radio_calls(self) -> list[list[str]]:
        return [args for script, args in self.scripts.calls if script.endswith("radio.py")]

    def refusals(self) -> list[dict]:
        return [{**json.loads(row["payload"]), "item": row["item"]} for row in self.httpd.hub.audit.rows() if row["kind"] == "principal.refused"]


class TestPrincipalSheet(ExternalCase):
    def test_one_signature_registers_the_name_key_acl_and_scopes_and_the_sheet_shows_the_fingerprint(self):
        self.access(self.agent, self.agent_key, (["newsletter"], ["post", "newsletter"]), {"rasci": "read"}, False, "Hermes Node")
        row = self.row(self.agent)
        raw = self.agent_key.spki[-32:]
        self.assertEqual((row["key"], row["fingerprint"].replace(" ", "")), (raw_text(self.agent_key), hashlib.sha256(raw).hexdigest()[:32]))
        self.assertEqual((row["kind"], row["radio"], row["read"], row["post"], row["scopes"], row["signed"], row["issued"]),
                         ("external-agent", "Hermes Node", ["newsletter"], ["post", "newsletter"], {**CLOSED, "rasci": "read"}, True, False))
        self.assertEqual(len(self.httpd.hub.audit.item_rows(f"principal.access:{self.agent}")), 1)

    def test_unsigned_principals_are_closed_and_not_assignable_in_the_row_and_its_offers_alike(self):
        inside = self.person("Alma Inside", "internal", ["guest"])
        outside, internal = self.row(self.agent), self.row(inside)
        for row in (outside, internal):
            self.assertEqual((row["read"], row["post"], row["scopes"], row["signed"], row["issued"], row["key"]), ([], [], CLOSED, False, False, ""))
            self.assertEqual((row["assignable"], row["offers"]), (False, []))
        self.assertEqual((outside["external"], internal["external"]), (True, False))
        self.assertEqual((outside["radio"], internal["radio"]), ("Ext Agent", "Alma Inside"))

    def test_negative_control_a_signed_assignable_principal_is_assignable_in_the_row_and_its_offers_alike(self):
        self.access(self.agent, self.agent_key, ([], []), {}, True)
        row = self.row(self.agent)
        self.assertEqual((row["assignable"], row["offers"]), (True, [agentaccess.ASSIGN]))

    def test_every_principal_needs_its_own_key(self):
        inside = self.person("Alma Inside", "internal", ["guest"])
        for principal in (self.agent, inside):
            with self.subTest(principal=principal):
                fields = {**self.access_fields(principal, self.agent_key, ([], []), {}, False), "key": ""}
                self.assertEqual(self.sheet_signed("/api/externals/access", fields)[0], 400)
        other = self.person("Other Agent", "external", ["guest"])
        self.access(other, self.agent_key, ([], []), {}, False)
        status, body = self.sheet_signed("/api/externals/access", self.access_fields(self.agent, self.agent_key, ([], []), {}, False))
        self.assertEqual(status, 400, body)
        self.assertEqual((self.row(self.agent)["signed"], self.row(other)["key"]), (False, raw_text(self.agent_key)))

    def test_a_radio_name_a_live_or_registered_agent_the_operator_or_another_principal_holds_is_refused_in_any_case(self):
        self.claim("aaaa1111", "Main")
        self.httpd.hub.names.observe([("bbbb2222", "Stage", None, "claim")], time.time())
        other = self.person("Other Agent", "external", ["guest"])
        self.access(other, key(-8, "external-other"), ([], []), {}, False, "Hermes")
        for name in ("main", "MAIN", "Main (chair)", "Main session", "stage", "Operator", "hermes"):
            with self.subTest(name=name):
                self.assertEqual(self.sheet_signed("/api/externals/access", self.access_fields(self.agent, self.agent_key, ([], []), {}, False, name))[0], 400)
        self.assertFalse(self.row(self.agent)["signed"])

    def test_a_live_or_registered_agent_name_in_a_width_or_compatibility_form_holds_its_plain_form(self):
        self.claim("aaaa1111", WIDE_MAIN)
        self.httpd.hub.names.observe([("bbbb2222", "\N{LATIN SMALL LETTER LONG S}tage", None, "claim")], time.time())
        for name in ("Main", "stage"):
            with self.subTest(name=name):
                self.assertEqual(self.sheet_signed("/api/externals/access", self.access_fields(self.agent, self.agent_key, ([], []), {}, False, name))[0], 400)
        self.access(self.agent, self.agent_key, ([], []), {}, False, "Hermes Node")
        self.assertEqual(self.row(self.agent)["radio"], "Hermes Node")

    def test_a_proof_over_other_fields_or_none_stores_nothing(self):
        fields = self.access_fields(self.agent, self.agent_key, ([], ["newsletter"]), {}, False)
        status, _, body = self.post_json("/api/externals/access/sign", fields, self.guard(self.host))
        proof = self.signer.proof(json.loads(body)["payload"], self.origin)
        for changed in ({"post": ["newsletter", "broadcast"]}, {"name": "Other Name"}):
            with self.subTest(changed=changed):
                status, _, body = self.post_json("/api/externals/access", {**fields, **changed, "proof": proof}, self.guard(self.host))
                self.assertEqual(status, 400, body)
        status, _, body = self.post_json("/api/externals/access", {**fields, "proof": None}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertFalse(self.row(self.agent)["signed"])

    def test_a_file_written_back_from_before_a_change_or_tampered_grants_nothing(self):
        auth = self.grant(self.agent, self.agent_key, ([], ["newsletter"]), {}, False)
        before = self.httpd.hub.access_file().read_bytes()
        self.access(self.agent, self.agent_key, ([], []), {}, False)
        self.httpd.hub.access_file().write_bytes(before)
        self.restart(SETTLED)
        self.assertEqual(self.rest("radio_post", {"class": "newsletter", "text": "hello"}, auth)[0], 401)
        self.assertFalse(self.row(self.agent)["signed"])
        self.access(self.agent, self.agent_key, ([], ["newsletter"]), {}, False)
        stored = json.loads(self.httpd.hub.access_file().read_text(encoding="utf-8"))
        stored["principals"][self.agent]["access"]["item"]["post"] = ["newsletter", "broadcast"]
        self.httpd.hub.access_file().write_text(json.dumps(stored), encoding="utf-8")
        self.restart(SETTLED)
        self.assertEqual(self.rest("radio_post", {"class": "newsletter", "text": "hello"}, auth)[0], 401)

    def test_a_signed_but_unconfirmed_item_of_the_same_slot_written_into_the_file_grants_nothing(self):
        wide = self.access_fields(self.agent, self.agent_key, ([], ["newsletter", "broadcast"]), {"rasci": "write"}, False)
        status, _, body = self.post_json("/api/externals/access/sign", wide, self.guard(self.host))
        self.assertEqual(status, 200, body)
        wide_item = agentaccess.access_item(self.agent, True, wide, self.httpd.hub.next_after("access", self.agent))
        wide_proof = self.signer.proof(json.loads(body)["payload"], self.origin)
        auth = self.grant(self.agent, self.agent_key, ([], ["newsletter"]), {}, False)
        stored = json.loads(self.httpd.hub.access_file().read_text(encoding="utf-8"))
        stored["principals"][self.agent]["access"] = {"item": wide_item, "proof": wide_proof}
        self.httpd.hub.access_file().write_text(json.dumps(stored), encoding="utf-8")
        self.restart(SETTLED)
        self.assertEqual(self.rest("radio_post", {"class": "broadcast", "text": "hello"}, auth)[0], 401)
        self.assertFalse(self.row(self.agent)["signed"])
        self.assertEqual(self.radio_calls(), [])

    def test_the_radio_acl_follows_the_signed_access_from_the_start_and_drops_a_principal_whose_scope_changed(self):
        path = self.council / self.httpd.hub.radio_acl().FILE
        self.grant(self.agent, self.agent_key, ([], ["newsletter"]), {}, False)
        self.assertEqual(self.acl_principals(), {self.agent})
        path.unlink()
        self.restart(SETTLED)
        self.httpd.hub.access_records()
        self.assertEqual(self.acl_principals(), {self.agent})
        status, body = self.sheet_signed("/api/humans/principal", {"id": self.agent, "scope": "internal", "roles": ["agent"]})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.acl_principals(), set())

    def test_a_signed_access_without_a_token_or_with_a_revoked_one_has_no_radio_acl_entry(self):
        self.access(self.agent, self.agent_key, ([], ["newsletter"]), {}, False)
        self.assertEqual(self.acl_principals(), set())
        self.issue(self.agent)
        self.assertEqual(self.acl_principals(), {self.agent})
        status, body = self.sheet_signed("/api/externals/token", {"principal": self.agent, "token": ""})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.acl_principals(), set())

    def test_a_state_build_that_sees_a_live_claim_of_the_name_drops_the_principal_without_its_call(self):
        self.grant(self.agent, self.agent_key, ([], ["newsletter"]), {}, False)
        self.claim("cccc3333", "Stage")
        self.snapshot()
        self.assertEqual(self.acl_principals(), {self.agent})
        self.claim("dddd4444", "ext agent")
        self.snapshot()
        self.assertEqual(self.acl_principals(), set())

    def test_the_hub_never_holds_or_shows_the_token(self):
        auth = self.grant(self.agent, self.agent_key, ([], []), {}, False)
        token = auth[1]
        self.assertTrue(self.row(self.agent)["issued"])
        for data in (self.httpd.hub.access_file().read_bytes(), self.get("/api/externals")[2], json.dumps(self.httpd.hub.audit.rows()).encode()):
            self.assertNotIn(token.encode(), data)


class TestRefusals(ExternalCase):
    def setUp(self):
        super().setUp()
        self.auth = self.grant(self.agent, self.agent_key, (["newsletter"], ["newsletter"]), {}, False)

    def test_a_signed_request_is_accepted_and_reaches_the_radio_as_the_principal(self):
        status, found = self.rest("radio_post", {"class": "newsletter", "text": "hello crew"}, self.auth)
        self.assertEqual(status, 200, found)
        self.assertEqual(self.radio_calls(), [["post", "--session", self.agent, "--principal", self.agent, "--", "hello crew"]])

    def test_negative_control_one_changed_byte_or_no_signature_is_refused_with_401_and_logged(self):
        path = "/principal/api/radio_post"
        body = json.dumps({"class": "newsletter", "text": "hello crew"}).encode()
        headers = self.headers(path, body, self.auth, str(int(time.time())), b64(os.urandom(16)))
        tampered = body.replace(b"crew", b"crow")
        self.assertEqual(self.call("POST", path, tampered, headers)[0], 401)
        unsigned = self.headers(path, body, (self.agent, self.auth[1], None), str(int(time.time())), b64(os.urandom(16)))
        status, _, answer = self.call("POST", path, body, unsigned)
        self.assertEqual(status, 401)
        self.assertEqual(self.call("POST", path, body, headers)[0], 200)
        self.assertEqual(self.radio_calls(), [["post", "--session", self.agent, "--principal", self.agent, "--", "hello crew"]])
        logged = self.refusals()
        self.assertEqual([entry["reason"] for entry in logged], [agentkeys.FORGED, agentkeys.UNSIGNED])
        for text in (json.dumps(logged), answer.decode()):
            self.assertNotIn(self.auth[1], text)
            self.assertNotIn(raw_text(self.agent_key), text)

    def test_another_principals_token_no_token_or_an_unknown_principal_is_refused(self):
        other = self.person("Other Agent", "external", ["guest"])
        _, foreign, _ = self.grant(other, key(-8, "external-other"), (["newsletter"], ["newsletter"]), {}, False)
        for auth in ((self.agent, foreign, self.agent_key), (self.agent, None, self.agent_key), ("fedcba9876543210", self.auth[1], self.agent_key), ("not-an-id", self.auth[1], self.agent_key)):
            with self.subTest(auth=auth[0]):
                self.assertEqual(self.rest("radio_post", {"class": "newsletter", "text": "hi"}, auth)[0], 401)
        self.assertEqual(self.radio_calls(), [])
        self.assertEqual({entry["item"] for entry in self.refusals()}, {f"refused:{self.agent}", "refused:unknown"})

    def test_a_flood_of_refusals_of_one_reason_is_logged_at_once_and_its_size_in_fewer_rows(self):
        unsigned = (self.agent, None, self.agent_key)
        self.assertEqual(self.rest("radio_post", {"class": "newsletter", "text": "hi"}, unsigned)[0], 401)
        self.assertEqual(len(self.refusals()), 1)
        for _ in range(7):
            self.assertEqual(self.rest("radio_post", {"class": "newsletter", "text": "hi"}, unsigned)[0], 401)
        counts = [entry["count"] for entry in self.refusals()]
        self.assertLess(len(counts), 8)
        self.assertGreaterEqual(max(counts), 4)
        self.assertEqual([count for count in counts if count & (count - 1)], [])

    def test_the_refusal_desk_writes_a_minutes_first_refusal_at_once_and_carries_what_no_row_showed(self):
        desk = AccessDesk()
        reason = ("unknown", agentkeys.UNSIGNED)
        rows = [desk.refusal(reason, now) for now in (60.0, 61.0, 119.0, 120.0, 121.0, 300.0)]
        self.assertEqual(rows, [{"count": 1, "carried": 0}, {"count": 2, "carried": 0}, None, {"count": 1, "carried": 1}, {"count": 2, "carried": 0}, {"count": 1, "carried": 0}])
        self.assertEqual(desk.refusal(("unknown", agentkeys.FORGED), 121.0), {"count": 1, "carried": 0})

    def test_a_replayed_stale_or_pre_start_request_is_refused(self):
        path = "/principal/api/radio_post"
        body = json.dumps({"class": "newsletter", "text": "once"}).encode()
        headers = self.headers(path, body, self.auth, str(int(time.time())), b64(os.urandom(16)))
        self.assertEqual(self.call("POST", path, body, headers)[0], 200)
        self.assertEqual(self.call("POST", path, body, headers)[0], 401)
        stale = self.headers(path, body, self.auth, str(int(time.time()) - agentkeys.WINDOW - 5), b64(os.urandom(16)))
        self.assertEqual(self.call("POST", path, body, stale)[0], 401)
        self.httpd.hub = dataclasses.replace(self.httpd.hub, access_desk=AccessDesk(started=int(time.time()) + 30))
        self.assertEqual(self.rest("radio_post", {"class": "newsletter", "text": "early"}, self.auth)[0], 503)
        self.assertEqual(len(self.radio_calls()), 1)

    def ahead(self) -> tuple[str, bytes, dict]:
        """Returns:
            (path, body, headers) of a request stamped agentkeys.WINDOW - 10
            seconds ahead, which the hub takes once.
        """
        path = "/principal/api/radio_post"
        body = json.dumps({"class": "newsletter", "text": "ahead"}).encode()
        headers = self.headers(path, body, self.auth, str(int(time.time()) + agentkeys.WINDOW - 10), b64(os.urandom(16)))
        self.assertEqual(self.call("POST", path, body, headers)[0], 200)
        return path, body, headers

    def test_a_future_stamped_request_taken_before_a_restart_is_refused_after_it_with_the_wait(self):
        path, body, headers = self.ahead()
        self.restart(0)
        self.assertEqual(self.call("POST", path, body, headers)[0], 503)
        self.assertEqual([entry["reason"] for entry in self.refusals()], [agentkeys.BEFORE_START])
        self.assertEqual(len(self.radio_calls()), 1)

    def test_after_a_restart_a_token_holder_without_the_key_gets_the_forgery_answer_not_the_wait(self):
        self.restart(0)
        status, _, _ = self.send("/principal/api/radio_post", {"class": "newsletter", "text": "no key"}, (self.agent, self.auth[1], key(-8, "not-the-agent")))
        self.assertEqual(status, 401)
        self.assertEqual([entry["reason"] for entry in self.refusals()], [agentkeys.FORGED])

    def test_negative_control_the_same_replay_to_a_hub_started_two_windows_ago_is_taken(self):
        path, body, headers = self.ahead()
        self.restart(2 * agentkeys.WINDOW)
        self.assertEqual(self.call("POST", path, body, headers)[0], 200)
        self.assertEqual(len(self.radio_calls()), 2)

    def test_the_host_desk_refuses_a_request_stamped_within_the_window_after_its_start_as_the_principal_desk_does(self):
        pair = self.pair_host(self.signer)
        body = json.dumps({"services": {}}).encode()
        signed = {name: [value] for name, value in hostkey.signed_headers(pair, "POST", "/api/connect/status", body, time.time()).items()}
        hubs = [dataclasses.replace(self.httpd.hub, host_desk=HostDesk(started=int(time.time()) - ago)) for ago in (0, SETTLED)]
        self.assertEqual([hub.host_refusal("POST", "/api/connect/status", signed, body) for hub in hubs], [BEFORE_START, None])

    def test_a_browser_origin_or_another_body_type_never_reaches_the_check(self):
        path = "/principal/api/radio_post"
        body = json.dumps({"class": "newsletter", "text": "hi"}).encode()
        headers = self.headers(path, body, self.auth, str(int(time.time())), b64(os.urandom(16)))
        self.assertEqual(self.call("POST", path, body, {**headers, "Origin": f"http://{self.host}"})[0], 403)
        self.assertEqual(self.call("POST", path, body, {**headers, "Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.radio_calls(), [])

    def test_a_principal_whose_scope_changed_after_signing_is_refused(self):
        inside = self.person("Alma Inside", "internal", ["guest"])
        auth = self.grant(inside, key(-8, "internal-alma"), (["newsletter"], ["newsletter"]), {}, False)
        self.assertEqual(self.rest("radio_post", {"class": "newsletter", "text": "hi"}, auth)[0], 200)
        self.assertTrue(self.httpd.hub.humans.keep_principal(inside, "external", ["guest"]))
        self.assertEqual(self.rest("radio_post", {"class": "newsletter", "text": "hi"}, auth)[0], 401)


if __name__ == "__main__":
    unittest.main()
