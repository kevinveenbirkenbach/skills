from __future__ import annotations

import contextlib
import hashlib
import http.server
import importlib
import io
import json
import os
import shutil
import string
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator import accounts, clientfacts, humanpictures

avatars = importlib.import_module("avatars")
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff" + b"\x00" * 64
ALICE = {"action": "add", "id": "", "name": "Alice", "github": "alice", "openproject": "7", "matrix": ""}
SAMPLE = {"version": 1, "t": 1, "checked": 1, "viewer": "operator-login", "owners": [], "error": "", "skipped": "", "rate": {}, "prs": [], "issues": []}
CONNECTION = ("https://op.example", "Basic secret")


def entry(**changes: str) -> dict:
    return {**humanpictures.avatar_entry("0123456789abcdef", "Alice@Example.org ", "7", "alice"), **changes}


def missing(url: str, _headers: dict) -> bytes:
    raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)


class TestEntry(unittest.TestCase):
    def test_the_gravatar_hash_is_the_sha256_of_the_trimmed_lower_case_mail(self):
        found = entry()
        self.assertEqual(found["gravatar"], hashlib.sha256(b"alice@example.org").hexdigest())
        self.assertTrue(avatars.NAME.fullmatch(found["name"]))
        self.assertIsNone(humanpictures.avatar_entry("0123456789abcdef", "", "", ""))

    def test_a_changed_source_gets_a_fresh_file_name(self):
        other = humanpictures.avatar_entry("0123456789abcdef", "alice@example.org", "8", "alice")
        self.assertNotEqual(entry()["name"], other["name"])
        self.assertEqual(entry()["name"], humanpictures.avatar_entry("0123456789abcdef", "ALICE@example.org", "7", "Alice")["name"])


class TestChain(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "people"

    def test_sources_ask_gravatar_then_openproject_then_github(self):
        urls = [url for url, _ in avatars.sources(entry(), CONNECTION)]
        self.assertEqual(urls, [f"https://gravatar.com/avatar/{entry()['gravatar']}?s=96&d=404", "https://op.example/api/v3/users/7/avatar", "https://avatars.githubusercontent.com/alice?size=96"])
        self.assertEqual(avatars.sources(entry(), CONNECTION)[1][1], {"Authorization": "Basic secret"})

    def test_openproject_is_asked_only_while_a_connection_exists(self):
        self.assertEqual([url.split("/")[2] for url, _ in avatars.sources(entry(), None)], ["gravatar.com", "avatars.githubusercontent.com"])

    def test_a_gravatar_miss_falls_back_to_openproject_and_the_picture_is_cached_with_its_age(self):
        calls = []

        def get(url: str, headers: dict) -> bytes:
            calls.append(url.split("/")[2])
            return missing(url, headers) if "gravatar" in url else JPEG

        found = entry()
        self.assertEqual(avatars.refresh(self.out, [found], 1000.0, get, CONNECTION), ["0123456789abcdef"])
        self.assertEqual(calls, ["gravatar.com", "op.example"])
        self.assertEqual((self.out / found["name"]).read_bytes(), JPEG)
        os.utime(self.out / found["name"], (1000.0, 1000.0))
        self.assertEqual(avatars.refresh(self.out, [found], 1000.0 + avatars.REFRESH - 1, get, CONNECTION), [])
        self.assertEqual(len(calls), 2)
        self.assertEqual(avatars.refresh(self.out, [found], 1000.0 + avatars.REFRESH + 1, get, CONNECTION), ["0123456789abcdef"])

    def test_every_source_missing_leaves_a_miss_and_asks_again_only_after_the_ttl(self):
        calls = []

        def get(url: str, headers: dict) -> bytes:
            calls.append(url)
            return missing(url, headers)

        self.assertEqual(avatars.refresh(self.out, [entry()], 5000.0, get, None), [])
        self.assertEqual(len(calls), 2)
        self.assertEqual(avatars.refresh(self.out, [entry()], 5001.0, get, None), [])
        self.assertEqual(len(calls), 2)

    def test_an_older_picture_of_the_same_person_goes(self):
        self.out.mkdir()
        (self.out / "person-0123456789abcdef-ffffffffffffffff").write_bytes(PNG)
        avatars.refresh(self.out, [entry()], 0.0, lambda _url, _headers: PNG, None)
        self.assertEqual(sorted(path.name for path in self.out.iterdir()), [entry()["name"]])

    def test_negative_control_a_malformed_entry_never_reaches_a_path_or_host(self):
        good = entry()
        raw = {"avatars": [good, {**good, "name": "../../etc/passwd"}, {**good, "name": "person-0123456789abcdef-0000000000000000", "key": string.hexdigits[15::-1]},
                           {**good, "gravatar": "x" * 64}, {**good, "github": "a/b"}, {**good, "gravatar": "", "openproject": "", "github": ""}, "nope"]}
        self.assertEqual(avatars.entries(raw), ([good], 0))
        self.assertFalse(avatars.picture(b"<svg/>"))

    def test_avatars_beyond_the_wanted_limit_are_counted_as_left_out_instead_of_dropped_silently(self):
        self.assertEqual(avatars.entries({"avatars": [entry()] * avatars.WANTED_LIMIT}), ([entry()] * avatars.WANTED_LIMIT, 0))
        found, left_out = avatars.entries({"avatars": [entry()] * (avatars.WANTED_LIMIT + 3)})
        self.assertEqual((len(found), left_out), (avatars.WANTED_LIMIT, 3))

    def test_a_miss_marker_planted_as_a_link_is_refused_and_its_target_keeps_its_time(self):
        self.out.mkdir()
        target, miss = self.out.parent / "target", self.out / "marker"
        target.write_bytes(b"")
        os.utime(target, (100.0, 100.0))
        miss.symlink_to(target)
        with self.assertRaises(OSError):
            avatars.mark_miss(miss, 5000.0)
        self.assertEqual(target.stat().st_mtime, 100.0)
        plain = self.out / "plain"
        avatars.mark_miss(plain, 5000.0)
        self.assertEqual(plain.stat().st_mtime, 5000.0)

    def test_a_miss_marker_planted_as_a_fifo_is_refused_without_waiting_for_a_reader(self):
        self.out.mkdir()
        fifo = self.out / "marker"
        os.mkfifo(fifo)
        with self.assertRaises(OSError):
            avatars.mark_miss(fifo, 5000.0)
        avatars.mark_miss(self.out / "plain", 5000.0)
        self.assertEqual((self.out / "plain").stat().st_mtime, 5000.0)

    def test_a_picture_directory_that_is_a_link_is_refused_and_its_target_stays_empty(self):
        target = self.out.parent / "elsewhere"
        target.mkdir()
        self.out.symlink_to(target)
        with self.assertRaises(OSError):
            avatars.refresh(self.out, [entry()], 0.0, lambda _url, _headers: PNG, None)
        self.assertEqual(list(target.iterdir()), [])
        self.out.unlink()
        self.assertEqual(avatars.refresh(self.out, [entry()], 0.0, lambda _url, _headers: PNG, None), ["0123456789abcdef"])

    def test_the_job_exits_1_naming_the_pictures_left_out_and_0_at_the_limit(self):
        quiet = entry(openproject="")
        for count, code in ((avatars.WANTED_LIMIT, 0), (avatars.WANTED_LIMIT + 2, 1)):
            told = io.StringIO()
            argv = ["avatars", "--port", "8080", "--out", str(self.out)]
            answer = {"avatars": [quiet] * count}
            with self.subTest(count=count), mock.patch.object(sys, "argv", argv), mock.patch.object(avatars.hub_api, "call", return_value=answer), mock.patch.object(avatars, "fetch", missing), contextlib.redirect_stderr(told):
                self.assertEqual(avatars.main(), code)
            self.assertEqual(" 2 " in told.getvalue(), bool(code))

    def test_an_unmapped_participant_asks_its_own_source_only_and_a_mapped_one_none(self):
        github = humanpictures.participant_avatar({"kind": "github", "value": "bob", "person": ""})
        openproject = humanpictures.participant_avatar({"kind": "openproject", "value": "9", "person": ""})
        self.assertEqual(avatars.entries({"avatars": [github, openproject]}), ([github, openproject], 0))
        self.assertEqual([url.split("/")[2] for url, _ in avatars.sources(github, CONNECTION)], ["avatars.githubusercontent.com"])
        self.assertEqual([url.split("/")[2] for url, _ in avatars.sources(openproject, CONNECTION)], ["op.example"])
        self.assertIsNone(humanpictures.participant_avatar({"kind": "github", "value": "bob", "person": "0123456789abcdef"}))
        self.assertIsNone(humanpictures.participant_avatar({"kind": "matrix", "value": "@bob:matrix.example", "person": ""}))

    def test_an_unmapped_participant_known_only_by_an_e_mail_gets_no_source(self):
        for kind in ("claude", "git_email"):
            with self.subTest(kind=kind):
                self.assertIsNone(humanpictures.participant_avatar({"kind": kind, "value": "bob@example.org", "person": ""}))


class Redirect(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(302)
        self.send_header("Location", f"https://{avatars.HOST}/alice?size=96")
        self.end_headers()

    def log_message(self, *_):
        return


class TestRedirect(unittest.TestCase):
    def setUp(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Redirect)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/api/v3/users/7/avatar"
        proxies = mock.patch.dict(os.environ, {"no_proxy": "*", "NO_PROXY": "*"})
        proxies.start()
        self.addCleanup(proxies.stop)

    def test_the_credential_never_follows_a_redirect(self):
        with mock.patch("http.client.HTTPSConnection.connect", side_effect=AssertionError("followed")) as connect, self.assertRaises(urllib.error.HTTPError) as caught:
            avatars.fetch(self.url, {"Authorization": "Basic secret"})
        self.assertEqual(caught.exception.code, 302)
        connect.assert_not_called()

    def test_negative_control_without_a_credential_the_redirect_to_a_known_host_is_followed(self):
        with mock.patch("http.client.HTTPSConnection.connect", side_effect=OSError("offline")) as connect, self.assertRaises(OSError):
            avatars.fetch(self.url, {})
        connect.assert_called_once()


class TestOpenProjectConnection(unittest.TestCase):
    def test_openproject_is_asked_only_while_its_host_file_names_a_url_and_the_keyring_holds_a_credential(self):
        with tempfile.TemporaryDirectory() as scratch:
            config = Path(scratch) / "openproject.json"
            with mock.patch.object(avatars.openproject, "keyring_token", return_value=("op-token", "")):
                self.assertIsNone(avatars.openproject_connection(config))
                config.write_text(json.dumps({"url": "https://op.example", "projects": [], "boards": []}), encoding="utf-8")
                base, auth = avatars.openproject_connection(config)
            with mock.patch.object(avatars.openproject, "keyring_token", return_value=("", "no token")):
                self.assertIsNone(avatars.openproject_connection(config))
            with mock.patch.object(avatars.openproject, "keyring_token", return_value=("Bearer oauth-access", "")):
                self.assertEqual(avatars.openproject_connection(config), ("https://op.example", "Bearer oauth-access"))
        self.assertEqual((base, auth.split()[0]), ("https://op.example", "Basic"))
        self.assertNotIn("op-token", auth)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestInitials(unittest.TestCase):
    def test_initials_of_names_logins_and_mails(self):
        script = "(A) => ['Alice Example', 'bob', 'carol.op', 'dave@example.org', '', 'Ève Ōnal'].map(A.initials)"
        done = subprocess.run(["node", "-e", f"const A = require(process.argv[1]); console.log(JSON.stringify(({script})(A)));", str(HUB / "templates" / "humanagents.js")], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(json.loads(done.stdout), ["AE", "B", "CO", "DO", "?", "ÈŌ"])


class TestAvatarHub(HubCase):
    def setUp(self):
        super().setUp()
        (self.kept / "github").mkdir()
        (self.kept / "github" / "github.json").write_text(json.dumps(SAMPLE), encoding="utf-8")
        (self.kept / "people").mkdir()

    def signed(self, path: str, fields: dict, signer) -> tuple[int, bytes]:
        status, _, body = self.post_json(f"{path}/sign", fields, self.guard(self.host))
        self.assertEqual(status, 200, body)
        proof = signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json(path, {**fields, "proof": proof}, self.guard(self.host))
        return status, body

    def wanted(self) -> list[dict]:
        status, _, body = self.call("GET", "/api/humans/wanted", None, self.client())
        self.assertEqual(status, 200, body)
        return json.loads(body)["avatars"]

    def gravatar_asked(self) -> list[str]:
        asked = []

        def get(url: str, headers: dict) -> bytes:
            asked.append(url)
            return missing(url, headers)

        with tempfile.TemporaryDirectory() as scratch:
            avatars.refresh(Path(scratch), avatars.entries({"avatars": self.wanted()})[0], 0.0, get, None)
        return [url.split("?")[0].rsplit("/", 1)[1] for url in asked if url.split("/")[2] == "gravatar.com"]

    def test_an_unmapped_e_mail_participant_is_never_asked_for_while_a_person_mapped_to_that_e_mail_is(self):
        mail = "carol@example.org"
        self.httpd.hub.accounts.ledger.add(accounts.valid_account({"provider": "Anthropic", "email": mail, "reset": {"day": 1, "time": "12:00"}, "resubscribe": "", "autorenew": True, "limit": 1000, "note": "seat"}))
        self.assertEqual(self.participant_avatars()[mail], "")
        self.assertEqual(self.gravatar_asked(), [])
        carol = self.httpd.hub.humans.add({"name": "Carol", "github": "", "openproject": "", "matrix": "@carol:hs.test", "proof": None, "created_ts": time.time()})["id"]
        self.httpd.hub.humans.assign("git_email", mail, carol, None)
        self.assertEqual(self.gravatar_asked(), [hashlib.sha256(mail.encode("utf-8")).hexdigest()])

    def test_the_hub_serves_cached_pictures_without_any_upstream_call(self):
        signer = self.pin()
        status, body = self.signed("/api/humans", ALICE, signer)
        alice = json.loads(body)["id"]
        status, body = self.signed("/api/humans/identities", {"action": "assign", "identity": "git_email", "value": "alice@example.org", "person": alice}, signer)
        self.assertEqual(status, 200, body)
        status, body = self.signed("/api/humans/operator", {"email": "Me@Example.org"}, signer)
        self.assertEqual((status, json.loads(body)), (200, {"email": "Me@Example.org"}))
        operator, person = self.wanted()
        self.assertEqual((operator["key"], operator["gravatar"], operator["github"]), ("operator", hashlib.sha256(b"me@example.org").hexdigest(), "operator-login"))
        self.assertEqual((person["key"], person["gravatar"], person["openproject"]), (alice, hashlib.sha256(b"alice@example.org").hexdigest(), "7"))
        (self.kept / "people" / operator["name"]).write_bytes(PNG)
        (self.kept / "people" / person["name"]).write_bytes(JPEG)
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("the hub asked an upstream")), mock.patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("the hub asked an upstream")):
            for _ in range(2):
                self.assertEqual(self.get("/api/humans/operator/avatar")[::2], (200, PNG))
                self.assertEqual(self.get(f"/api/humans/{alice}/avatar")[::2], (200, JPEG))
            status, _, body = self.get("/api/state")
        humans_state = json.loads(body)["humans"]
        self.assertEqual(humans_state["operator"], {"avatar": True})
        self.assertTrue(humans_state["people"][0]["person"]["avatar"])

    def test_an_unmapped_participant_is_wanted_and_its_cached_picture_served_from_disk_only(self):
        (self.kept / "github" / "github.json").write_text(json.dumps({**SAMPLE, "issues": [{"kind": "issue", "author": "bob"}]}), encoding="utf-8")
        operator, bob = self.wanted()
        self.assertEqual((operator["key"], bob["github"], bob["key"].startswith(clientfacts.PARTICIPANT_KEY)), ("operator", "bob", True))
        self.assertEqual(avatars.entries({"avatars": [bob]}), ([bob], 0))
        self.assertEqual(self.participant_avatars()["bob"], "")
        self.assertEqual(self.get(f"/api/humans/{bob['key']}/avatar")[0], 404)
        (self.kept / "people" / bob["name"]).write_bytes(PNG)
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("the hub asked an upstream")), mock.patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("the hub asked an upstream")):
            self.assertEqual(self.get(f"/api/humans/{bob['key']}/avatar")[::2], (200, PNG))
        self.assertEqual(self.participant_avatars()["bob"], bob["key"])
        self.assertEqual(self.get(f"/api/humans/{clientfacts.PARTICIPANT_KEY}{'0' * 16}/avatar")[0], 404)
        (self.kept / "people" / bob["name"]).write_bytes(b"<svg onload=alert(1)>")
        self.assertEqual(self.get(f"/api/humans/{bob['key']}/avatar")[0], 404)
        self.assertEqual(self.participant_avatars()["bob"], "")

    def participant_avatars(self) -> dict[str, str]:
        status, _, body = self.get("/api/humans")
        self.assertEqual(status, 200, body)
        return {row["value"]: row["avatar"] for row in json.loads(body)["participants"] if not row["person"]}

    def test_the_page_csp_keeps_images_on_its_own_origin(self):
        status, headers, _ = self.get("/")
        self.assertEqual(status, 200)
        img = next(part.strip() for part in headers["content-security-policy"].split(";") if part.strip().startswith("img-src"))
        self.assertEqual(img, "img-src blob:")
        self.assertNotIn("gravatar", headers["content-security-policy"])

    def test_negative_control_without_a_cached_picture_or_a_signature_nothing_is_served_or_kept(self):
        self.assertEqual(self.get("/api/humans/operator/avatar")[0], 404)
        status, _, body = self.post_json("/api/humans/operator", {"email": "me@example.org", "proof": None}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertEqual([entry["gravatar"] for entry in self.wanted()], [""])
        status, _, body = self.post_json("/api/humans/operator/sign", {"email": "not-a-mail"}, self.guard(self.host))
        self.assertEqual(status, 400, body)


if __name__ == "__main__":
    unittest.main()
