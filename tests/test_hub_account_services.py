from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, hostkey, key, seal
from kvb_orchestrator import connections as hub_connections

connections = importlib.import_module("connections")
client_signing = importlib.import_module("signing")
client_verifier = importlib.import_module("verifier")

TEMPLATES = HUB / "templates"
SERVER = "https://matrix.example"
GITHUB = "https://github.com"
MATRIX_TOKEN = "syt_matrix_token_1234567890"
GITHUB_TOKEN = "github_pat_1234567890abcdef"
PASSWORD = "correct horse battery staple"
FLOW = "f" * 43
DIGEST = "d" * 64
NODE = """
const C = require(process.argv[1]);
const now = 1000;
const all = {services: {matrix: {connected: true, account: "@me:matrix.example", expiry: null, reason: "", method: "token"},
  openproject: {connected: true, account: "kevin", expiry: now + 600, reason: "", method: "oauth"},
  github: {connected: true, account: "octo", expiry: null, reason: "", method: "token"}}, gravatar: "me@example.org", t: now};
const none = {services: {matrix: {connected: false, reason: "the host client kvb-orchestrator-connections has not reported yet"},
  openproject: {connected: false, reason: "no OpenProject credential in the Secret Service"}, github: {connected: false, reason: "no GitHub token"}}, gravatar: "", t: 0};
const some = {...none, services: {...none.services, matrix: all.services.matrix}};
const shape = (rows) => rows.map((row) => [row.id, row.connected, row.state, row.action]);
console.log(JSON.stringify({
  ids: C.ROWS.map(([id]) => id),
  checking: shape(C.rows(null, now, false)),
  unreadable: shape(C.rows(null, now, true)),
  none: shape(C.rows(none, now, false)),
  noneDetail: C.rows(none, now, false).map((row) => row.detail),
  some: shape(C.rows(some, now, false)),
  all: shape(C.rows(all, now, false)),
  failure: [C.failure({status: 0, text: "no answer within 8 seconds"}), C.failure({status: 500, text: "boom\\n  trace"})],
  advice: [C.advice("The hub did not answer: no answer within 8 seconds"), C.advice("HTTP 400: not signed: the payload is no approval"), C.advice("POST /login: HTTP 403 M_FORBIDDEN"), C.advice("something new")],
  address: [C.address(" matrix.infinito.nexus/ "), C.address("HTTPS://Matrix.Example"), C.address("http://op.example"), C.address("")],
  secure: [C.secure("https://matrix.infinito.nexus"), C.secure("http://op.example"), C.secure("https://op.example/?a=1"), C.secure("https://user@op.example")],
  element: [C.elementUrl("https://matrix.infinito.nexus"), C.elementUrl("https://chat.example")],
  tokenPage: C.tokenPage("op.example/"),
  github: [C.GITHUB_TOKEN_PAGE, C.GITHUB_PERMISSIONS],
  first: C.FIRST,
  verdict: {
    ok: C.verdict("matrix", all, now - 5, now, false).state,
    stale: C.verdict("matrix", {...all, t: now - 60}, now - 5, now, false).state,
    refused: C.verdict("openproject", {...none, t: now}, now - 5, now, false),
    patient: C.verdict("openproject", {...none, t: now}, now - 5, now, true).state,
    late: C.verdict("github", {...none, t: now - 600}, now - 400, now, false).state,
    unread: C.verdict("github", null, now - 5, now, false).state,
  },
}));
"""
CONFIRM_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [pageFile, connectionsFile, action] = process.argv.slice(1);
class El {
  constructor(tag, attrs, kids) { this.tag = tag; this.attrs = attrs; this.kids = kids; this.disabled = false; }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  text() { return this.kids.map((kid) => (kid instanceof El ? kid.text() : String(kid))).join(""); }
}
const build = (tag, attrs, ...kids) => new El(tag, attrs || {}, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const seen = {signed: [], sent: [], toasts: [], after: []};
const context = vm.createContext({h: build, Connections: require(connectionsFile), fail: () => [], toast: (title, lines) => seen.toasts.push([title, ...lines]),
  signedProof: async (path, fields, label, handled, expected) => { seen.signed.push({path, fields, label, expected}); return {proof: {signed: true}}; },
  sendJson: async (path, body) => { seen.sent.push({path, body}); return {ok: true, data: {message: "done"}}; }});
vm.runInContext(`${fs.readFileSync(pageFile, "utf8")}\\nthis.accountConfirm = accountConfirm;`, context);
(async () => {
  const box = context.accountConfirm({nonce: "n".repeat(43), url: "https://op.example", client_id: "infinito-hub", account: "kev\\u200bin", expires: 2000}, async (confirmed) => { seen.after.push(confirmed); });
  const buttons = box.all().filter((kid) => kid.tag === "button");
  await buttons.find((kid) => kid.attrs["data-confirm"] === action).attrs.on.click();
  console.log(JSON.stringify({text: box.all().find((kid) => kid.tag === "p").text(), buttons: buttons.map((kid) => kid.text()), ...seen}));
})();
"""
PROVE_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [passkeyFile, payload, expected, challenge] = process.argv.slice(1);
const seen = {gets: 0, toasts: []};
const bytes = new Uint8Array([1]).buffer;
const context = vm.createContext({
  window: {location: {hostname: "localhost", port: "1", pathname: "/", hash: ""}}, document: {body: null},
  navigator: {credentials: {get: async () => { seen.gets += 1; return {rawId: bytes, response: {clientDataJSON: bytes, authenticatorData: bytes, signature: bytes}}; }}},
  sendJson: async () => ({ok: true, data: {payload: JSON.parse(payload), challenge, credentials: ["AA"]}}),
  toast: (title, lines) => seen.toasts.push([title, ...lines]), fail: () => [], notice: () => null, closeNotice: () => null, promptText: (label) => label,
  btoa, atob, TextEncoder, crypto: globalThis.crypto,
});
vm.runInContext(`${fs.readFileSync(passkeyFile, "utf8")}\\nthis.signedProof = signedProof;`, context);
(async () => {
  const signed = await context.signedProof("/api/example/sign", {}, "Example", undefined, JSON.parse(expected));
  console.log(JSON.stringify({signed: Boolean(signed), ...seen}));
})();
"""


def node(script: str) -> dict:
    done = subprocess.run(["node", "-e", script, str(TEMPLATES / "connections.js")], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


def attribute_objects(source: str, tag: str) -> list[str]:
    """Returns:
        The attribute object of every h("<tag>", {...}) in source, up to its first closing brace, which suffices for
        the flat attribute objects the popup builds.
    """
    return re.findall(r'h\("' + tag + r'",\s*(\{[^}]*\})', source)


class SecretService:
    def __init__(self) -> None:
        self.items: dict[tuple[str, ...], str] = {}
        self.stored: list[tuple[list[str], str]] = []

    def run(self, argv: list[str], **options) -> subprocess.CompletedProcess:
        if argv[1] == "store":
            self.items[tuple(argv[3:])] = options["input"]
            self.stored.append((argv, options["input"]))
            return subprocess.CompletedProcess(argv, 0, "", "")
        found = self.items.get(tuple(argv[2:]))
        out = found or ""
        return subprocess.CompletedProcess(argv, 0 if found else 1, out if options.get("text") else out.encode(), "")


class Services:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict, bytes | None]] = []

    def send(self, method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, bytes]:
        self.calls.append((method, url, headers, body))
        if url == f"{SERVER}/_matrix/client/v3/login":
            sent = json.loads(body)
            return (200, json.dumps({"access_token": MATRIX_TOKEN, "user_id": "@me:matrix.example"}).encode()) if sent["password"] == PASSWORD else (403, b'{"errcode": "M_FORBIDDEN"}')
        if url == "https://api.github.com/user":
            return (200, b'{"login": "octo"}') if headers.get("Authorization") == f"Bearer {GITHUB_TOKEN}" else (401, b"{}")
        return 404, b"{}"


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPopupModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = node(NODE)

    def test_the_popup_lists_the_four_services_from_none_some_and_all_connected(self):
        found = self.found
        self.assertEqual(found["ids"], ["matrix", "openproject", "github", "gravatar"])
        self.assertEqual([row[1:] for row in found["checking"]], [[None, "Checking …", "Set up"]] * 4)
        self.assertEqual([row[0] for row in found["none"]], found["ids"])
        self.assertEqual([row[1] for row in found["none"]], [False] * 4)
        self.assertEqual([row[2] for row in found["none"][:3]], ["Not connected"] * 3)
        self.assertEqual(found["noneDetail"][1], "no OpenProject credential in the Secret Service")
        self.assertEqual([row[1] for row in found["some"]], [True, False, False, False])
        self.assertEqual([row[1] for row in found["all"]], [True] * 4)
        self.assertEqual(found["all"][1][2:], ["Connected as kevin with OAuth · expires in 10 min", "Change"])
        self.assertEqual(found["all"][3][2], "Picture of me@example.org")

    def test_a_failed_read_says_its_reason_and_the_fix_and_never_keeps_loading(self):
        found = self.found
        self.assertEqual([row[2] for row in found["unreadable"]], ["Unknown"] * 4)
        self.assertEqual(found["failure"], ["The hub did not answer: no answer within 8 seconds", "HTTP 500: boom trace"])
        self.assertIn("press Retry", found["advice"][0])
        self.assertIn("passkey did not sign", found["advice"][1])
        self.assertIn("password is wrong", found["advice"][2])
        self.assertEqual(found["advice"][3], "")

    def test_negative_control_a_disconnected_service_never_reads_connected(self):
        self.assertTrue(all(row[2] in {"Not connected", "No e-mail yet"} for row in self.found["none"]))
        self.assertTrue(all("Connected" not in row[2] for row in self.found["unreadable"]))

    def test_a_typed_homeserver_becomes_an_https_base_and_only_https_passes(self):
        found = self.found
        self.assertEqual(found["address"], ["https://matrix.infinito.nexus", "https://matrix.example", "http://op.example", ""])
        self.assertEqual(found["secure"], [True, False, False, False])

    def test_every_open_the_page_step_names_the_exact_page(self):
        found = self.found
        self.assertEqual(found["element"], ["https://element.infinito.nexus", "https://app.element.io"])
        self.assertEqual(found["tokenPage"], "https://op.example/my/access_token")
        self.assertEqual(found["github"], ["https://github.com/settings/personal-access-tokens/new", [["Issues", "Read-only"], ["Pull requests", "Read and write"], ["Contents", "Read-only"]]])
        self.assertEqual(found["first"], {"matrix": "server", "openproject": "server", "github": "create", "gravatar": "email"})

    def test_the_test_step_waits_for_a_fresh_report_of_the_host_client(self):
        verdict = self.found["verdict"]
        self.assertEqual(verdict["ok"], "ok")
        self.assertEqual(verdict["refused"], {"state": "fail", "text": "no OpenProject credential in the Secret Service"})
        self.assertEqual((verdict["patient"], verdict["late"], verdict["unread"]), ("wait", "fail", "wait"))

    def test_negative_control_a_report_older_than_the_setup_never_passes_the_test(self):
        self.assertEqual(self.found["verdict"]["stale"], "wait")

    def test_the_page_digests_the_sealed_secret_as_the_host_client_checks_it(self):
        sealed = {"v": 1, "epk": "e" * 87, "iv": "i" * 16, "ct": "c" * 40}
        script = "const C = require(process.argv[1]); C.sealedDigest(JSON.parse(process.argv[2])).then((hex) => console.log(JSON.stringify({hex})));"
        done = subprocess.run(["node", "-e", script, str(TEMPLATES / "connections.js"), json.dumps(sealed)], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(json.loads(done.stdout)["hex"], hostkey.sealed_digest(sealed))
        self.assertNotEqual(hostkey.sealed_digest({**sealed, "ct": "d" * 40}), hostkey.sealed_digest(sealed))

    def confirm_probe(self, action: str) -> dict:
        done = subprocess.run(["node", "-e", CONFIRM_PROBE, str(TEMPLATES / "page-connections.js"), str(TEMPLATES / "connections.js"), action], capture_output=True, text=True, timeout=60, check=True)
        return json.loads(done.stdout)

    def test_the_popup_asks_whether_the_signed_in_account_is_yours_and_confirm_signs_the_item_it_showed(self):
        found = self.confirm_probe("confirm")
        self.assertEqual((found["text"], found["buttons"]), ("Logged in as kev\\u{200B}in. Is this your account?", ["Cancel", "Confirm 🔑"]))
        fields = {"service": "openproject", "url": "https://op.example", "client_id": "infinito-hub", "account": "kev\u200bin", "nonce": "n" * 43}
        self.assertEqual(found["signed"], [{"path": "/api/connect/openproject/account/sign", "fields": fields, "label": "OpenProject account kev\\u{200B}in at https://op.example",
                                            "expected": [{"kind": "connect-account", **fields}]}])
        self.assertEqual(found["sent"], [{"path": "/api/connect/openproject/account", "body": {**fields, "proof": {"signed": True}}}])
        self.assertEqual(found["after"], [True])

    def prove_probe(self, payload: dict, expected: list[dict]) -> dict:
        done = subprocess.run(["node", "-e", PROVE_PROBE, str(TEMPLATES / "page-passkey.js"), json.dumps(payload), json.dumps(expected), client_signing.challenge(payload)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])
        return json.loads(done.stdout)

    def test_the_passkey_signs_only_a_payload_listing_exactly_the_items_the_page_showed(self):
        shown = {"kind": "connect-account", "service": "openproject", "url": "https://op.example", "client_id": "infinito-hub", "account": "kév\u200bin\U0001f600\x7f\n\"\\", "nonce": "n" * 43, "after": 7}
        swapped = {**shown, "account": "mallory"}
        def payload(items: list[dict]) -> dict:
            return client_signing.approval_payload([client_signing.item_hash(item) for item in items], "a" * 32, 2000000000)

        signed = self.prove_probe(payload([shown]), [shown])
        self.assertEqual((signed["signed"], signed["gets"]), (True, 1), signed)
        for name, asked in (("swapped", [swapped]), ("extra", [shown, swapped]), ("none", [])):
            with self.subTest(asked=name):
                refused = self.prove_probe(payload(asked), [shown])
                self.assertEqual((refused["signed"], refused["gets"]), (False, 0), refused)
                self.assertIn("The hub asked to sign something else.", json.dumps(refused["toasts"]))

    def test_negative_control_cancel_signs_nothing_and_asks_the_host_client_to_discard_the_sign_in(self):
        found = self.confirm_probe("cancel")
        self.assertEqual(found["signed"], [])
        self.assertEqual(found["sent"], [{"path": "/api/connect/openproject/account/cancel", "body": {"nonce": "n" * 43}}])
        self.assertEqual(found["after"], [False])


class TestPopupSource(unittest.TestCase):
    def setUp(self):
        self.page = "\n".join((TEMPLATES / name).read_text(encoding="utf-8") for name in ("page-connections.js", "hostlink.js"))

    def test_every_link_opens_its_page_in_a_new_tab_without_an_opener(self):
        links = attribute_objects(self.page, "a")
        self.assertTrue(links)
        for attrs in links:
            with self.subTest(attrs=attrs):
                self.assertIn('target: "_blank"', attrs)
                self.assertIn('rel: "noopener', attrs)
        self.assertIn('window.open(done.data.authorize, "_blank", "noopener")', self.page)

    def test_secret_inputs_are_password_fields_without_history(self):
        secret = self.page.split("const secretField = ", 1)[1].split("\n", 1)[0]
        self.assertIn('type: "password"', secret)
        self.assertIn('"data-no-history": "password"', secret)
        self.assertEqual(self.page.count("secretField("), 4)
        self.assertEqual(self.page.count('type: "password"'), 1)
        self.assertNotIn("console.", self.page)

    def test_no_icon_only_button_and_no_lasting_loading_line(self):
        self.assertNotIn("iconBtn(", self.page)
        self.assertNotIn("Loading connections", self.page)
        for attrs in attribute_objects(self.page, "button"):
            with self.subTest(attrs=attrs):
                self.assertRegex(attrs, r'title: |"data-tip": |type: "submit"')

    def test_openproject_signs_in_first_and_offers_the_token_one_link_below(self):
        signin = self.page.split("function openprojectSignin()", 1)[1].split("\n  }\n", 1)[0]
        self.assertLess(signin.index('"Sign in with OpenProject"'), signin.index('"Use an API token instead"'))
        self.assertIn("Connect with OAuth", signin)
        self.assertIn('"Connect with token"', self.page)
        self.assertIn("Connections.OAUTH_CLIENT", signin)

    def test_github_lists_the_permissions_before_the_paste_field(self):
        self.assertLess(self.page.index("function githubCreate()"), self.page.index("function githubPaste()"))
        create = self.page.split("function githubCreate()", 1)[1].split("\n  }\n", 1)[0]
        self.assertIn("Connections.GITHUB_PERMISSIONS", create)
        self.assertNotIn("secretField(", create)
        self.assertIn('sheetStep("paste")', create)

    def test_the_matrix_homeserver_is_a_typeable_prefilled_field(self):
        server = self.page.split("function serverStep(service)", 1)[1].split("\n  }\n", 1)[0]
        self.assertIn("Connections.MATRIX_HOMESERVER", server)
        self.assertNotIn("readonly", server)
        self.assertNotIn("disabled", server)
        self.assertIn("novalidate: true", self.page)

    def test_negative_control_the_link_check_catches_a_link_without_a_new_tab(self):
        broken = self.page.replace('target: "_blank", rel: "noopener noreferrer", ', "", 1)
        self.assertTrue(any('target: "_blank"' not in attrs for attrs in attribute_objects(broken, "a")))


class TestHostClientServices(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.secrets = SecretService()
        run = mock.patch("subprocess.run", side_effect=self.secrets.run)
        run.start()
        self.addCleanup(run.stop)
        self.args = argparse.Namespace(secret_tool=Path("/usr/bin/secret-tool"), openproject=self.base / "openproject.json", matrix=self.base / "matrix.json")

    def job(self, service: str, method: str, secret: str, url: str, account: str = "", nonce: str = FLOW) -> dict:
        """Returns:
            The job as opened_job() hands it on: the secret opened and the
            digest of its sealed form, which the signed item names.
        """
        return {"service": service, "method": method, "item": hub_connections.connect_item(method, url, DIGEST, service, account, nonce), "secret": secret, "digest": DIGEST}

    def test_a_matrix_token_is_stored_on_stdin_and_the_homeserver_written(self):
        job = self.job("matrix", "token", MATRIX_TOKEN, SERVER)
        self.assertIsNone(connections.item_problem(job))
        connections.connect_job(job, self.args, Services().send, 1000.0)
        argv, given = self.secrets.stored[0]
        self.assertEqual((argv[3:], given), (["service", "kvb-orchestrator", "account", "matrix"], MATRIX_TOKEN))
        self.assertNotIn(MATRIX_TOKEN, " ".join(argv))
        self.assertEqual(json.loads(self.args.matrix.read_text())["homeserver"], SERVER)
        self.assertEqual(self.args.matrix.stat().st_mode & 0o777, 0o600)

    def test_a_matrix_password_signs_in_once_and_only_the_token_is_kept(self):
        job = self.job("matrix", "password", PASSWORD, SERVER, "me")
        self.assertIsNone(connections.item_problem(job))
        stub = Services()
        said = connections.connect_job(job, self.args, stub.send, 1000.0)
        self.assertIn("password was not kept", said)
        self.assertEqual([value for _, value in self.secrets.stored], [MATRIX_TOKEN])
        self.assertFalse(any(PASSWORD in " ".join(argv) for argv, _ in self.secrets.stored))
        self.assertNotIn(PASSWORD, self.args.matrix.read_text())
        self.assertEqual(json.loads(stub.calls[0][3])["identifier"], {"type": "m.id.user", "user": "me"})

    def test_a_wrong_password_stores_nothing_and_names_only_the_errcode(self):
        job = self.job("matrix", "password", "wrong password", SERVER, "me")
        with self.assertRaises(connections.Refused) as caught:
            connections.connect_job(job, self.args, Services().send, 1000.0)
        self.assertEqual(self.secrets.stored, [])
        self.assertIn("M_FORBIDDEN", str(caught.exception))
        self.assertNotIn("wrong password", str(caught.exception))

    def test_a_github_token_goes_under_the_key_of_the_repos_menu_and_names_its_login(self):
        job = self.job("github", "token", GITHUB_TOKEN, GITHUB)
        self.assertIsNone(connections.item_problem(job))
        connections.connect_job(job, self.args, Services().send, 1000.0)
        self.assertEqual(self.secrets.stored[0][0][2:], ["--label=pkgmgr-github", "service", "pkgmgr:github", "username", "github.com|-"])
        self.assertEqual(connections.github_state(self.args.secret_tool, Services().send), {"connected": True, "account": "octo", "expiry": None, "reason": "", "method": "token"})

    def test_github_without_a_token_says_where_to_set_it_up(self):
        state = connections.github_state(self.args.secret_tool, Services().send)
        self.assertEqual((state["connected"], state["reason"]), (False, connections.NO_GITHUB))

    def test_negative_control_jobs_that_do_not_match_their_signed_item_are_refused(self):
        password = self.job("matrix", "password", PASSWORD, SERVER, "me")
        self.assertIn("not the one", connections.item_problem({**password, "digest": "e" * 64}))
        self.assertIn("another service", connections.item_problem({**self.job("github", "token", GITHUB_TOKEN, GITHUB), "service": "matrix"}))
        elsewhere = self.job("github", "token", GITHUB_TOKEN, "https://evil.example")
        self.assertIn("github.com only", connections.item_problem(elsewhere))
        no_user = {**password, "item": {key: value for key, value in password["item"].items() if key != "account"}}
        self.assertIsNotNone(connections.item_problem(no_user))
        self.assertEqual(self.secrets.stored, [])

    def test_negative_control_the_host_client_refuses_a_secret_of_another_nonce_or_the_plain_sha256(self):
        password = self.job("matrix", "password", PASSWORD, SERVER, "me")
        plain = {**password, "item": {**password["item"], "credential": hashlib.sha256(PASSWORD.encode()).hexdigest()}}
        self.assertIn("not the one", connections.item_problem(plain))
        no_nonce = {**password, "item": {key: value for key, value in password["item"].items() if key != "nonce"}}
        self.assertIsNotNone(connections.item_problem(no_nonce))
        pair = hostkey.generated()
        sealed = seal(hostkey.public_of(pair)["seal"], PASSWORD, f"secret:{FLOW}")
        job = {**password, "sealed": sealed, "item": {**password["item"], "credential": hostkey.sealed_digest(sealed)}}
        opened = connections.opened_job({key: value for key, value in job.items() if key not in ("secret", "digest")}, pair)
        self.assertIsNone(connections.item_problem(opened))
        with self.assertRaises(connections.Refused):
            connections.opened_job({**job, "item": {**job["item"], "nonce": "m" * 43}}, pair)


class TestAccountServicesHub(HubCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        self.pair = self.pair_host(self.signer)
        self.secrets = SecretService()
        self.secrets.items[tuple(hostkey.KEYRING)] = hostkey.exported(self.pair)

    def signed(self, path: str, fields: dict, sent: dict, signer) -> tuple[int, bytes]:
        status, _, body = self.post_json(f"{path}/sign", fields, self.guard(self.host))
        if status != 200:
            return status, body
        proof = signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json(path, {**sent, "proof": proof}, self.guard(self.host))
        return status, body

    def jobs(self) -> list[dict]:
        status, _, body = self.host_call(self.pair, "GET", "/api/connect/jobs")
        self.assertEqual(status, 200, body)
        return json.loads(body)["jobs"]

    def sealed(self, secret: str, nonce: str) -> dict:
        return self.sealed_for(self.pair, secret, f"secret:{nonce}")

    def cycle(self, services: Services) -> dict:
        args = argparse.Namespace(secret_tool=Path("/usr/bin/secret-tool"), openproject=Path(self.state) / "host-openproject.json", matrix=Path(self.state) / "host-matrix.json")
        trust = client_verifier.Trust(approvers=self.approvers, replay=Path(self.state) / "client-replay.json", origin=client_signing.origin_of(self.port))

        def whoami(request, timeout):
            return 200, b'{"user_id": "@me:matrix.example"}'

        with mock.patch("subprocess.run", side_effect=self.secrets.run), mock.patch.object(connections.matrix, "opened", whoami):
            return connections.cycle(f"http://127.0.0.1:{self.port}", args, trust, services.send, time.time())

    def stored(self) -> list[str]:
        return [value for argv, value in self.secrets.stored if tuple(argv[3:]) != tuple(hostkey.KEYRING)]

    def secret_on_disk(self, secret: str) -> bool:
        return any(secret.encode() in path.read_bytes() for path in self.state.rglob("*") if path.is_file())

    def test_the_connections_read_answers_every_service_and_its_state_when_nothing_is_stored(self):
        status, _, body = self.get("/api/connections")
        self.assertEqual(status, 200, body)
        view = json.loads(body)
        self.assertEqual(set(view["services"]), {"matrix", "openproject", "github"})
        for name, row in view["services"].items():
            with self.subTest(service=name):
                self.assertEqual(set(row), {"connected", "account", "expiry", "reason", "method"})
                self.assertFalse(row["connected"])
        self.assertIn("has not reported yet", view["services"]["matrix"]["reason"])
        self.assertEqual(view["defaults"], {"matrix": "https://matrix.infinito.nexus", "client_id": "infinito-hub"})
        self.assertIn("gravatar", view)

    def nonce(self) -> str:
        return secrets.token_urlsafe(32)

    def github(self, signer, nonce: str, token: str = GITHUB_TOKEN, digest: str | None = None, sent_nonce: str | None = None) -> tuple[int, bytes]:
        """Args:
            digest: what the sign step names, the digest of the sealed token
                when None.
            sent_nonce: the nonce the connect step names, nonce when None.
        """
        sealed = self.sealed(token, sent_nonce or nonce)
        fields = {"service": "github", "url": GITHUB, "nonce": nonce, "digest": digest or hostkey.sealed_digest(sealed)}
        return self.signed("/api/connect/token", fields, {**fields, "nonce": sent_nonce or nonce, "sealed": sealed}, signer)

    def login(self, nonce: str, password: str = PASSWORD, user: str = "me", signer=None, digest: str | None = None) -> tuple[int, bytes]:
        sealed = self.sealed(password, nonce)
        fields = {"url": SERVER, "user": "me", "nonce": nonce, "digest": digest or hostkey.sealed_digest(sealed)}
        return self.signed("/api/connect/matrix/login", fields, {**fields, "user": user, "sealed": sealed}, signer or self.signer)

    def test_a_signed_github_token_waits_sealed_in_memory_for_the_host_client_once(self):
        nonce = self.nonce()
        status, body = self.github(self.signer, nonce)
        self.assertEqual((status, json.loads(body)["status"]), (200, "queued"), body)
        [job] = self.jobs()
        self.assertEqual((job["service"], job["method"], job["item"]["credential"], job["item"]["url"], job["item"]["nonce"]), ("github", "token", hostkey.sealed_digest(job["sealed"]), GITHUB, nonce))
        self.assertEqual(hostkey.opened(self.pair, job["sealed"], f"secret:{nonce}"), GITHUB_TOKEN)
        self.assertNotIn(GITHUB_TOKEN, json.dumps(job))
        self.assertEqual(self.jobs(), [])
        self.assertFalse(self.secret_on_disk(GITHUB_TOKEN))
        self.assertFalse(self.secret_on_disk(nonce))
        self.assertFalse(self.secret_on_disk(job["item"]["credential"]))

    def test_negative_control_an_unsigned_foreign_or_misplaced_token_is_never_queued(self):
        nonce = self.nonce()
        sealed = self.sealed(GITHUB_TOKEN, nonce)
        digest = hostkey.sealed_digest(sealed)
        unsigned = {"service": "github", "url": GITHUB, "nonce": self.nonce(), "digest": digest, "sealed": sealed, "proof": None}
        self.assertEqual(self.post_json("/api/connect/token", unsigned, self.guard(self.host))[0], 400)
        for fields in ({"service": "github", "url": "https://evil.example", "nonce": nonce, "digest": digest}, {"service": "gitlab", "url": GITHUB, "nonce": nonce, "digest": digest},
                       {"service": "matrix", "url": "http://matrix.example", "nonce": nonce, "digest": digest}):
            with self.subTest(fields=fields):
                self.assertEqual(self.post_json("/api/connect/token/sign", fields, self.guard(self.host))[0], 400)
        stranger = self.nonce()
        status, body = self.github(key(-8, "stranger"), stranger)
        self.assertEqual(status, 400, body)
        self.assertEqual(self.post_json("/api/connect/token", unsigned, {"Host": self.host})[0], 403)
        self.assertEqual(self.jobs(), [])

    def test_negative_control_a_digest_of_another_seal_or_the_plain_sha256_is_never_queued(self):
        other = self.nonce()
        another = hostkey.sealed_digest(self.sealed("another-token-123", other))
        status, body = self.github(self.signer, other, digest=another)
        self.assertEqual(status, 400, body)
        self.assertIn(b"digest", body)
        plain = self.nonce()
        self.assertEqual(self.github(self.signer, plain, digest=hashlib.sha256(GITHUB_TOKEN.encode()).hexdigest())[0], 400)
        login = self.nonce()
        self.assertEqual(self.login(login, digest=hashlib.sha256(PASSWORD.encode()).hexdigest())[0], 400)
        first, second = self.nonce(), self.nonce()
        status, body = self.github(self.signer, first, sent_nonce=second)
        self.assertEqual(status, 400, body)
        self.assertEqual(self.jobs(), [])

    def test_negative_control_a_reused_nonce_is_refused(self):
        nonce = self.nonce()
        sealed = self.sealed(GITHUB_TOKEN, nonce)
        digest = hostkey.sealed_digest(sealed)
        self.assertEqual(self.signed("/api/connect/token", {"service": "github", "url": GITHUB, "nonce": nonce, "digest": digest},
                                     {"service": "github", "url": GITHUB, "nonce": nonce, "digest": digest, "sealed": sealed}, self.signer)[0], 200)
        self.assertEqual(len(self.jobs()), 1)
        self.assertEqual(self.post_json("/api/connect/token/sign", {"service": "github", "url": GITHUB, "nonce": nonce, "digest": digest}, self.guard(self.host))[0], 400)
        sent = {"service": "github", "url": GITHUB, "nonce": nonce, "digest": digest, "sealed": sealed, "proof": None}
        self.assertEqual(self.post_json("/api/connect/token", sent, self.guard(self.host))[0], 400)
        self.assertEqual(self.jobs(), [])

    def test_negative_control_a_setup_whose_approval_expired_is_refused(self):
        nonce = self.nonce()
        sealed = self.sealed(GITHUB_TOKEN, nonce)
        fields = {"service": "github", "url": GITHUB, "nonce": nonce, "digest": hostkey.sealed_digest(sealed)}
        status, _, body = self.post_json("/api/connect/token/sign", fields, self.guard(self.host))
        self.assertEqual(status, 200, body)
        proof = self.signer.proof(json.loads(body)["payload"], self.origin)
        with mock.patch("time.time", return_value=time.time() + hub_connections.FLOW_SECONDS + 901):
            status, _, body = self.post_json("/api/connect/token", {**fields, "sealed": sealed, "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertIn(b"expired", body)
        self.assertEqual(self.jobs(), [])

    def test_a_matrix_sign_in_round_trip_keeps_only_the_token(self):
        nonce = self.nonce()
        status, body = self.login(nonce)
        self.assertEqual((status, json.loads(body)["status"]), (200, "queued"), body)
        digest = next(iter(self.httpd.hub.connects.jobs.values()))["item"]["credential"]
        self.assertFalse(self.secret_on_disk(PASSWORD))
        self.assertFalse(self.secret_on_disk(digest))
        self.assertNotIn(PASSWORD, json.dumps(list(self.httpd.hub.connects.jobs.values())))
        reported = self.cycle(Services())
        self.assertEqual((reported["matrix"]["connected"], reported["matrix"]["account"]), (True, "@me:matrix.example"), reported)
        self.assertEqual(self.stored(), [MATRIX_TOKEN])
        status, _, body = self.get("/api/connections")
        view = json.loads(body)
        self.assertEqual((view["services"]["matrix"]["connected"], view["services"]["github"]["connected"]), (True, False))
        self.assertNotIn(MATRIX_TOKEN.encode(), body)
        self.assertNotIn(PASSWORD.encode(), body)

    def test_negative_control_a_password_other_than_the_signed_one_or_another_user_is_refused(self):
        nonce = self.nonce()
        self.assertEqual(self.login(nonce, password="another password", digest=hostkey.sealed_digest(self.sealed(PASSWORD, nonce)))[0], 400)
        nonce = self.nonce()
        self.assertEqual(self.login(nonce, user="you")[0], 400)
        self.assertEqual(self.post_json("/api/connect/matrix/login/sign", {"url": SERVER, "user": "me" + chr(0x202E), "nonce": self.nonce(), "digest": DIGEST}, self.guard(self.host))[0], 400)
        self.assertEqual(self.jobs(), [])
        self.assertEqual(self.stored(), [])

    def test_the_paired_host_client_may_report_github_and_nobody_else(self):
        report = {"services": {"github": {"connected": True, "account": "octo", "expiry": None, "reason": "", "method": "token"}}}
        self.assertEqual(self.post_json("/api/connect/status", report, self.client())[0], 403)
        self.assertEqual(self.host_call(hostkey.generated(), "POST", "/api/connect/status", report)[0], 403)
        status, _, body = self.host_call(self.pair, "POST", "/api/connect/status", report)
        self.assertEqual(status, 200, body)
        view = json.loads(self.get("/api/connections")[2])
        self.assertEqual((view["services"]["github"]["connected"], view["services"]["github"]["account"]), (True, "octo"))
        self.assertEqual(self.host_call(self.pair, "POST", "/api/connect/status", {"services": {"gitlab": {}}})[0], 400)


if __name__ == "__main__":
    unittest.main()
