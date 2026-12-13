from __future__ import annotations

import argparse
import base64
import dataclasses
import hashlib
import importlib
import json
import secrets
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, hostkey, key
from kvb_orchestrator import hostpair, passkeyswitch
from kvb_orchestrator import principals as hub_principals
from kvb_orchestrator.leaks import LEAK_TOOLS

connections = importlib.import_module("connections")
principals = importlib.import_module("principals")
principal_items = importlib.import_module("principal_items")
client_signing = importlib.import_module("signing")
client_verifier = importlib.import_module("verifier")

TEMPLATES = HUB / "templates"
REAL_RUN = subprocess.run
SERVER = "https://matrix.example"
OTHER_SERVER = "https://chat.example"
OPENPROJECT = "https://op.example"
ROOM_A = "!alpha:matrix.example"
ROOM_B = "!bravo:matrix.example"
ALICE_TOKEN = "syt_alice_principal_token_123456"
BOB_TOKEN = "syt_bob_principal_token_654321"
ALICE = {"action": "add", "id": "", "name": "Alice", "github": "alice", "openproject": "", "matrix": ""}
BOB = {"action": "add", "id": "", "name": "Bob", "github": "bob", "openproject": "", "matrix": ""}
PRINCIPAL_A = "0123456789abcdef"
PRINCIPAL_B = "fedcba9876543210"
HOUR = 3600
PINNED = json.dumps({"seal": "SEALKEY", "fingerprint": "ab12"})
SHEET_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [pageFile, modelFile, connectionsFile, paired, pin] = process.argv.slice(1);
class El {
  constructor(tag, attrs, kids) { this.tag = tag; this.attrs = attrs; this.kids = kids; this.value = attrs.value || ""; this.handlers = {}; this.disabled = false; }
  addEventListener(name, run) { this.handlers[name] = run; }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
}
const build = (tag, attrs, ...kids) => new El(tag, attrs || {}, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const seen = {signed: [], sent: [], toasts: []};
const view = {host: paired === "1" ? {paired: true, seal: "SEALKEY", fingerprint: "ab12"} : {paired: false, seal: "", fingerprint: ""}};
const real = require(connectionsFile);
const context = vm.createContext({h: build, PrincipalCreds: require(modelFile), toast: (title, lines) => seen.toasts.push([title, ...lines]), fail: () => [], iconBtn: () => null, btn: () => null, view,
  localStorage: {getItem: () => pin || null, setItem: () => null},
  Connections: {...real, drawNonce: () => "n".repeat(43), sealedDigest: async (sealed) => `digest(${sealed.size})`, seal: async (host, secret, purpose) => ({sealedTo: host, purpose, size: secret.length})},
  signedProof: async (path, fields, label, handled, expected) => { seen.signed.push({path, fields, expected}); return {proof: {signed: true}}; },
  sendJson: async (path, body) => { seen.sent.push({path, body}); return {ok: true, data: {}}; }, getJson: async () => ({ok: false})});
vm.runInContext(`${fs.readFileSync(pageFile, "utf8")}\\nprincipalsDom.view = view;\\nthis.credentialForm = credentialForm;`, context);
(async () => {
  const form = context.credentialForm({label: "Alice", person: {id: "0123456789abcdef"}}, async () => null);
  const fields = form.all().filter((kid) => kid.tag === "input");
  const token = fields.find((kid) => kid.attrs.name === "token");
  token.value = "syt_secret_token_value";
  await form.handlers.submit({preventDefault: () => null});
  console.log(JSON.stringify({
    inputs: fields.map((kid) => ({name: kid.attrs.name, type: kid.attrs.type, history: kid.attrs["data-history"] || null, noHistory: kid.attrs["data-no-history"] || null})),
    tokenAfter: token.value, signed: seen.signed, sent: seen.sent, toasts: seen.toasts,
  }));
})();
"""
PIN_PROBE = """
const C = require(process.argv[1]);
const [sign, seal] = process.argv.slice(2);
const store = {items: {}, getItem(name) { return this.items[name] ?? null; }, setItem(name, value) { this.items[name] = value; }};
(async () => {
  const fingerprint = await C.hostFingerprint(sign, seal);
  const view = (key) => ({host: {paired: true, seal: key, fingerprint}});
  const before = C.sealingKey(view(seal), store);
  C.pinHost(store, {seal, fingerprint});
  const resigned = C.sealingKey({host: {paired: true, seal, fingerprint: "0000 0000 0000 0000 0000 0000 0000 0000"}}, store);
  console.log(JSON.stringify({fingerprint, before, same: C.sealingKey(view(seal), store), swapped: C.sealingKey(view("OTHERSEAL"), store), resigned, none: C.sealingKey(view(seal), undefined)}));
})();
"""
CALLBACK_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [callbackFile, connectionsFile, seal, fingerprint, pin] = process.argv.slice(1);
const message = {textContent: ""};
const seen = {posted: []};
const context = vm.createContext({
  Connections: {...require(connectionsFile), seal: async (host, secret, purpose) => ({sealedTo: host, purpose, size: secret.length})},
  localStorage: {getItem: () => pin || null, setItem: () => null},
  document: {body: {dataset: {seal, fingerprint, route: "/api/connect/openproject/code", purpose: "oauth-code:st"}}, getElementById: () => message},
  window: {location: {search: "?code=code-1234567890&state=st", pathname: "/api/connect/openproject/callback"}, history: {replaceState: () => null}},
  fetch: async (route, init) => { seen.posted.push({route, body: JSON.parse(init.body)}); return {ok: true, status: 200, text: async () => JSON.stringify({message: "queued"})}; },
  URLSearchParams, JSON,
});
(async () => {
  await vm.runInContext(fs.readFileSync(callbackFile, "utf8"), context);
  console.log(JSON.stringify({message: message.textContent, ...seen}));
})();
"""
PAIR_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [pageFile, connectionsFile, sign, seal, confirmed] = process.argv.slice(1);
const items = {};
const seen = {labels: [], sent: [], toasts: []};
const context = vm.createContext({Connections: require(connectionsFile), localStorage: {getItem: (name) => items[name] ?? null, setItem: (name, value) => { items[name] = value; }},
  signedProof: async (path, fields, label) => { seen.labels.push(await label({item: {sign, seal}, payload: {}})); return {proof: {signed: true}}; }, answerBound: (derive) => ({answerBound: derive}),
  sendJson: async (path, body) => { seen.sent.push({path, body}); return confirmed === "1" ? {ok: true, data: {}} : {ok: false, status: 400, text: "refused"}; },
  toast: (title, lines) => seen.toasts.push([title, ...lines]), fail: () => []});
vm.runInContext(`${fs.readFileSync(pageFile, "utf8")}\\nthis.pairHost = pairHost;`, context);
(async () => {
  const paired = await context.pairHost("ABCD-EFGH-IJKL");
  console.log(JSON.stringify({paired, ...seen, pin: items["kvb-host-pin"] ? JSON.parse(items["kvb-host-pin"]) : null}));
})();
"""
SEAL_PROBE = """
const Connections = require(process.argv[1]);
(async () => {
  console.log(JSON.stringify(await Connections.seal(process.argv[2], process.argv[3], process.argv[4])));
})();
"""
MODEL_PROBE = """
const P = require(process.argv[1]);
const view = {principals: [{id: "a", scope: "internal", roles: ["agent"], credentials: [{service: "matrix", url: "https://m.example", state: "stored", reason: "", ts: 1},
  {service: "github", url: "https://github.com", state: "revoked", reason: "revoked by the operator", ts: 2}], grants: [{service: "matrix", target: "!r:m.example", expires: 1767225600, ts: 1}]},
  {id: "x", scope: "external", roles: ["guest"], credentials: [], grants: []}], binds: [{id: "b1", principal: "a", agent: "Skills", session: "abc"}], sessions: []};
console.log(JSON.stringify({
  rows: P.credentialRows(P.of(view, "a")).map((row) => [row.service, row.state, row.revocable]),
  grants: P.grantRows(P.of(view, "a")).map((row) => [row.label, row.until]),
  expires: P.grantExpires(1000000000000) - 1000000000,
  acting: [P.acting(P.of(view, "a")), P.acting(P.of(view, "x")), P.acting(null)],
  binds: P.sessionsOf(view, "a").binds.map((bind) => bind.id), none: P.sessionsOf(view, "x").binds.length,
  urls: [P.urlOf("github", "https://evil.example"), P.urlOf("matrix", " https://m.example/ ")],
  keys: Object.keys(P.credentialRows(P.of(view, "a"))[0]).sort(),
}));
"""


class SecretService:
    def __init__(self) -> None:
        self.items: dict[tuple[str, ...], str] = {}
        self.calls: list[list[str]] = []

    def run(self, argv: list[str], **options) -> subprocess.CompletedProcess:
        if not str(argv[0]).endswith("secret-tool"):
            return REAL_RUN(argv, **options)
        self.calls.append([str(part) for part in argv])
        verb = argv[1]
        if verb == "store":
            self.items[tuple(argv[3:])] = options["input"]
            return subprocess.CompletedProcess(argv, 0, "", "")
        if verb == "clear":
            found = self.items.pop(tuple(argv[2:]), None)
            return subprocess.CompletedProcess(argv, 0 if found is not None else 1, "", "")
        found = self.items.get(tuple(argv[2:])) or ""
        return subprocess.CompletedProcess(argv, 0 if found else 1, found if options.get("text") else found.encode(), "")


class Services:
    def __init__(self, tokens: dict[str, str]) -> None:
        self.tokens = tokens
        self.calls: list[tuple[str, str, dict, bytes | None]] = []

    def send(self, method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, bytes]:
        self.calls.append((method, url, headers, body))
        auth = headers.get("Authorization", "")
        if "/_matrix/client/v3/rooms/" in url and method == "PUT":
            return (200, b'{"event_id": "$event1"}') if auth in {f"Bearer {token}" for token in self.tokens.values()} else (401, b"{}")
        if url.startswith(f"{OPENPROJECT}/api/v3/work_packages/7") and method == "GET":
            return 200, json.dumps({"lockVersion": 3, "_links": {"project": {"href": "/api/v3/projects/12"}}}).encode()
        if url.startswith(f"{OPENPROJECT}/api/v3/work_packages/") and method in ("POST", "PATCH"):
            return 201, b"{}"
        return 404, b"{}"


def grant_proof(signer, item: dict, origin: str, later: int = 0) -> dict:
    """Args:
        later: how many seconds after now the approval counts as signed;
            the host orders grants and revocations by it.
    """
    payload = client_signing.approval_payload([client_signing.item_hash(item)], secrets.token_hex(16), int(time.time()) + 300 + later)
    return signer.proof(payload, origin)


def node(probe: str, *args: str) -> dict:
    done = subprocess.run(["node", "-e", probe, *args], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestSheetModel(unittest.TestCase):
    def test_the_sheet_lists_credentials_without_secrets_grants_with_their_end_and_binds(self):
        found = node(MODEL_PROBE, str(TEMPLATES / "principals.js"))
        self.assertEqual(found["rows"], [["matrix", "stored", True], ["openproject", "none", False], ["github", "revoked", False], ["gitea", "none", False]])
        self.assertEqual(found["grants"], [["Matrix !r:m.example", "until 2026-01-01"]])
        self.assertEqual(found["expires"], principal_items.GRANT_SECONDS)
        self.assertEqual(found["acting"], [True, False, False])
        self.assertEqual((found["binds"], found["none"]), (["b1"], 0))
        self.assertEqual(found["urls"], ["https://github.com", "https://m.example"])
        self.assertEqual(found["keys"], ["label", "revocable", "service", "state", "text", "url"])

    def test_the_token_field_is_a_password_without_history_empty_after_sending_and_only_sealed_leaves(self):
        found = node(SHEET_PROBE, str(TEMPLATES / "page-principals.js"), str(TEMPLATES / "principals.js"), str(TEMPLATES / "connections.js"), "1", PINNED)
        inputs = {row["name"]: row for row in found["inputs"]}
        self.assertEqual((inputs["token"]["type"], inputs["token"]["noHistory"], inputs["token"]["history"]), ("password", "password", None))
        self.assertEqual(inputs["url"]["history"], "principal-url")
        self.assertEqual(found["tokenAfter"], "")
        [signed] = found["signed"]
        self.assertEqual(signed["path"], "/api/principals/credential/sign")
        self.assertEqual(signed["expected"], [{"kind": "credential", **{key: signed["fields"][key] for key in ("principal", "service", "url", "nonce")}, "credential": signed["fields"]["digest"]}])
        [sent] = found["sent"]
        self.assertEqual(sent["path"], "/api/principals/credential")
        self.assertEqual(sent["body"]["sealed"], {"sealedTo": "SEALKEY", "purpose": f"secret:{'n' * 43}", "size": len("syt_secret_token_value")})
        self.assertNotIn("syt_secret_token_value", json.dumps(found["signed"]) + json.dumps(found["sent"]))

    def test_negative_control_without_a_paired_host_client_the_sheet_sends_no_secret_and_says_why(self):
        found = node(SHEET_PROBE, str(TEMPLATES / "page-principals.js"), str(TEMPLATES / "principals.js"), str(TEMPLATES / "connections.js"), "0", PINNED)
        self.assertEqual((found["signed"], found["sent"], found["tokenAfter"]), ([], [], ""))
        self.assertIn("no host client is paired", json.dumps(found["toasts"]))

    def test_negative_control_a_host_key_other_than_the_one_this_browser_pinned_or_no_pin_seals_nothing(self):
        for pin, said in ((json.dumps({"seal": "RETIREDKEY", "fingerprint": "ab12"}), "The host key changed since you paired. Pair again."), ("", "This browser has not paired the host client")):
            with self.subTest(pin=pin):
                found = node(SHEET_PROBE, str(TEMPLATES / "page-principals.js"), str(TEMPLATES / "principals.js"), str(TEMPLATES / "connections.js"), "1", pin)
                self.assertEqual((found["signed"], found["sent"]), ([], []))
                self.assertIn(said, json.dumps(found["toasts"]))

    def test_negative_control_the_page_pins_the_key_it_computed_and_refuses_any_other_seal(self):
        public = hostkey.public_of(hostkey.generated())
        found = node(PIN_PROBE, str(TEMPLATES / "connections.js"), public["sign"], public["seal"])
        self.assertEqual(found["fingerprint"], hostkey.fingerprint(public["sign"], public["seal"]))
        self.assertIn("has not paired", found["before"]["error"])
        self.assertEqual(found["same"], {"seal": public["seal"]})
        self.assertEqual(found["swapped"], {"error": "The host key changed since you paired. Pair again."})
        self.assertEqual(found["resigned"], {"error": "The host key changed since you paired. Pair again."})
        self.assertIn("has not paired", found["none"]["error"])

    def test_the_oauth_callback_page_seals_the_code_only_to_the_host_key_this_browser_pinned(self):
        public = hostkey.public_of(hostkey.generated())
        fingerprint = hostkey.fingerprint(public["sign"], public["seal"])
        pinned = json.dumps({"seal": public["seal"], "fingerprint": fingerprint})
        found = node(CALLBACK_PROBE, str(TEMPLATES / "callback.js"), str(TEMPLATES / "connections.js"), public["seal"], fingerprint, pinned)
        self.assertEqual(found["message"], "queued")
        [posted] = found["posted"]
        self.assertEqual(posted["body"], {"state": "st", "sealed": {"sealedTo": public["seal"], "purpose": "oauth-code:st", "size": len("code-1234567890")}})

    def test_negative_control_the_oauth_callback_page_seals_nothing_to_a_key_other_than_the_pinned_one_or_without_a_pin(self):
        public = hostkey.public_of(hostkey.generated())
        fingerprint = hostkey.fingerprint(public["sign"], public["seal"])
        cases = ((json.dumps({"seal": "RETIREDKEY", "fingerprint": fingerprint}), "The host key changed since you paired. Pair again."),
                 (json.dumps({"seal": public["seal"], "fingerprint": "0000 0000 0000 0000 0000 0000 0000 0000"}), "The host key changed since you paired. Pair again."),
                 ("", "This browser has not paired the host client"))
        for pin, said in cases:
            with self.subTest(pin=pin):
                found = node(CALLBACK_PROBE, str(TEMPLATES / "callback.js"), str(TEMPLATES / "connections.js"), public["seal"], fingerprint, pin)
                self.assertEqual(found["posted"], [])
                self.assertIn(said, found["message"])
                self.assertTrue(found["message"].startswith("OpenProject not connected: "), found["message"])

    def test_the_pairing_prompt_names_code_and_the_fingerprint_the_page_computed_and_only_a_confirmed_pairing_pins(self):
        public = hostkey.public_of(hostkey.generated())
        fingerprint = hostkey.fingerprint(public["sign"], public["seal"])
        done = node(PAIR_PROBE, str(TEMPLATES / "page-connections.js"), str(TEMPLATES / "connections.js"), public["sign"], public["seal"], "1")
        self.assertEqual((done["paired"], done["labels"], done["pin"]), (True, [f"Pair the host with code ABCD-EFGH-IJKL, key fingerprint {fingerprint}"], {"seal": public["seal"], "fingerprint": fingerprint}))
        refused = node(PAIR_PROBE, str(TEMPLATES / "page-connections.js"), str(TEMPLATES / "connections.js"), public["sign"], public["seal"], "0")
        self.assertEqual((refused["paired"], refused["pin"]), (False, None))


class TestPrincipalItems(unittest.TestCase):
    def setUp(self):
        self.until = int(time.time()) + HOUR

    def test_grants_name_exactly_one_target_of_their_service_and_an_end(self):
        for service, target in (("matrix", ROOM_A), ("openproject", "12"), ("github", "octo/repo"), ("gitea", "team/tool.x")):
            with self.subTest(service=service):
                self.assertIsNone(principal_items.grant_problem(principal_items.grant_item("grant", PRINCIPAL_A, service, target, self.until)))

    def test_negative_control_malformed_grants_are_refused(self):
        for item in (principal_items.grant_item("grant", PRINCIPAL_A, "matrix", "#alias:matrix.example", self.until), principal_items.grant_item("grant", PRINCIPAL_A, "openproject", "web", self.until),
                     principal_items.grant_item("grant", PRINCIPAL_A, "gitlab", "octo/repo", self.until), principal_items.grant_item("allow", PRINCIPAL_A, "github", "octo/repo", self.until),
                     principal_items.grant_item("grant", "person:x", "github", "octo/repo", self.until), principal_items.grant_item("grant", PRINCIPAL_A, "github", "octo/repo" + chr(0x202E), self.until),
                     principal_items.grant_item("grant", PRINCIPAL_A, "github", "octo/repo", 0), principal_items.grant_item("grant", PRINCIPAL_A, "github", "octo/repo", True)):
            with self.subTest(item=item):
                self.assertIsNotNone(principal_items.grant_problem(item))

    def test_each_action_takes_exactly_its_fields(self):
        self.assertIsNone(principal_items.act_problem(principal_items.act_item(PRINCIPAL_A, "matrix", "send", ROOM_A, {"text": "hi"})))
        self.assertIsNone(principal_items.act_problem(principal_items.act_item(PRINCIPAL_A, "openproject", "status", "12", {"number": 7, "status": 3})))
        self.assertIsNone(principal_items.act_problem(principal_items.act_item(PRINCIPAL_A, "github", "issue", "octo/repo", {"title": "Bug", "text": "body"})))
        for item in (principal_items.act_item(PRINCIPAL_A, "matrix", "send", ROOM_A, {}), principal_items.act_item(PRINCIPAL_A, "matrix", "send", ROOM_A, {"text": "hi", "number": 3}),
                     principal_items.act_item(PRINCIPAL_A, "matrix", "comment", ROOM_A, {"text": "hi"}), principal_items.act_item(PRINCIPAL_A, "github", "issue", "octo/repo", {"title": "a\nb", "text": "x"}),
                     principal_items.act_item(PRINCIPAL_A, "matrix", "token", ROOM_A, {})):
            with self.subTest(item=item):
                self.assertIsNotNone(principal_items.act_problem(item))

    def test_negative_control_the_keyring_attributes_of_two_principals_never_meet(self):
        first = principal_items.credential_attributes(PRINCIPAL_A, "matrix", SERVER)
        self.assertNotEqual(first, principal_items.credential_attributes(PRINCIPAL_B, "matrix", SERVER))
        self.assertNotEqual(first, principal_items.credential_attributes(PRINCIPAL_A, "matrix", "https://other.example"))
        self.assertNotEqual(first, principal_items.credential_attributes(PRINCIPAL_A, "gitea", SERVER))


class TestHostClient(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.origin = client_signing.origin_of(8123)
        self.signer = key(-7, "main")
        self.signer.pin(base / "approvers.json", self.origin)
        self.trust = client_verifier.Trust(approvers=base / "approvers.json", replay=base / "replay.json", origin=self.origin)
        self.ledger = principals.GrantLedger(base / "grants.json")
        self.secrets = SecretService()
        self.secrets.items[tuple(principal_items.credential_attributes(PRINCIPAL_A, "matrix", SERVER))] = ALICE_TOKEN
        self.secrets.items[tuple(principal_items.credential_attributes(PRINCIPAL_B, "matrix", SERVER))] = BOB_TOKEN
        run = mock.patch("subprocess.run", side_effect=self.secrets.run)
        run.start()
        self.addCleanup(run.stop)

    def job(self, act: dict, grant: dict, proof: object, url: str = SERVER) -> dict:
        return {"id": "0123456789abcdef", "act": act, "url": url, "grant": {"item": grant, "proof": proof}}

    def outcome(self, act: dict, grant: dict, proof: object, services: Services | None = None, url: str = SERVER) -> dict:
        return principals.act_outcome(self.job(act, grant, proof, url), self.trust, self.ledger, "/usr/bin/secret-tool", (services or Services({})).send, time.time())

    def send(self, principal: str, room: str, grant_room: str, signer=None) -> tuple[dict, Services]:
        grant = principal_items.grant_item("grant", principal, "matrix", grant_room, int(time.time()) + HOUR)
        act = principal_items.act_item(principal, "matrix", "send", room, {"text": "hello"})
        services = Services({"a": ALICE_TOKEN, "b": BOB_TOKEN})
        return self.outcome(act, grant, grant_proof(signer or self.signer, grant, self.origin), services), services

    def test_the_call_carries_the_calling_principals_own_token(self):
        outcome, services = self.send(PRINCIPAL_A, ROOM_A, ROOM_A)
        self.assertEqual(outcome["outcome"], "done", outcome)
        [(method, url, headers, body)] = services.calls
        self.assertEqual((method, headers["Authorization"]), ("PUT", f"Bearer {ALICE_TOKEN}"))
        self.assertIn("/rooms/%21alpha%3Amatrix.example/send/", url)
        self.assertEqual(json.loads(body), {"msgtype": "m.text", "body": "hello"})
        self.assertNotIn(ALICE_TOKEN, json.dumps(outcome))

    def test_negative_control_a_grant_for_room_a_never_allows_room_b(self):
        outcome, services = self.send(PRINCIPAL_A, ROOM_B, ROOM_A)
        self.assertEqual(outcome["outcome"], "refused")
        self.assertIn("another principal, service or target", outcome["detail"])
        self.assertEqual(services.calls, [])

    def test_negative_control_an_unsigned_foreign_or_other_principals_grant_is_refused(self):
        until = int(time.time()) + HOUR
        grant = principal_items.grant_item("grant", PRINCIPAL_A, "matrix", ROOM_A, until)
        act = principal_items.act_item(PRINCIPAL_A, "matrix", "send", ROOM_A, {"text": "hello"})
        for proof in (None, {"payload": {}, "assertion": {}}, grant_proof(key(-8, "stranger"), grant, self.origin), grant_proof(self.signer, {**grant, "target": ROOM_B}, self.origin)):
            with self.subTest(proof=bool(proof)):
                self.assertEqual(self.outcome(act, grant, proof)["outcome"], "refused")
        other = principal_items.grant_item("grant", PRINCIPAL_B, "matrix", ROOM_A, until)
        self.assertEqual(self.outcome(act, other, grant_proof(self.signer, other, self.origin))["outcome"], "refused")
        revoked = principal_items.grant_item("revoke", PRINCIPAL_A, "matrix", ROOM_A, until)
        self.assertEqual(self.outcome(act, revoked, grant_proof(self.signer, revoked, self.origin))["outcome"], "refused")

    def test_negative_control_an_expired_revoked_or_superseded_grant_is_refused_by_the_host_itself(self):
        now = int(time.time())
        act = principal_items.act_item(PRINCIPAL_A, "matrix", "send", ROOM_A, {"text": "hello"})
        expired = principal_items.grant_item("grant", PRINCIPAL_A, "matrix", ROOM_A, now - 1)
        self.assertIn("expired", self.outcome(act, expired, grant_proof(self.signer, expired, self.origin))["detail"])
        endless = principal_items.grant_item("grant", PRINCIPAL_A, "matrix", ROOM_A, now + principal_items.GRANT_SECONDS + 2 * HOUR)
        self.assertIn("longer than any grant", self.outcome(act, endless, grant_proof(self.signer, endless, self.origin))["detail"])
        old = principal_items.grant_item("grant", PRINCIPAL_A, "matrix", ROOM_A, now + HOUR)
        old_proof = grant_proof(self.signer, old, self.origin)
        self.assertEqual(self.outcome(act, old, old_proof, Services({"a": ALICE_TOKEN}))["outcome"], "done")
        renewed = principal_items.grant_item("grant", PRINCIPAL_A, "matrix", ROOM_A, now + 2 * HOUR)
        renewed_proof = grant_proof(self.signer, renewed, self.origin, 10)
        self.assertEqual(self.outcome(act, renewed, renewed_proof, Services({"a": ALICE_TOKEN}))["outcome"], "done")
        self.assertIn("newer grant", self.outcome(act, old, old_proof)["detail"])
        revocation = principal_items.grant_item("revoke", PRINCIPAL_A, "matrix", ROOM_A, renewed["expires"])
        self.assertEqual(self.ledger.revoke({"item": revocation, "proof": None}, self.trust)["outcome"], "refused")
        self.assertEqual(self.ledger.revoke({"item": revocation, "proof": grant_proof(key(-8, "stranger"), revocation, self.origin, 20)}, self.trust)["outcome"], "refused")
        services = Services({"a": ALICE_TOKEN})
        self.assertEqual(self.outcome(act, renewed, renewed_proof, services)["outcome"], "done")
        self.assertEqual(self.ledger.revoke({"id": "r1", "item": revocation, "proof": grant_proof(self.signer, revocation, self.origin, 20)}, self.trust), {"id": "r1", "outcome": "done", "detail": "kept in the grant ledger"})
        services = Services({"a": ALICE_TOKEN})
        self.assertIn("revoked", self.outcome(act, renewed, renewed_proof, services)["detail"])
        self.assertEqual(services.calls, [])

    def test_negative_control_an_older_longer_grant_replayed_after_a_shorter_regrant_was_revoked_is_refused(self):
        now = int(time.time())
        act = principal_items.act_item(PRINCIPAL_A, "matrix", "send", ROOM_A, {"text": "hello"})
        longer = principal_items.grant_item("grant", PRINCIPAL_A, "matrix", ROOM_A, now + 20 * HOUR)
        longer_proof = grant_proof(self.signer, longer, self.origin)
        self.assertEqual(self.outcome(act, longer, longer_proof, Services({"a": ALICE_TOKEN}))["outcome"], "done")
        shorter = principal_items.grant_item("grant", PRINCIPAL_A, "matrix", ROOM_A, now + HOUR)
        revocation = principal_items.grant_item("revoke", PRINCIPAL_A, "matrix", ROOM_A, shorter["expires"])
        self.assertEqual(self.ledger.revoke({"id": "r1", "item": revocation, "proof": grant_proof(self.signer, revocation, self.origin, 20)}, self.trust)["outcome"], "done")
        services = Services({"a": ALICE_TOKEN})
        outcome = self.outcome(act, longer, longer_proof, services)
        self.assertEqual((outcome["outcome"], services.calls), ("refused", []))

    def test_negative_control_a_principal_without_a_stored_token_never_calls_out(self):
        self.secrets.items.clear()
        outcome, services = self.send(PRINCIPAL_A, ROOM_A, ROOM_A)
        self.assertEqual((outcome["outcome"], services.calls), ("refused", []))
        lookups = [call for call in self.secrets.calls if call[1] == "lookup"]
        self.assertTrue(lookups)
        self.assertTrue(all(PRINCIPAL_A in call and PRINCIPAL_B not in call for call in lookups))

    def test_openproject_acts_only_inside_the_granted_project(self):
        attrs = tuple(principal_items.credential_attributes(PRINCIPAL_A, "openproject", OPENPROJECT))
        self.secrets.items[attrs] = "op-token-1234567890"
        for target, expected in (("12", "done"), ("13", "refused")):
            with self.subTest(target=target):
                grant = principal_items.grant_item("grant", PRINCIPAL_A, "openproject", target, int(time.time()) + HOUR)
                act = principal_items.act_item(PRINCIPAL_A, "openproject", "comment", target, {"number": 7, "text": "done"})
                services = Services({})
                outcome = self.outcome(act, grant, grant_proof(self.signer, grant, self.origin), services, OPENPROJECT)
                self.assertEqual(outcome["outcome"], expected, outcome)
                self.assertEqual([call[0] for call in services.calls], ["GET", "POST"] if expected == "done" else ["GET"])

    def test_a_signed_revocation_clears_and_an_unsigned_one_does_not(self):
        attrs = tuple(principal_items.credential_attributes(PRINCIPAL_A, "matrix", SERVER))
        item = principal_items.revoke_item(PRINCIPAL_A, "matrix", SERVER)
        self.assertEqual(principals.cleared({"item": item, "proof": None}, self.trust, "/usr/bin/secret-tool", time.time())["outcome"], "refused")
        self.assertIn(attrs, self.secrets.items)
        self.assertEqual(principals.cleared({"item": item, "proof": grant_proof(self.signer, item, self.origin)}, self.trust, "/usr/bin/secret-tool", time.time())["outcome"], "done")
        self.assertNotIn(attrs, self.secrets.items)
        self.assertIn(tuple(principal_items.credential_attributes(PRINCIPAL_B, "matrix", SERVER)), self.secrets.items)

    def test_a_signed_clear_taken_long_after_its_approval_expired_still_clears(self):
        attrs = tuple(principal_items.credential_attributes(PRINCIPAL_A, "matrix", SERVER))
        item = principal_items.revoke_item(PRINCIPAL_A, "matrix", SERVER)
        late = time.time() + client_signing.LIFETIME + HOUR
        self.assertEqual(principals.cleared({"id": "c1", "item": item, "proof": grant_proof(self.signer, item, self.origin)}, self.trust, "/usr/bin/secret-tool", late)["outcome"], "done")
        self.assertNotIn(attrs, self.secrets.items)

    def test_negative_control_a_clear_signed_before_the_newest_store_of_its_credential_clears_nothing(self):
        attrs = tuple(principal_items.credential_attributes(PRINCIPAL_A, "matrix", SERVER))
        item = principal_items.revoke_item(PRINCIPAL_A, "matrix", SERVER)
        old = client_signing.approval_payload([client_signing.item_hash(item)], secrets.token_hex(16), int(time.time()) - HOUR)
        stored = principal_items.credential_item(PRINCIPAL_A, "matrix", SERVER, "d" * 64, "n" * 43)
        principals.ledger_of(self.trust).stored(stored, grant_proof(self.signer, stored, self.origin))
        outcome = principals.cleared({"id": "c1", "item": item, "proof": self.signer.proof(old, self.origin)}, self.trust, "/usr/bin/secret-tool", time.time())
        self.assertEqual(outcome["outcome"], "refused")
        self.assertIn("stored after", outcome["detail"])
        self.assertIn(attrs, self.secrets.items)

    def test_negative_control_an_unreadable_grant_ledger_refuses_every_grant_and_keeps_revocations_pending(self):
        self.ledger.path.write_text("{not json", encoding="utf-8")
        outcome, services = self.send(PRINCIPAL_A, ROOM_A, ROOM_A)
        self.assertEqual((outcome["outcome"], services.calls), ("refused", []))
        self.assertIn("grant ledger", outcome["detail"])
        revocation = principal_items.grant_item("revoke", PRINCIPAL_A, "matrix", ROOM_A, int(time.time()) + HOUR)
        self.assertEqual(self.ledger.revoke({"id": "r1", "item": revocation, "proof": grant_proof(self.signer, revocation, self.origin)}, self.trust)["outcome"], "failed")
        self.assertEqual(self.ledger.path.read_text(encoding="utf-8"), "{not json")

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_a_secret_the_page_seals_opens_only_with_the_host_key_and_for_its_purpose(self):
        pair = hostkey.generated()
        sealed = node(SEAL_PROBE, str(TEMPLATES / "connections.js"), hostkey.public_of(pair)["seal"], ALICE_TOKEN, "secret:abc")
        self.assertIsNone(hostkey.sealed_problem(sealed))
        self.assertNotIn(ALICE_TOKEN, json.dumps(sealed))
        self.assertEqual(hostkey.opened(pair, sealed, "secret:abc"), ALICE_TOKEN)
        for other_key, purpose in ((hostkey.generated(), "secret:abc"), (pair, "secret:abd"), (pair, "oauth-code")):
            with self.subTest(purpose=purpose), self.assertRaises(client_signing.Refused):
                hostkey.opened(other_key, sealed, purpose)
        with self.assertRaises(client_signing.Refused):
            hostkey.opened(pair, {**sealed, "ct": sealed["ct"][:-2] + ("AA" if not sealed["ct"].endswith("AA") else "BB")}, "secret:abc")


class TestDeskLimits(unittest.TestCase):
    def job(self, job_id: str, principal: str = PRINCIPAL_A, target: str = ROOM_A) -> dict:
        return {"id": job_id, "act": principal_items.act_item(principal, "matrix", "send", target, {"text": "hi"}), "url": SERVER, "grant": {}}

    def test_taken_actions_lapse_after_their_ttl_and_the_inflight_cap_holds_the_rest_back(self):
        desk = hub_principals.PrincipalDesk()
        with mock.patch.object(hub_principals, "INFLIGHT_LIMIT", 2):
            for number in range(3):
                desk.add_act(self.job(f"{number:016x}"), "session")
            acts, lapsed = desk.take(1000.0)
            self.assertEqual((len(acts), lapsed, len(desk.acts)), (2, [], 1))
            self.assertEqual(desk.take(1001.0)[0], [])
            acts, lapsed = desk.take(1000.0 + hub_principals.INFLIGHT_SECONDS)
            self.assertEqual(([job["id"] for job in lapsed], [job["id"] for job in acts]), (["0000000000000000", "0000000000000001"], ["0000000000000002"]))

    def test_revoking_drops_queued_and_taken_actions_of_that_target_only(self):
        desk = hub_principals.PrincipalDesk()
        desk.add_act(self.job("a" * 16), "session")
        desk.take(1.0)
        desk.add_act(self.job("b" * 16), "session")
        desk.add_act(self.job("c" * 16, target=ROOM_B), "session")
        desk.add_act(self.job("d" * 16, principal=PRINCIPAL_B), "session")
        self.assertEqual(sorted(job["id"] for job in desk.drop(PRINCIPAL_A, "matrix", ROOM_A)), ["a" * 16, "b" * 16])
        self.assertEqual(sorted(desk.acts), ["c" * 16, "d" * 16])
        self.assertEqual(desk.inflight, {})

    def test_negative_control_a_flood_of_bind_requests_drops_the_oldest_and_never_refuses_a_new_one(self):
        desk = hub_principals.PrincipalDesk()
        flood = [desk.ask(desk.open_session(1.0, ""), "Flood", PRINCIPAL_A, 1.0)["id"] for _ in range(hub_principals.BINDS_LIMIT)]
        asked = desk.ask(desk.open_session(1.0, ""), "Skills", PRINCIPAL_A, 1.0)["id"]
        self.assertEqual((asked in desk.binds, flood[0] in desk.binds, len(desk.binds)), (True, False, hub_principals.BINDS_LIMIT))


class TestPrincipalHub(HubCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        self.secrets = SecretService()
        self.services = Services({"alice": ALICE_TOKEN})
        self.pair = self.pair_host(self.signer)
        self.secrets.items[tuple(hostkey.KEYRING)] = hostkey.exported(self.pair)

    def signed(self, path: str, fields: dict, sent: dict | None = None, signer=None) -> tuple[int, bytes]:
        status, _, body = self.post_json(f"{path}/sign", fields, self.guard(self.host))
        if status != 200:
            return status, body
        proof = (signer or self.signer).proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json(path, {**(fields if sent is None else sent), "proof": proof}, self.guard(self.host))
        return status, body

    def principal(self, fields: dict, scope: str = "internal", roles: list[str] | None = None) -> str:
        status, body = self.signed("/api/humans", fields)
        self.assertEqual(status, 200, body)
        person = json.loads(body)["id"]
        status, body = self.signed("/api/humans/principal", {"id": person, "scope": scope, "roles": roles or ["agent"]})
        self.assertEqual(status, 200, body)
        return person

    def session(self) -> str:
        status, headers, body = self.post_mcp({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {})
        self.assertEqual(status, 200, body)
        return headers["mcp-session-id"]

    def mcp(self, session: str, name: str, arguments: dict) -> dict:
        status, _, body = self.post_mcp({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": arguments}}, {"Mcp-Session-Id": session} if session else {})
        self.assertEqual(status, 200, body)
        return json.loads(body)["result"]

    def bound(self, person: str) -> str:
        session = self.session()
        asked = self.mcp(session, "principal_bind", {"agent": "Skills", "principal": person})
        self.assertFalse(asked["isError"], asked)
        status, body = self.signed("/api/principals/bind", {"id": asked["structuredContent"]["id"]})
        self.assertEqual(status, 200, body)
        return session

    def grant(self, person: str, target: str, action: str = "grant", expires: int | None = None) -> tuple[int, bytes]:
        fields = {"action": action, "principal": person, "service": "matrix", "target": target}
        return self.signed("/api/principals/grant", {**fields, **({"expires": expires or int(time.time()) + HOUR} if action == "grant" else {})})

    def nonce(self) -> str:
        return secrets.token_urlsafe(32)

    def credential(self, person: str, token: str = ALICE_TOKEN, nonce: str | None = None, signer=None, sent_digest: str | None = None, url: str = SERVER) -> tuple[int, bytes]:
        """Args:
            sent_digest: what the store step names instead of the digest of
                the sealed token the sign step names.
        """
        flow = nonce or self.nonce()
        sealed = self.sealed_for(self.pair, token, f"secret:{flow}")
        fields = {"principal": person, "service": "matrix", "url": url, "nonce": flow, "digest": hostkey.sealed_digest(sealed)}
        return self.signed("/api/principals/credential", fields, {**fields, "digest": sent_digest or fields["digest"], "sealed": sealed}, signer)

    def revoke_credential(self, person: str) -> None:
        status, body = self.signed("/api/principals/credential/revoke", {"principal": person, "service": "matrix"})
        self.assertEqual(status, 200, body)

    def host_cycle(self) -> None:
        args = argparse.Namespace(secret_tool=Path("/usr/bin/secret-tool"), openproject=self.state / "host-openproject.json", matrix=self.state / "host-matrix.json")
        trust = client_verifier.Trust(approvers=self.approvers, replay=self.state.parent / "client-replay.json", origin=client_signing.origin_of(self.port))
        with mock.patch("subprocess.run", side_effect=self.secrets.run):
            connections.cycle(f"http://127.0.0.1:{self.port}", args, trust, self.services.send, time.time())

    def act(self, session: str, person: str, room: str = ROOM_A, **extra) -> dict:
        return self.mcp(session, "principal_act", {"principal": person, "service": "matrix", "action": "send", "target": room, "text": "hello", **extra})

    def audit(self, kind: str) -> list[dict]:
        status, _, body = self.get(f"/api/audit?kind={kind}")
        self.assertEqual(status, 200, body)
        return [json.loads(row["payload"]) for row in json.loads(body)["rows"]]

    def connect_jobs(self) -> list[dict]:
        status, _, body = self.host_call(self.pair, "GET", "/api/connect/jobs")
        self.assertEqual(status, 200, body)
        return json.loads(body)["jobs"]

    def ready(self) -> tuple[str, str]:
        alice = self.principal(ALICE)
        session = self.bound(alice)
        self.assertEqual(self.grant(alice, ROOM_A)[0], 200)
        self.assertEqual(self.credential(alice)[0], 200)
        self.host_cycle()
        return alice, session

    def puts(self) -> list:
        return [call for call in self.services.calls if call[0] == "PUT"]

    def state_of(self, service: str = "matrix") -> list[str]:
        view = json.loads(self.get("/api/principals")[2])
        return [entry["state"] for row in view["principals"] for entry in row["credentials"] if entry["service"] == service]

    def secret_on_disk(self, secret: str) -> bool:
        return any(secret.encode() in path.read_bytes() for path in self.state.rglob("*") if path.is_file())

    def test_a_bound_session_acts_as_its_principal_with_its_own_token_audited_and_no_token_reaches_the_hub(self):
        alice = self.principal(ALICE)
        session = self.session()
        self.assertIn("bound to no principal", self.act(session, alice)["content"][0]["text"])
        session = self.bound(alice)
        self.assertEqual(self.grant(alice, ROOM_A)[0], 200)
        status, body = self.credential(alice)
        self.assertEqual((status, json.loads(body)["status"]), (200, "queued"), body)
        self.assertIn("state queued", self.act(session, alice)["content"][0]["text"])
        self.assertNotIn(ALICE_TOKEN.encode(), json.dumps({"jobs": [job for job in self.httpd.hub.connects.jobs.values()]}, default=str).encode())
        self.host_cycle()
        self.assertEqual(self.secrets.items[tuple(principal_items.credential_attributes(alice, "matrix", SERVER))], ALICE_TOKEN)
        view = json.loads(self.get("/api/principals")[2])
        [row] = view["principals"]
        self.assertEqual([(entry["service"], entry["state"]) for entry in row["credentials"]], [("matrix", "stored")])
        self.assertEqual([(entry["service"], entry["target"]) for entry in row["grants"]], [("matrix", ROOM_A)])
        queued = self.act(session, alice)
        self.assertFalse(queued["isError"], queued)
        self.host_cycle()
        [put] = self.puts()
        self.assertEqual(put[2]["Authorization"], f"Bearer {ALICE_TOKEN}")
        status = self.mcp(session, "principal_status", {})["structuredContent"]
        self.assertEqual((status["bound"]["principal"], [row["outcome"] for row in status["results"]]), (alice, ["done"]))
        outcomes = [(row["service"], row["target"], row["outcome"]) for row in self.audit("principal.act")]
        self.assertEqual(sorted(outcomes), sorted([("matrix", ROOM_A, "refused"), ("matrix", ROOM_A, "refused"), ("matrix", ROOM_A, "queued"), ("matrix", ROOM_A, "done")]))
        for answer in (self.get("/api/principals")[2], self.get("/api/state")[2], self.get("/api/audit")[2], json.dumps(status).encode()):
            self.assertNotIn(ALICE_TOKEN.encode(), answer)
        self.assertFalse(self.secret_on_disk(ALICE_TOKEN))

    def test_negative_control_a_call_naming_another_principal_or_ungranted_room_never_leaves_the_host(self):
        alice, session = self.ready()
        bob = self.principal(BOB)
        self.assertIn("another principal", self.act(session, bob)["content"][0]["text"])
        self.assertIn("no grant", self.act(session, alice, room=ROOM_B)["content"][0]["text"])
        status, _, body = self.host_call(self.pair, "GET", "/api/principals/jobs")
        self.assertEqual((status, json.loads(body)["acts"]), (200, []))
        self.host_cycle()
        self.assertEqual(self.puts(), [])

    def test_revoking_a_grant_or_the_credential_stops_the_next_call(self):
        alice, session = self.ready()
        self.assertFalse(self.act(session, alice)["isError"])
        self.assertEqual(self.grant(alice, ROOM_A, "revoke")[0], 200)
        self.assertIn("no grant", self.act(session, alice)["content"][0]["text"])
        self.assertEqual(self.grant(alice, ROOM_A)[0], 200)
        self.revoke_credential(alice)
        self.assertIn("state revoking", self.act(session, alice)["content"][0]["text"])
        self.assertEqual(self.state_of(), ["revoking"])
        self.host_cycle()
        self.assertNotIn(tuple(principal_items.credential_attributes(alice, "matrix", SERVER)), self.secrets.items)
        self.assertEqual(self.state_of(), ["revoked"])
        self.assertEqual(self.host_jobs()["clears"], [])

    def host_jobs(self) -> dict:
        status, _, body = self.host_call(self.pair, "GET", "/api/principals/jobs")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def report(self, payload: dict) -> dict:
        status, _, body = self.host_call(self.pair, "POST", "/api/principals/report", {"acts": [], "credentials": [], "clears": [], "revocations": [], **payload})
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_a_clear_is_handed_out_until_reported_and_survives_a_hub_restart(self):
        alice, _ = self.ready()
        self.revoke_credential(alice)
        self.assertEqual(self.grant(alice, ROOM_A, "revoke")[0], 200)
        pending = self.httpd.hub.pending_file()
        self.assertEqual(pending.stat().st_mode & 0o777, 0o600)
        [clear] = self.host_jobs()["clears"]
        [revocation] = self.host_jobs()["revocations"]
        restarted = dataclasses.replace(self.httpd.hub, principal_desk=hub_principals.PrincipalDesk(), host_desk=hostpair.HostDesk())
        self.assertEqual((restarted.principal_jobs()["clears"], restarted.principal_jobs()["revocations"]), ([clear], [revocation]))
        self.assertEqual(self.report({"clears": [{"id": clear["id"], "outcome": "failed", "detail": "secret-tool clear failed with 1"}]})["clears"], 0)
        self.assertEqual(self.host_jobs()["clears"], [clear])
        self.assertEqual(self.state_of(), ["revoking"])
        self.assertEqual(self.report({"clears": [{"id": clear["id"], "outcome": "done", "detail": ""}], "revocations": [{"id": revocation["id"], "outcome": "done", "detail": ""}]}),
                         {"acts": 0, "credentials": 0, "clears": 1, "revocations": 1})
        self.assertEqual((self.host_jobs()["clears"], self.host_jobs()["revocations"]), ([], []))
        self.assertEqual(self.state_of(), ["revoked"])

    def test_negative_control_an_unreadable_pending_file_is_never_overwritten(self):
        alice, _ = self.ready()
        pending = self.httpd.hub.pending_file()
        for broken in ("{broken", "[]", '{"clears": [], "revocations": {}}', '{"clears": {}}'):
            with self.subTest(broken=broken):
                pending.write_text(broken, encoding="utf-8")
                status, body = self.signed("/api/principals/credential/revoke", {"principal": alice, "service": "matrix"})
                self.assertEqual(status, 400, body)
                self.assertEqual(pending.read_text(encoding="utf-8"), broken)
                self.assertEqual(self.state_of(), ["stored"])
                self.assertEqual(self.host_call(self.pair, "GET", "/api/principals/jobs")[0], 400)

    def test_negative_control_an_action_queued_before_a_grant_or_credential_revocation_never_runs(self):
        alice, session = self.ready()
        self.assertFalse(self.act(session, alice)["isError"])
        self.assertEqual(self.grant(alice, ROOM_A, "revoke")[0], 200)
        self.host_cycle()
        self.assertEqual(self.puts(), [])
        self.assertEqual([row["outcome"] for row in self.mcp(session, "principal_status", {})["structuredContent"]["results"]], ["refused"])
        self.assertEqual(self.grant(alice, ROOM_A)[0], 200)
        self.assertFalse(self.act(session, alice)["isError"])
        status, body = self.signed("/api/principals/credential/revoke", {"principal": alice, "service": "matrix"})
        self.assertEqual(status, 200, body)
        self.host_cycle()
        self.assertEqual(self.puts(), [])
        self.assertNotIn(tuple(principal_items.credential_attributes(alice, "matrix", SERVER)), self.secrets.items)

    def test_negative_control_the_host_clears_before_it_acts_and_refuses_a_grant_revoked_behind_the_hubs_back(self):
        alice, session = self.ready()
        hub = self.httpd.hub
        stored = hub.humans.grant(alice, "matrix", ROOM_A)
        job = {"id": "ab" * 8, "act": principal_items.act_item(alice, "matrix", "send", ROOM_A, {"text": "hi"}), "url": SERVER, "grant": {"item": stored["item"], "proof": stored["proof"]}}
        status, body = self.signed("/api/principals/credential/revoke", {"principal": alice, "service": "matrix"})
        self.assertEqual(status, 200, body)
        hub.principal_desk.add_act(job, session)
        self.host_cycle()
        self.assertEqual(self.puts(), [])
        self.assertNotIn(tuple(principal_items.credential_attributes(alice, "matrix", SERVER)), self.secrets.items)
        self.assertEqual(self.credential(alice)[0], 200)
        self.host_cycle()
        self.assertEqual(self.grant(alice, ROOM_A, "revoke")[0], 200)
        hub.principal_desk.add_act({**job, "id": "cd" * 8}, session)
        self.host_cycle()
        self.assertEqual(self.puts(), [])
        self.assertIn("the grant was revoked", hub.principal_desk.results["cd" * 8]["detail"])

    def test_negative_control_an_expired_grant_is_refused_by_the_hub_and_a_grant_beyond_30_days_is_not_signed(self):
        alice, session = self.ready()
        self.assertEqual(self.grant(alice, ROOM_A, expires=int(time.time()) + principal_items.GRANT_SECONDS + 2 * HOUR)[0], 400)
        stored = self.httpd.hub.humans.grant(alice, "matrix", ROOM_A)
        self.httpd.hub.humans.keep_grant({**stored["item"], "expires": int(time.time()) - 1}, stored["proof"], time.time())
        self.assertIn("expired", self.act(session, alice)["content"][0]["text"])

    def test_replacing_a_credential_at_another_url_clears_the_old_item_under_the_same_signature(self):
        alice, _ = self.ready()
        old = tuple(principal_items.credential_attributes(alice, "matrix", SERVER))
        self.assertIn(old, self.secrets.items)
        status, body = self.credential(alice, url=OTHER_SERVER)
        self.assertEqual(status, 200, body)
        self.host_cycle()
        self.assertNotIn(old, self.secrets.items)
        self.assertEqual(self.secrets.items[tuple(principal_items.credential_attributes(alice, "matrix", OTHER_SERVER))], ALICE_TOKEN)

    def test_the_rate_limit_per_principal_and_service_holds(self):
        alice, session = self.ready()
        with mock.patch.object(hub_principals, "ACT_LIMIT", 2):
            self.assertFalse(self.act(session, alice)["isError"])
            self.assertFalse(self.act(session, alice)["isError"])
            self.assertIn("rate limit", self.act(session, alice)["content"][0]["text"])

    def test_negative_control_the_credential_route_refuses_unsigned_wrong_digest_and_reused_nonces_and_unproven_setups_spend_none(self):
        alice = self.principal(ALICE)
        flow = self.nonce()
        sealed = self.sealed_for(self.pair, ALICE_TOKEN, f"secret:{flow}")
        sent = {"principal": alice, "service": "matrix", "url": SERVER, "nonce": flow, "digest": hostkey.sealed_digest(sealed), "sealed": sealed, "proof": None}
        status, _, body = self.post_json("/api/principals/credential", sent, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertEqual(self.credential(alice, sent_digest="0" * 64)[0], 400)
        self.assertEqual(self.credential(alice, signer=key(-8, "stranger"))[0], 400)
        self.assertEqual(self.credential(alice)[0], 200)
        reused = self.nonce()
        self.assertEqual(self.credential(alice, nonce=reused)[0], 200)
        self.assertEqual(self.credential(alice, nonce=reused)[0], 400)
        self.assertIn(reused, self.httpd.hub.connects.spent)
        spent = dict(self.httpd.hub.connects.spent)
        for _ in range(64):
            fields = {"principal": alice, "service": "matrix", "url": SERVER, "nonce": self.nonce(), "digest": hostkey.sealed_digest(sealed)}
            self.assertEqual(self.post_json("/api/principals/credential/sign", fields, self.guard(self.host))[0], 200)
        self.assertEqual(self.httpd.hub.connects.spent, spent)
        self.assertEqual(self.credential(alice)[0], 200)
        self.assertEqual(len(self.connect_jobs()), 3)
        self.assertEqual(self.post_json("/api/principals/credential", sent, {"Host": self.host})[0], 403)

    def test_negative_control_a_token_other_than_the_signed_digest_or_sealed_for_another_setup_is_refused(self):
        alice = self.principal(ALICE)
        flow = self.nonce()
        other = hostkey.sealed_digest(self.sealed_for(self.pair, "another-token-123", f"secret:{flow}"))
        fields = {"principal": alice, "service": "matrix", "url": SERVER, "nonce": flow, "digest": other}
        status, body = self.signed("/api/principals/credential", fields, {**fields, "sealed": self.sealed_for(self.pair, ALICE_TOKEN, f"secret:{flow}")})
        self.assertEqual(status, 400, body)
        flow, other = self.nonce(), self.nonce()
        sealed = self.sealed_for(self.pair, ALICE_TOKEN, f"secret:{other}")
        fields = {"principal": alice, "service": "matrix", "url": SERVER, "nonce": flow, "digest": hostkey.sealed_digest(sealed)}
        status, body = self.signed("/api/principals/credential", fields, {**fields, "sealed": sealed})
        self.assertEqual(status, 200, body)
        self.host_cycle()
        self.assertEqual(self.state_of(), ["failed"])
        self.assertNotIn(tuple(principal_items.credential_attributes(alice, "matrix", SERVER)), self.secrets.items)

    def test_negative_control_an_external_principal_holds_no_grant_credential_or_session(self):
        outsider = self.principal(BOB, "external", ["guest"])
        self.assertEqual(self.grant(outsider, ROOM_A)[0], 400)
        self.assertEqual(self.credential(outsider)[0], 400)
        asked = self.mcp(self.session(), "principal_bind", {"agent": "Skills", "principal": outsider})
        self.assertTrue(asked["isError"])
        self.assertIn("external", asked["content"][0]["text"])
        alice, session = self.ready()
        status, body = self.signed("/api/humans/principal", {"id": alice, "scope": "external", "roles": ["guest"]})
        self.assertEqual(status, 200, body)
        self.assertIn("external", self.act(session, alice)["content"][0]["text"])

    def test_negative_control_an_agent_session_or_any_unpaired_local_caller_gets_no_credential(self):
        alice, session = self.ready()
        tools = [tool["name"] for tool in self.rpc("tools/list", {})["result"]["tools"]]
        self.assertFalse([name for name in tools if ("credential" in name or "token" in name or "secret" in name) and name not in LEAK_TOOLS])
        unknown = self.post_mcp({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "principal_credential", "arguments": {"principal": alice}}}, {"Mcp-Session-Id": session})
        self.assertIn(b"unknown tool", unknown[2])
        asked = self.mcp(session, "principal_act", {"principal": alice, "service": "matrix", "action": "token", "target": ROOM_A})
        self.assertTrue(asked["isError"])
        self.assertIn("holds no session the hub issued", self.mcp("forged-session-id", "principal_bind", {"agent": "Skills", "principal": alice})["content"][0]["text"])
        self.assertIn("bound to no principal", self.act(self.session(), alice)["content"][0]["text"])
        self.assertFalse(self.act(session, alice)["isError"])
        self.assertEqual(self.credential(alice)[0], 200)
        for path in ("/api/principals/jobs", "/api/connect/jobs"):
            with self.subTest(path=path):
                self.assertEqual(self.call("GET", path, None, self.guard(self.host))[0], 403)
                self.assertEqual(self.call("GET", path, None, self.client())[0], 403)
                self.assertEqual(self.host_call(hostkey.generated(), "GET", path)[0], 403)
        self.assertEqual((len(self.httpd.hub.connects.jobs), len(self.httpd.hub.principal_desk.acts)), (1, 1))
        replies = [self.mcp(session, "principal_status", {}), asked, self.act(session, alice), self.rpc("tools/list", {})]
        self.assertFalse(any(ALICE_TOKEN in json.dumps(reply) for reply in replies))
        jobs = self.connect_jobs()
        self.assertEqual(len(jobs), 1)
        self.assertNotIn(ALICE_TOKEN, json.dumps(jobs))
        self.assertEqual(set(jobs[0]["sealed"]), {"v", "epk", "iv", "ct"})

    def test_negative_control_a_spoofed_report_replayed_stale_or_foreign_request_changes_nothing(self):
        alice = self.principal(ALICE)
        self.assertEqual(self.credential(alice)[0], 200)
        report = {"acts": [], "credentials": [{"principal": alice, "service": "matrix", "url": SERVER, "stored": True, "reason": "ok"}], "clears": [], "revocations": []}
        self.assertEqual(self.post_json("/api/principals/report", report, self.client())[0], 403)
        self.assertEqual(self.host_call(hostkey.generated(), "POST", "/api/principals/report", report)[0], 403)
        self.assertEqual(self.host_call(self.pair, "POST", "/api/principals/report", report, now=time.time() - 120)[0], 403)
        self.assertEqual(self.post_json("/api/connect/status", {"services": {}}, self.client())[0], 403)
        self.assertEqual(self.state_of(), ["queued"])
        body = json.dumps(report).encode()
        headers = {"Host": self.host, "Content-Type": "application/json", **hostkey.signed_headers(self.pair, "POST", "/api/principals/report", body, time.time())}
        self.assertEqual(self.call("POST", "/api/principals/report", body, headers)[0], 200)
        self.assertEqual(self.call("POST", "/api/principals/report", body, headers)[0], 403)
        tampered = json.dumps({**report, "acts": [{"id": "x", "outcome": "done", "detail": ""}]}).encode()
        fresh = {"Host": self.host, "Content-Type": "application/json", **hostkey.signed_headers(self.pair, "POST", "/api/principals/report", body, time.time())}
        self.assertEqual(self.call("POST", "/api/principals/report", tampered, fresh)[0], 403)

    def test_negative_control_bind_needs_the_operators_signature_and_a_live_request(self):
        alice = self.principal(ALICE)
        session = self.session()
        asked = self.mcp(session, "principal_bind", {"agent": "Skills", "principal": alice})["structuredContent"]
        status, _, body = self.post_json("/api/principals/bind", {"id": asked["id"], "proof": None}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertEqual(self.signed("/api/principals/bind", {"id": asked["id"]}, signer=key(-8, "stranger"))[0], 400)
        self.assertIn("bound to no principal", self.act(session, alice)["content"][0]["text"])
        self.httpd.hub.principal_desk.binds[asked["id"]]["created"] -= hub_principals.BIND_SECONDS + 1
        self.assertEqual(self.signed("/api/principals/bind", {"id": asked["id"]})[0], 400)
        view = json.loads(self.get("/api/principals")[2])
        self.assertEqual(view["sessions"], [])
        self.assertNotIn(session, json.dumps(view))

    def test_the_operator_or_the_session_itself_unbinds_without_a_signature_and_its_queued_actions_drop(self):
        alice, session = self.ready()
        self.assertFalse(self.act(session, alice)["isError"])
        shown = json.loads(self.get("/api/principals")[2])["sessions"][0]["session"]
        self.assertEqual(self.post_json("/api/principals/unbind", {"session": shown}, {"Host": self.host})[0], 403)
        status, _, body = self.post_json("/api/principals/unbind", {"session": shown}, self.guard(self.host))
        self.assertEqual((status, json.loads(body)["unbound"]), (200, [shown]), body)
        self.assertIn("bound to no principal", self.act(session, alice)["content"][0]["text"])
        self.host_cycle()
        self.assertEqual(self.puts(), [])
        again = self.bound(alice)
        self.assertEqual(self.mcp(again, "principal_unbind", {})["structuredContent"]["unbound"], [hub_principals.fingerprint(again)])
        self.assertIsNone(self.mcp(again, "principal_status", {})["structuredContent"]["bound"])
        self.assertEqual([row["outcome"] for row in self.audit("principal.bind") if row["outcome"] == "unbound"], ["unbound", "unbound"])


class TestHostPairing(HubCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()

    def offer(self, pair: object) -> tuple[int, bytes, str]:
        """Returns:
            (status, body, the code the host client would print).
        """
        code, offer = hostkey.pair_offer(pair)
        status, _, body = self.host_call(pair, "POST", "/api/host/offer", offer)
        return status, body, hostkey.shown_code(code)

    def pair_with(self, code: str) -> int:
        status, _, body = self.post_json("/api/host/pair/sign", {"code": code}, self.guard(self.host))
        if status != 200:
            return status
        return self.post_json("/api/host/pair", {"code": code, "proof": self.signer.proof(json.loads(body)["payload"], self.origin)}, self.guard(self.host))[0]

    def test_negative_control_without_a_paired_host_client_the_hub_takes_no_secret(self):
        nonce = secrets.token_urlsafe(32)
        sealed = self.sealed_for(hostkey.generated(), "ghp_token_123456", f"secret:{nonce}")
        fields = {"service": "github", "url": "https://github.com", "nonce": nonce, "digest": hostkey.sealed_digest(sealed)}
        status, _, body = self.post_json("/api/connect/token/sign", fields, self.guard(self.host))
        proof = self.signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json("/api/connect/token", {**fields, "sealed": sealed, "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertIn(b"no host client is paired", body)
        self.assertEqual(self.httpd.hub.connects.jobs, {})
        self.assertFalse(json.loads(self.get("/api/connections")[2])["host"]["paired"])

    def test_pairing_needs_the_offering_keys_own_signature_and_the_operators_passkey(self):
        pair, other = hostkey.generated(), hostkey.generated()
        offered = hostkey.pair_offer(pair)[1]
        body = json.dumps(offered).encode()
        forged = {"Host": self.host, "Content-Type": "application/json", **hostkey.signed_headers(other, "POST", "/api/host/offer", body, time.time())}
        self.assertEqual(self.call("POST", "/api/host/offer", body, forged)[0], 403)
        self.assertEqual(self.post_json("/api/host/offer", offered, self.client())[0], 403)
        status, body, code = self.offer(pair)
        self.assertEqual(status, 200, body)
        fingerprint = json.loads(body)["fingerprint"]
        public = hostkey.public_of(pair)
        self.assertEqual(fingerprint, hostkey.fingerprint(public["sign"], public["seal"]))
        self.assertNotIn("offers", json.loads(self.get("/api/host")[2]))
        self.assertEqual(self.post_json("/api/host/pair", {"code": code, "proof": None}, self.guard(self.host))[0], 400)
        sign = json.loads(self.post_json("/api/host/pair/sign", {"code": f" {code.lower().replace('-', ' ')} "}, self.guard(self.host))[2])
        self.assertEqual(self.post_json("/api/host/pair", {"code": code, "proof": key(-8, "stranger").proof(sign["payload"], self.origin)}, self.guard(self.host))[0], 400)
        self.assertEqual(self.post_json("/api/host/pair", {"code": code, "proof": self.signer.proof(sign["payload"], self.origin)}, self.guard(self.host))[0], 200)
        host = json.loads(self.get("/api/host")[2])
        self.assertEqual(host, {"paired": True, "fingerprint": fingerprint, "seal": public["seal"], "after": host["after"]})
        self.assertEqual(self.host_call(pair, "GET", "/api/connect/jobs")[0], 200)

    def test_negative_control_a_flood_of_64_offers_never_hides_the_typed_code_and_pairs_no_key_whose_code_was_not_typed(self):
        real = hostkey.generated()
        public = hostkey.public_of(real)
        status, _, code = self.offer(real)
        self.assertEqual(status, 200)
        attackers = [hostkey.generated() for _ in range(64)]
        codes = []
        for attacker in attackers:
            status, _, said = self.offer(attacker)
            self.assertEqual(status, 200)
            codes.append(said)
        status, _, body = self.post_json("/api/host/pair/sign", {"code": "AAAA-AAAA-AAAA"}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertIn(hostpair.NO_OFFER.encode(), body)
        named = [hostkey.public_of(pair) for pair in [real, *attackers]]
        self.assertFalse(any(part["sign"].encode() in body for part in named) or any(said.encode() in body for said in [code, *codes]))
        self.assertEqual(self.post_json("/api/host/pair/sign", {"code": "not a code"}, self.guard(self.host))[0], 400)
        status, _, body = self.post_json("/api/host/pair/sign", {"code": code}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        sign = json.loads(body)
        self.assertEqual(sign["payload"]["items"], [client_signing.item_hash({**hostkey.pair_item(public["sign"], public["seal"]), "after": self.httpd.hub.pair_after()})])
        self.assertEqual(self.post_json("/api/host/pair", {"code": code, "proof": self.signer.proof(sign["payload"], self.origin)}, self.guard(self.host))[0], 200)
        self.assertEqual(json.loads(self.get("/api/host")[2])["fingerprint"], hostkey.fingerprint(public["sign"], public["seal"]))
        self.assertEqual(self.host_call(real, "GET", "/api/connect/jobs")[0], 200)
        self.assertEqual([self.host_call(attacker, "GET", "/api/connect/jobs")[0] for attacker in attackers[:4]], [403] * 4)

    def test_negative_control_offers_of_other_keys_never_lock_the_paired_host_out(self):
        pair = self.pair_host(self.signer)
        body = json.dumps({"services": {}}).encode()
        captured = {"Host": self.host, "Content-Type": "application/json", **hostkey.signed_headers(pair, "POST", "/api/connect/status", body, time.time())}
        self.assertEqual(self.call("POST", "/api/connect/status", body, captured)[0], 200)
        with mock.patch.object(hostpair, "SEEN_LIMIT", 8), mock.patch.object(hostpair, "OFFER_SEEN_LIMIT", 8):
            for _ in range(16):
                self.offer(hostkey.generated())
            self.assertEqual(self.host_call(pair, "GET", "/api/connect/jobs")[0], 200)
            self.assertEqual(self.call("POST", "/api/connect/status", body, captured)[0], 403)

    def test_negative_control_a_captured_offer_replayed_after_a_flood_of_fresh_key_offers_is_refused(self):
        pair = hostkey.generated()
        body = json.dumps(hostkey.pair_offer(pair)[1]).encode()
        captured = {"Host": self.host, "Content-Type": "application/json", **hostkey.signed_headers(pair, "POST", "/api/host/offer", body, time.time())}
        self.assertEqual(self.call("POST", "/api/host/offer", body, captured)[0], 200)
        with mock.patch.object(hostpair, "OFFER_SEEN_LIMIT", 32):
            for _ in range(64):
                self.offer(hostkey.generated())
            status, _, said = self.call("POST", "/api/host/offer", body, captured)
        self.assertEqual(status, 403, said)

    def test_negative_control_a_request_captured_before_a_hub_restart_is_refused_after_it(self):
        pair = self.pair_host(self.signer)
        self.httpd.hub.host_desk.started -= 10
        body = json.dumps({"services": {}}).encode()
        signed = hostkey.signed_headers(pair, "POST", "/api/connect/status", body, time.time() - 2)
        self.assertEqual(self.call("POST", "/api/connect/status", body, {"Host": self.host, "Content-Type": "application/json", **signed})[0], 200)
        restarted = dataclasses.replace(self.httpd.hub, host_desk=hostpair.HostDesk(started=int(time.time()) - hostkey.WINDOW - 1))
        self.assertEqual(restarted.host_refusal("POST", "/api/connect/status", {name: [value] for name, value in signed.items()}, body), hostpair.BEFORE_START)
        fresh = hostkey.signed_headers(pair, "POST", "/api/connect/status", body, time.time())
        self.assertIsNone(restarted.host_refusal("POST", "/api/connect/status", {name: [value] for name, value in fresh.items()}, body))

    def test_negative_control_a_full_offer_set_refuses_new_keys_and_never_displaces_the_real_offer(self):
        real = hostkey.generated()
        with mock.patch.object(hostpair, "OFFERS_LIMIT", 4):
            status, _, code = self.offer(real)
            self.assertEqual(status, 200)
            statuses = [self.offer(hostkey.generated())[0] for _ in range(8)]
        self.assertEqual(statuses, [200] * 3 + [400] * 5)
        self.assertEqual(self.pair_with(code), 200)
        self.assertEqual(self.host_call(real, "GET", "/api/connect/jobs")[0], 200)

    def test_negative_control_the_code_is_fresh_per_offer_and_never_derived_from_the_public_keys(self):
        pair = hostkey.generated()
        public = hostkey.public_of(pair)
        first = self.offer(pair)[2]
        second = self.offer(pair)[2]
        self.assertNotEqual(first, second)
        derived = base64.b32encode(hashlib.sha256(f"{public['sign']}.{public['seal']}".encode()).digest()).decode()[:hostkey.CODE_LENGTH]
        self.assertEqual([self.pair_with(derived), self.pair_with(first)], [400, 400])
        self.assertEqual(self.pair_with(second), 200)

    def test_negative_control_a_hand_edited_host_file_pairs_nothing(self):
        pair = self.pair_host(self.signer)
        hub = self.httpd.hub
        stored = json.loads(hub.host_file().read_text(encoding="utf-8"))
        intruder = hostkey.public_of(hostkey.generated())
        forged = {**stored, "item": {**hostkey.pair_item(intruder["sign"], intruder["seal"]), "after": stored["item"]["after"]}}
        hub.host_file().write_text(json.dumps(forged), encoding="utf-8")
        hub.host_desk.current = None
        self.assertFalse(json.loads(self.get("/api/host")[2])["paired"])
        self.assertEqual(self.host_call(pair, "GET", "/api/connect/jobs")[0], 403)
        hub.host_file().write_text(json.dumps(stored), encoding="utf-8")
        hub.host_desk.current = None
        self.assertEqual(self.host_call(pair, "GET", "/api/connect/jobs")[0], 200)

    def test_negative_control_an_older_pairing_file_written_back_after_a_newer_pairing_pairs_nothing(self):
        hub = self.httpd.hub
        retired = self.pair_host(self.signer)
        older = hub.host_file().read_text(encoding="utf-8")
        newer = self.pair_host(self.signer)
        current = hub.host_file().read_text(encoding="utf-8")
        hub.host_file().write_text(older, encoding="utf-8")
        hub.host_desk.current = None
        self.assertFalse(json.loads(self.get("/api/host")[2])["paired"])
        self.assertEqual((self.host_call(retired, "GET", "/api/connect/jobs")[0], self.host_call(newer, "GET", "/api/connect/jobs")[0]), (403, 403))
        hub.host_file().write_text(current, encoding="utf-8")
        hub.host_desk.current = None
        self.assertEqual(self.host_call(newer, "GET", "/api/connect/jobs")[0], 200)


class TestSigningSwitch(HubCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()

    def switch(self, fields: dict) -> tuple[int, bytes]:
        status, _, body = self.post_json("/api/signing", fields, self.guard(self.host))
        return status, body

    def signed_off(self, signer=None) -> tuple[int, bytes]:
        status, _, body = self.post_json("/api/signing/sign", {"passkey": "off"}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        return self.switch({"passkey": "off", "proof": (signer or self.signer).proof(json.loads(body)["payload"], self.origin)})

    def gravatar(self, email: str) -> int:
        status, _, body = self.post_json("/api/humans/operator/sign", {"email": email}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        return self.post_json("/api/humans/operator", {"email": email, "proof": None}, self.guard(self.host))[0]

    def test_switching_off_needs_the_passkey_is_audited_and_warned_and_on_needs_nothing(self):
        self.assertEqual(self.gravatar("me@example.org"), 400)
        status, body = self.signed_off()
        self.assertEqual(status, 200, body)
        state = self.snapshot()["signing"]
        self.assertEqual((state["passkey"], state["effective"]), ("off", "on"))
        self.assertIn("Passkey signing is off", state["warning"])
        self.assertTrue(any(row["kind"] == "approval" and "switched off" in row["payload"] for row in json.loads(self.get("/api/audit")[2])["rows"]))
        self.assertEqual(self.gravatar("me@example.org"), 400)
        hub = self.httpd.hub
        until = int(time.time()) + HOUR
        for item in (principal_items.grant_item("grant", PRINCIPAL_A, "matrix", ROOM_A, until), principal_items.credential_item(PRINCIPAL_A, "matrix", SERVER, "0" * 64, "n" * 43),
                     passkeyswitch.switch_item(hub.signing_after()), hostkey.pair_item(*hostkey.public_of(hostkey.generated()).values())):
            with self.subTest(kind=item["kind"]):
                self.assertTrue(hub.passkey_required(item))
                self.assertIsNotNone(hub.challenge_for([item])["payload"])
                with self.assertRaises(hub_principals.ToolError):
                    hub.operator_proven(None, item)
        status, body = self.switch({"passkey": "on"})
        self.assertEqual((status, json.loads(body)["passkey"], json.loads(body)["warning"]), (200, "on", ""), body)
        self.assertEqual(self.gravatar("you@example.org"), 400)
        self.assertTrue(any("switched on" in row["payload"] for row in json.loads(self.get("/api/audit?kind=approval")[2])["rows"]))

    def test_negative_control_switching_off_without_a_valid_signature_is_refused(self):
        status, body = self.switch({"passkey": "off", "proof": None})
        self.assertEqual(status, 400, body)
        self.assertIn(b"not signed", body)
        self.assertEqual(self.signed_off(key(-8, "stranger"))[0], 400)
        self.assertEqual(self.switch({"passkey": "off"})[0], 400)
        self.assertEqual(self.snapshot()["signing"]["passkey"], "on")
        self.assertEqual(self.post_json("/api/signing", {"passkey": "off", "proof": None}, {"Host": self.host})[0], 403)

    def test_negative_control_a_hand_edited_or_replayed_switch_file_reads_as_on(self):
        hub = self.httpd.hub
        for stored in ({"passkey": "off"}, {"passkey": "off", "proof": {"payload": {}, "assertion": {}}},
                       {"passkey": "off", "proof": self.signer.proof(client_signing.approval_payload([client_signing.item_hash({"kind": "popups", "popups": {}})], "ab" * 8, int(time.time()) + 60), self.origin)}):
            with self.subTest(stored=sorted(stored)):
                hub.signing_file().write_text(json.dumps(stored), encoding="utf-8")
                hub.switch.current = None
                self.assertEqual(hub.signing_state()["passkey"], "on")
        self.assertEqual(self.signed_off()[0], 200)
        hub.switch.current = None
        self.assertEqual(hub.signing_state()["passkey"], "off")
        self.assertEqual(passkeyswitch.switch_item(0), {"kind": "passkey-signing", "passkey": "off", "after": 0})

    def test_negative_control_an_old_off_proof_written_back_after_a_switch_on_reads_as_on(self):
        hub = self.httpd.hub
        self.assertEqual(self.signed_off()[0], 200)
        old = hub.signing_file().read_text(encoding="utf-8")
        self.assertEqual(self.switch({"passkey": "on"})[0], 200)
        hub.signing_file().write_text(old, encoding="utf-8")
        hub.switch.current = None
        self.assertEqual(hub.signing_state()["passkey"], "on")
        self.assertEqual(self.signed_off()[0], 200)
        hub.switch.current = None
        self.assertEqual(hub.signing_state()["passkey"], "off")


if __name__ == "__main__":
    unittest.main()
