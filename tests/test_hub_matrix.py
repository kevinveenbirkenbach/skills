"""Exercise requirement 149: Matrix messages to people as passkey-signed jobs, sent and synced by the host client against a stub homeserver."""

from __future__ import annotations

import http.server
import importlib
import json
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.parse
from pathlib import Path

import stubs
from hub_case import HubCase
from hub_support import hostkey, key, signing, verifier

matrix = importlib.import_module("matrix")
matrix_jobs = importlib.import_module("matrix_jobs")

TOKEN = "syt_c2VjcmV0_TOKENxyz123"
ME = "@op:hs.test"
ALICE = "@alice:hs.test"
MALLORY = "@mallory:hs.test"
ROOM = "!dm:hs.test"
PERSON = "0123456789abcdef"
PERSON_FIELDS = {"action": "add", "id": "", "name": "Alice", "github": "alice", "openproject": "", "matrix": ALICE}


class Stub:
    """Args:
        direct: the m.direct account data, None until a PUT stores it.
        events: the timeline events /sync returns for ROOM.
    """

    def __init__(self) -> None:
        self.direct: dict | None = None
        self.events: list[dict] = []
        self.calls: list[tuple[str, str, dict | None, str]] = []

    def answer(self, method: str, path: str, body: dict | None) -> tuple[int, dict]:
        route = urllib.parse.unquote(path.partition("?")[0]).removeprefix(matrix.API)
        if route == "/account/whoami":
            return 200, {"user_id": ME}
        if route == f"/user/{ME}/account_data/m.direct":
            if method == "PUT":
                self.direct = body
                return 200, {}
            return (404, {"errcode": "M_NOT_FOUND"}) if self.direct is None else (200, self.direct)
        if route == "/createRoom":
            return 200, {"room_id": ROOM}
        if route.startswith(f"/rooms/{ROOM}/send/m.room.message/"):
            return 200, {"event_id": "$sent1"}
        if route == "/sync":
            return 200, {"next_batch": "s2", "rooms": {"join": {ROOM: {"timeline": {"events": self.events}}}}}
        return 404, {"errcode": "M_UNRECOGNIZED"}

    def send(self, request, _timeout: float) -> tuple[int, bytes]:
        body = json.loads(request.data) if request.data else None
        self.calls.append((request.get_method(), request.full_url, body, request.get_header("Authorization")))
        status, answer = self.answer(request.get_method(), urllib.parse.urlsplit(request.full_url).path, body)
        return status, json.dumps(answer).encode()


def reply(event: str, sender: str, ts: int, body: str) -> dict:
    return {"type": "m.room.message", "event_id": event, "sender": sender, "origin_server_ts": ts, "content": {"msgtype": "m.text", "body": body}}


class TestJobShape(unittest.TestCase):
    def test_valid_and_malformed_items(self):
        good = matrix_jobs.matrix_item(PERSON, ALICE, "Hello\nsecond line")
        self.assertIsNone(matrix_jobs.matrix_problem(good))
        cases = {
            "extra key": {**good, "room": ROOM}, "wrong kind": {**good, "kind": "message"}, "bad person": {**good, "person": "alice"},
            "bad user": {**good, "user": "alice@hs"}, "uppercase localpart": {**good, "user": "@Alice:hs.test"}, "empty text": {**good, "text": "  "},
            "huge text": {**good, "text": "x" * (matrix_jobs.TEXT_LIMIT + 1)}, "bidi text": {**good, "text": "ok\u202e"}, "lone surrogate": {**good, "text": "ok\ud800"},
        }
        for name, case in cases.items():
            with self.subTest(name=name):
                self.assertIsNotNone(matrix_jobs.matrix_problem(case))


class TestRoomsAndReplies(unittest.TestCase):
    def server(self, stub: Stub) -> matrix.Homeserver:
        return matrix.Homeserver(base="https://hs.test", token=TOKEN, send=stub.send)

    def test_room_lookup_reuses_m_direct_or_creates_and_records_one(self):
        stub = Stub()
        direct = {ALICE: ["!old:hs.test"]}
        self.assertEqual(matrix.room_for(self.server(stub), ME, ALICE, direct), "!old:hs.test")
        self.assertEqual(stub.calls, [])
        direct = {}
        self.assertEqual(matrix.room_for(self.server(stub), ME, ALICE, direct), ROOM)
        self.assertEqual([(method, urllib.parse.unquote(url)) for method, url, _, _ in stub.calls], [("POST", f"https://hs.test{matrix.API}/createRoom"), ("PUT", f"https://hs.test{matrix.API}/user/{ME}/account_data/m.direct")])
        self.assertEqual(stub.calls[0][2], {"is_direct": True, "invite": [ALICE], "preset": "trusted_private_chat"})
        self.assertEqual(stub.direct, {ALICE: [ROOM]})

    def test_reply_mapping_takes_a_person_in_their_direct_room_only(self):
        floor = 1_000_000
        events = [reply("$a", ALICE, floor + 5, "Yes, on it"), reply("$b", ME, floor + 6, "my own"), reply("$c", "@eve:hs.test", floor + 7, "stranger"),
                  reply("$d", ALICE, floor - 1, "before the first run"), {"type": "m.room.member", "event_id": "$e", "sender": ALICE, "origin_server_ts": floor + 8}]
        sync = {"rooms": {"join": {ROOM: {"timeline": {"events": events}}, "!other:hs.test": {"timeline": {"events": [reply("$f", ALICE, floor + 9, "group room")]}}}}}
        found = matrix.replies(sync, ME, {ALICE}, {ALICE: [ROOM]}, floor)
        self.assertEqual(found, [{"user": ALICE, "room": ROOM, "event": "$a", "text": "Yes, on it", "ts": (floor + 5) / 1000}])

    def test_the_token_comes_from_the_keyring_and_never_shows_in_errors(self):
        with tempfile.TemporaryDirectory() as scratch:
            tool = stubs.stub("hub/matrix-secret-tool.sh", Path(scratch) / "secret-tool")
            self.assertEqual(matrix.token_of(tool), TOKEN)
            stubs.stub("exit/1.sh", tool)
            self.assertIsNone(matrix.token_of(tool))
            self.assertIsNone(matrix.token_of(Path(scratch) / "missing"))
        homeserver = Stub()
        with self.assertRaises(matrix.MatrixError) as raised:
            matrix.call(self.server(homeserver), "GET", "/nowhere?access_token=leak", None)
        self.assertNotIn(TOKEN, str(raised.exception))
        self.assertNotIn("leak", str(raised.exception))
        self.assertEqual(homeserver.calls[0][3], f"Bearer {TOKEN}")

    def test_an_errcode_that_repeats_the_token_is_not_passed_on(self):
        for code, shown in (("M_FORBIDDEN", "M_FORBIDDEN"), (TOKEN, "without a Matrix errcode"), (f"M_{TOKEN}", "without a Matrix errcode"), (7, "without a Matrix errcode")):
            with self.subTest(code=code):
                server = matrix.Homeserver("https://hs.test", TOKEN, unittest.mock.Mock(return_value=(403, json.dumps({"errcode": code}).encode())))
                with self.assertRaises(matrix.MatrixError) as raised:
                    matrix.call(server, "GET", "/sync", None)
                self.assertEqual(str(raised.exception), f"GET /sync: HTTP 403 {shown}")

    def test_only_a_sealed_homeserver_is_used(self):
        with tempfile.TemporaryDirectory() as scratch:
            config = Path(scratch) / "matrix.json"
            for url, expected in (("https://hs.test/", "https://hs.test"), ("http://127.0.0.1:8008", "http://127.0.0.1:8008"), ("http://hs.test", None), ("https://u:p@hs.test", None)):
                config.write_text(json.dumps({"homeserver": url}), encoding="utf-8")
                self.assertEqual(matrix.homeserver_of(config), expected, url)
            self.assertIsNone(matrix.homeserver_of(Path(scratch) / "missing.json"))


class TestRefusal(unittest.TestCase):
    def test_a_forged_unsigned_job_is_refused_and_a_signed_one_passes(self):
        with tempfile.TemporaryDirectory() as scratch:
            approvers, origin = Path(scratch) / "approvers.json", signing.origin_of(8099)
            signer = key(-7, "main")
            signer.pin(approvers, origin)
            trust = verifier.Trust(approvers=approvers, replay=Path(scratch) / "replay.json", origin=origin)
            item = matrix_jobs.matrix_item(PERSON, ALICE, "Hello")
            self.assertIn(matrix.REFUSED, matrix.refusal({"item": item, "proof": None}, trust, time.time()))
            payload = signing.approval_payload([signing.item_hash(item)], "a" * 32, int(time.time()) + 300)
            altered = {**item, "user": "@eve:hs.test"}
            self.assertIn(matrix.REFUSED, matrix.refusal({"item": altered, "proof": signer.proof(payload, origin)}, trust, time.time()))
            self.assertIsNone(matrix.refusal({"item": item, "proof": signer.proof(payload, origin)}, trust, time.time()))
            self.assertIn(matrix.REFUSED, matrix.refusal({"item": item, "proof": signer.proof(payload, origin)}, trust, time.time()))


class TestMatrixHub(HubCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        self.stub = Stub()
        self.trust = verifier.Trust(approvers=self.approvers, replay=self.replay / "matrix.json", origin=self.origin)
        self.sync_state = self.replay / "matrix-sync" / "state.json"
        self.base = f"http://127.0.0.1:{self.port}"
        status, _, body = self.post_json("/api/humans/sign", PERSON_FIELDS, self.guard(self.host))
        proof = self.signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json("/api/humans", {**PERSON_FIELDS, "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        self.person = json.loads(body)["id"]
        self.pair = self.pair_host(self.signer)

    def homeserver(self) -> matrix.Homeserver:
        return matrix.Homeserver(base="https://hs.test", token=TOKEN, send=self.stub.send)

    def cycle(self, ready: bool) -> None:
        matrix.cycle(matrix.Hub(self.base, self.pair), self.homeserver() if ready else None, "" if ready else matrix.NO_TOKEN, self.trust, self.sync_state)

    def send(self, text: str) -> tuple[int, bytes]:
        status, _, body = self.post_json("/api/matrix/sign", {"person": self.person, "user": ALICE, "text": text}, self.guard(self.host))
        if status != 200:
            return status, body
        proof = self.signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json("/api/matrix", {"person": self.person, "user": ALICE, "text": text, "proof": proof}, self.guard(self.host))
        return status, body

    def served(self) -> dict:
        status, _, body = self.get("/api/state")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_without_a_token_the_composer_hears_matrix_is_not_set_up(self):
        status, body = self.send("Hello")
        self.assertEqual(status, 400)
        self.assertIn(b"Matrix is not set up", body)
        self.cycle(False)
        self.assertEqual(self.served()["humans"]["matrix"]["ready"], False)
        self.assertIn("keyring", self.served()["humans"]["matrix"]["reason"])
        self.assertEqual(self.send("Hello")[0], 400)

    def test_send_and_sync_through_the_host_client(self):
        self.cycle(True)
        self.assertTrue(self.served()["humans"]["matrix"]["ready"])
        status, body = self.send("Please review PR 301")
        self.assertEqual(status, 200, body)
        self.cycle(True)
        sent = [call for call in self.stub.calls if "/send/m.room.message/" in call[1]]
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][2], {"msgtype": "m.text", "body": "Please review PR 301"})
        self.assertEqual(self.stub.direct, {ALICE: [ROOM]})
        rows = self.served()["humans"]["people"][0]["matrix"]
        self.assertEqual([(row["direction"], row["status"]) for row in rows], [("out", "sent")])
        self.stub.events = [reply("$r1", ALICE, int(time.time() * 1000) + 1000, "Done, merged")]
        self.cycle(True)
        found = [event for event in self.events("kinds=matrix")["events"] if event["ref"].get("direction") == "in"]
        self.assertEqual([(event["title"], event["text"], event["session"]) for event in found], [("Matrix reply from Alice", "Done, merged", f"person:{self.person}")])
        self.cycle(True)
        rows = self.served()["humans"]["people"][0]["matrix"]
        self.assertEqual([(row["direction"], row["text"]) for row in rows], [("out", "Please review PR 301"), ("in", "Done, merged")])
        self.assertEqual(len([event for event in self.events("kinds=matrix")["events"] if event["ref"].get("direction") == "in"]), 1)
        self.assertIn("since=s2", [call for call in self.stub.calls if "/sync" in call[1]][-1][1])
        self.assertTrue(all(call[3] == f"Bearer {TOKEN}" for call in self.stub.calls))
        self.assertNoToken()

    def assertNoToken(self) -> None:
        leaked = [path for path in self.state.rglob("*") if path.is_file() and TOKEN.encode() in path.read_bytes()]
        self.assertEqual(leaked, [])
        self.assertNotIn(TOKEN, json.dumps(self.served()))
        self.assertNotIn(TOKEN.encode(), self.get("/")[2])
        self.assertNotIn(TOKEN, self.sync_state.read_text(encoding="utf-8"))

    def test_negative_control_a_forged_unsigned_job_is_refused_on_the_host(self):
        self.cycle(True)
        item = matrix_jobs.matrix_item(self.person, ALICE, "forged")
        job = self.httpd.hub.matrix.add({"direction": "out", "person": self.person, "user": ALICE, "text": "forged", "item": item, "proof": None, "status": "queued", "output": "", "created_ts": time.time()})
        self.cycle(True)
        self.assertEqual([call for call in self.stub.calls if "/send/" in call[1]], [])
        record = self.httpd.hub.matrix.get(job["id"])
        self.assertEqual(record["status"], "refused")
        self.assertIn("no valid operator signature", record["output"])

    def test_a_matrix_id_changed_after_the_page_drew_it_is_never_signed_nor_sent(self):
        self.cycle(True)
        status, _, body = self.post_json("/api/matrix/sign", {"person": self.person, "user": ALICE, "text": "Swap"}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        proof = self.signer.proof(json.loads(body)["payload"], self.origin)
        self.httpd.hub.humans.release("matrix", ALICE)
        self.httpd.hub.humans.assign("matrix", MALLORY, self.person, None)
        status, _, body = self.post_json("/api/matrix", {"person": self.person, "user": ALICE, "text": "Swap", "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertEqual(self.post_json("/api/matrix/sign", {"person": self.person, "user": ALICE, "text": "Swap"}, self.guard(self.host))[0], 400)
        self.assertEqual(self.httpd.hub.matrix_jobs()["jobs"], [])
        self.httpd.hub.humans.release("matrix", MALLORY)
        self.httpd.hub.humans.assign("matrix", ALICE, self.person, None)
        self.assertEqual(self.send("Control")[0], 200)
        self.assertEqual(len(self.httpd.hub.matrix_jobs()["jobs"]), 1)

    def test_the_client_routes_refuse_a_page_origin(self):
        status, _, _ = self.post_json("/api/matrix/status", {"ready": True, "reason": ""}, self.guard(self.host))
        self.assertEqual(status, 403)
        status, _, _ = self.call("GET", "/api/matrix/jobs", None, self.guard(self.host))
        self.assertEqual(status, 403)

    def test_negative_control_claims_reports_status_and_replies_need_the_paired_host_key(self):
        self.assertEqual(self.send("Hello")[0], 400)
        self.cycle(True)
        status, body = self.send("Please review PR 301")
        self.assertEqual(status, 200, body)
        job = self.httpd.hub.matrix_jobs()["jobs"][0]["id"]
        stranger = hostkey.generated()
        for path, payload in ((f"/api/matrix/{job}/claim", {}), (f"/api/matrix/{job}/report", {"status": "sent", "output": "forged"}), ("/api/matrix/status", {"ready": False, "reason": "forged"}),
                              ("/api/matrix/replies", {"replies": [{"user": ALICE, "room": ROOM, "event": "$x", "text": "forged", "ts": time.time()}]})):
            with self.subTest(path=path):
                self.assertEqual(self.post_json(path, payload, self.client())[0], 403)
                self.assertEqual(self.host_call(stranger, "POST", path, payload)[0], 403)
        self.assertTrue(self.served()["humans"]["matrix"]["ready"])
        self.assertEqual(self.httpd.hub.matrix.get(job)["status"], "queued")


class TestStubHomeserverOverHttp(unittest.TestCase):
    def test_the_real_opener_talks_to_a_loopback_homeserver(self):
        stub = Stub()

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return

            def do_GET(self):
                self.reply()

            def reply(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                stub.calls.append((self.command, self.path, body, self.headers.get("Authorization")))
                status, answer = stub.answer(self.command, self.path, body)
                data = json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            server = matrix.Homeserver(base=f"http://127.0.0.1:{httpd.server_address[1]}", token=TOKEN, send=matrix.opened)
            self.assertEqual(matrix.whoami(server), ME)
            self.assertEqual(matrix.direct_rooms(server, ME), {})
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(10)
        self.assertEqual(stub.calls[0][3], f"Bearer {TOKEN}")


if __name__ == "__main__":
    unittest.main()
