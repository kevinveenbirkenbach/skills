from __future__ import annotations

import importlib
import json
import subprocess
import unittest

from hub_support import HUB

client_signing = importlib.import_module("signing")

PASSKEY = HUB / "templates" / "page-passkey.js"
PROBE = """
const source = require("fs").readFileSync(process.argv[1], "utf8");
const toasts = [];
const gates = [];
let asked = 0;
let served = 0;
let forged = false;
let ages = false;
const window = {location: {hostname: "localhost", port: "8737", pathname: "/", hash: ""}};
const navigator = {credentials: {get: () => {
  asked += 1;
  return new Promise((resolve, reject) => gates.push({resolve, reject}));
}}};
const sha256 = (text, form) => require("crypto").createHash("sha256").update(text).digest(form);
const shown = (action) => [{kind: "board", action}];
const sendJson = async (path, fields) => {
  served += 1;
  P.ui.aged = ages;
  const payload = {expires: 1, items: [sha256(JSON.stringify({action: fields.action, kind: "board"}), "hex")], kind: "approve", nonce: served, v: 1};
  const challenge = forged ? "AAAA" : sha256(JSON.stringify(payload), "base64url");
  return {ok: true, data: {payload, challenge, credentials: ["AAAA"]}};
};
const toast = (title) => toasts.push(title);
const bytes = new Uint8Array([1]).buffer;
const credential = {rawId: bytes, response: {clientDataJSON: bytes, authenticatorData: bytes, signature: bytes}};
const P = new Function("window", "navigator", "sendJson", "toast", "fail", "h", "promptText", "document", "notice", "closeNotice", `const ui = {aged: false};\\n${source}\\nreturn {signedProof, ui};`)(window, navigator, sendJson, toast, () => [], () => ({}), (label) => label, {body: {}}, () => ({}), () => {});
const tick = async () => {
  for (let round = 0; round < 50 && !gates.length; round += 1) {
    await new Promise((resolve) => setTimeout(resolve, 1));
  }
};
const nonce = (signed) => (signed ? signed.proof.payload.nonce : null);
(async () => {
  const first = P.signedProof("/api/board/sign", {action: "resume"}, "Resume", undefined, shown("resume"));
  const second = P.signedProof("/api/board/sign", {action: "resume"}, "Resume", undefined, shown("resume"));
  await tick();
  const open = {asked, served, toasts: [...toasts]};
  gates.splice(0).forEach((gate) => gate.resolve(credential));
  const both = [nonce(await first), nonce(await second)];
  const canceled = P.signedProof("/api/board/sign", {action: "drain"}, "Drain", undefined, shown("drain"));
  await tick();
  gates.splice(0).forEach((gate) => gate.reject(new Error("canceled")));
  const dropped = nonce(await canceled);
  const after = P.signedProof("/api/board/sign", {action: "suspend"}, "Suspend", undefined, shown("suspend"));
  await tick();
  gates.splice(0).forEach((gate) => gate.resolve(credential));
  const settled = {after: nonce(await after), asked, toasts: [...toasts]};
  forged = true;
  const pending = P.signedProof("/api/board/sign", {action: "resume"}, "Swapped", undefined, shown("resume"));
  await tick();
  gates.splice(0).forEach((gate) => gate.resolve(credential));
  const swapped = nonce(await pending);
  const swap = {askedAfterSwap: asked, toastsAfterSwap: [...toasts]};
  forged = false;
  ages = true;
  const aging = P.signedProof("/api/board/sign", {action: "resume"}, "Aging", undefined, shown("resume"));
  await tick();
  gates.splice(0).forEach((gate) => gate.resolve(credential));
  console.log(JSON.stringify({open, both, canceled: dropped, ...settled, swapped, ...swap, aged: {signed: nonce(await aging), prompts: asked - swap.askedAfterSwap, toast: toasts[toasts.length - 1]}}));
})();
"""
CHECKS = """
const source = require("fs").readFileSync(process.argv[1], "utf8");
const cases = JSON.parse(process.argv[2]);
const window = {location: {hostname: "localhost", port: "8737", pathname: "/", hash: ""}};
const P = new Function("window", "navigator", "sendJson", "toast", "fail", "h", "promptText", "document", "notice", "closeNotice", `${source}\\nreturn {canonical, asksExactly};`)(window, {}, async () => ({}), () => {}, () => [], () => ({}), (label) => label, {body: {}}, () => ({}), () => {});
const written = (text) => {
  try {
    return P.canonical(JSON.parse(text));
  } catch {
    return null;
  }
};
(async () => {
  const exact = await Promise.all(cases.asks.map(([payload, items]) => P.asksExactly(payload, items)));
  console.log(JSON.stringify({canonical: cases.values.map(written), exact}));
})();
"""
VALUES = ['"\\ud800"', "-0", '"\\u007f"', '"\\u00e9 \\ud83d\\ude00"', '"line\\nbreak\\u0001"', '{"b": [1, {"d": null, "c": true}], "a": "x"}',
          "1.5", "-0.5", "0.1", "0.0001", "123456.789", "9007199254740.5",
          '{"kind": "limits", "limits": {"cpu": {"lower": 85}, "disk": {"stop": 99.3, "mayday": 99.7}}}']
REFUSED = ["9007199254740993", "1e-05", "-0.00009", "1e21"]
FIRST, SECOND = {"kind": "popups", "popups": {}}, {"kind": "gravatar", "email": "me@example.org"}


def payload_of(hashes: list[str]) -> dict:
    return {"v": 1, "kind": "approve", "items": hashes, "nonce": "ab" * 8, "expires": 1}


def run(probe: str, *args: str) -> dict:
    done = subprocess.run(["node", "-e", probe, str(PASSKEY), *args], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


class TestPasskeyPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = run(PROBE)

    def test_a_second_signature_while_one_is_open_asks_no_passkey_and_sends_nothing(self):
        self.assertEqual(self.data["open"], {"asked": 1, "served": 1, "toasts": ["Resume: not signed"]})
        self.assertEqual(self.data["both"], [1, None])

    def test_a_canceled_signature_frees_the_next_one(self):
        self.assertIsNone(self.data["canceled"])
        self.assertEqual((self.data["after"], self.data["asked"]), (3, 3))
        self.assertEqual(self.data["toasts"], ["Resume: not signed", "Drain: not signed"])

    def test_negative_control_a_challenge_other_than_the_payloads_own_asks_no_passkey(self):
        self.assertIsNone(self.data["swapped"])
        self.assertEqual(self.data["askedAfterSwap"], self.data["asked"])
        self.assertEqual(self.data["toastsAfterSwap"][-1], "Swapped: not signed")

    def test_a_signature_of_a_page_that_became_old_meanwhile_ends_before_the_passkey_prompt(self):
        self.assertEqual(self.data["aged"], {"signed": None, "prompts": 0, "toast": "Aging: not signed"})


class TestCanonical(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        first, second = client_signing.item_hash(FIRST), client_signing.item_hash(SECOND)
        ordered = sorted([first, second])
        asks = [(payload_of(ordered), [FIRST, SECOND]), (payload_of(ordered), [SECOND, FIRST]), (payload_of(ordered), [FIRST, SECOND, FIRST]),
                (payload_of(sorted([first, first, second])), [FIRST, SECOND]), (payload_of(ordered[::-1]), [FIRST, SECOND]), (payload_of(ordered), [FIRST])]
        cls.data = run(CHECKS, json.dumps({"values": VALUES + REFUSED, "asks": asks}))

    def test_the_page_writes_the_canonical_json_the_hub_hashes(self):
        for text, written in zip(VALUES, self.data["canonical"], strict=False):
            with self.subTest(text=text):
                self.assertEqual(written, client_signing.canonical(json.loads(text)).decode("ascii"))

    def test_negative_control_an_unsafe_integer_or_an_exponent_form_is_never_written(self):
        self.assertEqual(self.data["canonical"][len(VALUES):], [None] * len(REFUSED))

    def test_the_page_signs_exactly_the_items_it_showed_in_any_order_and_nothing_else(self):
        self.assertEqual(self.data["exact"], [True, True, True, False, False, False])


if __name__ == "__main__":
    unittest.main()
